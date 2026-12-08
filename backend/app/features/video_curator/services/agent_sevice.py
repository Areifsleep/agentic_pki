"""Autonomous Level 2 Tool-Using Agent Service.

Implements native Google GenAI Automatic Function Calling (AFC) so the LLM
dynamically decides which tools to invoke (YouTube search, transcript extraction,
vault catalog lookup, note reading, and physical Obsidian file persistence).
"""

import json
import logging
import re
from pathlib import Path
from typing import Any, Dict, Generator, List, Optional, Sequence, Union
from google import genai
from google.genai import types

from app.core.config import settings
from app.core.errors import LLMServiceError
from app.features.video_curator.schemas import VaultChatMessage, VaultChatResponse
from app.features.video_curator.services.eval_logger import append_custom_eval_log
from app.features.video_curator.services.focus_service import generate_topic_query_variations
from app.features.video_curator.services.llm_client import get_genai_client
from app.features.video_curator.services.transcript_service import store_cached_transcript
from app.features.video_curator.tools.obsidian_tool import (
    get_existing_categories,
    get_focus_targets,
    get_vault_index,
    save_focus_targets,
    save_markdown_to_vault,
)
from app.features.video_curator.tools.radar_tool import search_candidate_videos
from app.features.video_curator.tools.youtube_tool import fetch_youtube_transcript

logger = logging.getLogger("level2_agent")

MAX_WORKING_MEMORY_MESSAGES = 8
MAX_TOOL_ROUNDS = 5
_EVAL_PREFIX_PATTERN = re.compile(
    r"^[\(\[]\s*(YT-(?:STD|FIL|ERR)-\d+)\s*[\)\]]\s*(.+)$",
    re.IGNORECASE | re.DOTALL,
)
_EVAL_CATEGORY_MAP = {
    "-STD-": "Standar",
    "-FIL-": "Filter",
    "-ERR-": "EdgeCase",
}


def _build_conversation_contents(
    user_message: str,
    history: Optional[Sequence[VaultChatMessage]] = None,
) -> list[types.Content]:
    """Builds multi-turn Gemini Content list bounded by MAX_WORKING_MEMORY_MESSAGES."""
    contents: list[types.Content] = []
    if history:
        recent_history = list(history)[-MAX_WORKING_MEMORY_MESSAGES:]
        for msg in recent_history:
            normalized_role = "model" if msg.role in ("model", "assistant") else "user"
            contents.append(
                types.Content(
                    role=normalized_role,
                    parts=[types.Part.from_text(text=msg.content)],
                )
            )

    contents.append(
        types.Content(
            role="user",
            parts=[types.Part.from_text(text=user_message)],
        )
    )
    return contents


def _prepare_agent_session(
    user_message: str,
    history: Optional[Sequence[VaultChatMessage]] = None,
    client: Optional[genai.Client] = None,
    eval_scenario_id: Optional[str] = None,
    eval_category: Optional[str] = None,
) -> Dict[str, Any]:
    """Prepares tools, prompt, and conversation state shared by sync and streaming agents."""
    vault_path = settings.curator_vault_path
    gen_client = client or get_genai_client()

    if not eval_scenario_id:
        match = _EVAL_PREFIX_PATTERN.match(user_message.strip())
        if match:
            eval_scenario_id = match.group(1).upper()
            user_message = match.group(2).strip()
            if not eval_category:
                eval_category = next(
                    (cat for token, cat in _EVAL_CATEGORY_MAP.items() if token in eval_scenario_id),
                    "Standar",
                )

    executed_tools_log: List[str] = []
    structured_tool_traces: List[dict] = []
    cited_files: List[str] = []
    last_fetched_transcript_text: str = ""
    last_fetched_video_id: str = ""

    def _record_tool(name: str, args: dict, output: Any) -> Any:
        structured_tool_traces.append({"name": name, "args": args, "output": output})
        return output

    # -------------------------------------------------------------------------
    # TOOL 1: Cek Daftar Katalog Catatan di Obsidian Vault
    # -------------------------------------------------------------------------
    def check_existing_vault() -> list:
        """Melihat daftar katalog seluruh catatan Markdown yang tersimpan di Obsidian Vault.
        Panggil tool ini pertama kali jika pengguna bertanya tentang materi yang sudah ada di vault.
        """
        trace = "check_existing_vault()"
        logger.info(f"[AGENT TOOL CALL] {trace}")
        print(f"[AGENT TOOL CALL] {trace}")
        executed_tools_log.append(trace)

        items = get_vault_index(vault_path)
        if not items:
            return _record_tool(
                "check_existing_vault",
                {},
                [{"info": "Obsidian Vault masih kosong, belum ada catatan tersimpan."}],
            )
        return _record_tool("check_existing_vault", {}, items)

    # -------------------------------------------------------------------------
    # TOOL 2: Baca Isi Catatan Markdown & Transkrip Aslinya dari Disk
    # -------------------------------------------------------------------------
    def read_note_and_transcript(file_path: str) -> str:
        """Membaca isi lengkap file Markdown (.md) beserta transkrip video aslinya dari disk.
        Args:
            file_path: Path relatif berkas dari katalog (contoh: 'Backend/FastAPI/async-io.md').
        """
        trace = f"read_note_and_transcript(file_path='{file_path}')"
        logger.info(f"[AGENT TOOL CALL] {trace}")
        print(f"[AGENT TOOL CALL] {trace}")
        executed_tools_log.append(trace)

        full_path = (vault_path / file_path).resolve()
        if not full_path.exists() or not str(full_path).startswith(str(vault_path)):
            return _record_tool(
                "read_note_and_transcript",
                {"file_path": file_path},
                f"Error: Berkas '{file_path}' tidak ditemukan di dalam Obsidian Vault.",
            )

        if file_path not in cited_files:
            cited_files.append(file_path)

        content = full_path.read_text(encoding="utf-8")

        # Sertakan transkrip asli ber-timestamp jika catatan tertaut dengan video_id
        for item in get_vault_index(vault_path):
            if item.get("file_path") == file_path and item.get("video_id"):
                tr_file = vault_path / "_transcripts" / f"{item['video_id']}.txt"
                if tr_file.exists():
                    tr_text = tr_file.read_text(encoding="utf-8")
                    content += f"\n\n[VERBATIM TRANSCRIPT {item['video_id']}]:\n{tr_text[:8000]}"
                break

        return _record_tool("read_note_and_transcript", {"file_path": file_path}, content)

    # -------------------------------------------------------------------------
    # TOOL 3: Pencarian Video Pembelajaran di YouTube
    # -------------------------------------------------------------------------
    def search_youtube_videos(query: str) -> list:
        """Mencari kandidat video pembelajaran di YouTube berdasarkan kata kunci teknis.
        Gunakan tool ini ketika pengguna meminta dicarikan video, tutorial, atau materi baru.
        Args:
            query: Kata kunci pencarian teknis spesifik yang dirumuskan oleh AI.
        """
        trace = f"search_youtube_videos(query='{query}')"
        logger.info(f"[AGENT TOOL CALL] {trace}")
        print(f"[AGENT TOOL CALL] {trace}")
        executed_tools_log.append(trace)

        try:
            result = search_candidate_videos(query=query, max_candidates=6)
            if not result.candidates:
                return _record_tool(
                    "search_youtube_videos",
                    {"query": query},
                    [
                        {
                            "status": "NO_RESULTS",
                            "info": (
                                f"[NO_SEARCH_RESULTS] Tidak ditemukan video YouTube untuk '{query}'. "
                                "HENTIKAN pencarian ulang untuk kueri acak/tidak valid ini dan laporkan "
                                "langsung ke pengguna bahwa video tidak ditemukan tanpa memanggil save_note_to_obsidian."
                            ),
                        }
                    ],
                )

            candidates_out = [
                {
                    "video_id": v.video_id,
                    "title": v.title,
                    "channel": v.channel,
                    "duration": v.duration_str,
                    "description": v.description[:250],
                }
                for v in result.candidates
            ]
            return _record_tool("search_youtube_videos", {"query": query}, candidates_out)
        except Exception as exc:
            return _record_tool(
                "search_youtube_videos",
                {"query": query},
                [{"error": f"Gagal mencari video YouTube: {str(exc)}"}],
            )

    # -------------------------------------------------------------------------
    # TOOL 4: Ekstraksi Transkrip Ber-Timestamp dari Video YouTube
    # -------------------------------------------------------------------------
    def get_video_transcript(video_id: str) -> str:
        """Mengambil teks transkrip lengkap ber-timestamp [MM:SS] dari sebuah video YouTube.
        Gunakan tool ini setelah memilih video_id terbaik untuk dirangkum atau dijawab isinya.
        Args:
            video_id: ID video YouTube (11 karakter, contoh: 'kqtD5dpn9C8').
        """
        nonlocal last_fetched_transcript_text, last_fetched_video_id

        trace = f"get_video_transcript(video_id='{video_id}')"
        logger.info(f"[AGENT TOOL CALL] {trace}")
        print(f"[AGENT TOOL CALL] {trace}")
        executed_tools_log.append(trace)

        try:
            tr = fetch_youtube_transcript(video_id)
            store_cached_transcript(tr)
            last_fetched_transcript_text = tr.formatted_text
            last_fetched_video_id = tr.video_id
            return _record_tool(
                "get_video_transcript",
                {"video_id": video_id},
                tr.formatted_text[:16000],
            )
        except Exception as exc:
            err_msg = f"Error mengambil transkrip untuk video_id '{video_id}': {str(exc)}"
            if "dibatasi" in err_msg.lower() or "rate" in err_msg.lower():
                err_msg += (
                    " [RATE_LIMITED: Hentikan percobaan video lain atau pencarian ulang; "
                    "JANGAN mengarang rangkuman/timestamp dan JANGAN memanggil save_note_to_obsidian.]"
                )
            return _record_tool(
                "get_video_transcript",
                {"video_id": video_id},
                err_msg,
            )

    # -------------------------------------------------------------------------
    # TOOL 5: Simpan Catatan Markdown ke Obsidian Vault Lokal
    # -------------------------------------------------------------------------
    def save_note_to_obsidian(
        category: str,
        title: str,
        markdown_content: str,
        video_id: str = "",
        index_summary: str = "",
        tags: Optional[List[str]] = None,
    ) -> str:
        """Menyimpan hasil rangkuman materi ke dalam berkas Markdown (.md) di Obsidian Vault lokal.
        Gunakan tool ini ketika pengguna meminta hasil rangkuman disimpan ke vault/Obsidian.
        Args:
            category: Nama subfolder kategori (misal: 'Backend/FastAPI' atau 'AI/Agentic').
            title: Judul catatan yang bersih, jelas, dan deskriptif.
            markdown_content: Isi lengkap catatan dalam format Markdown rapi dengan timestamp [MM:SS].
            video_id: ID video YouTube sumber (11 karakter) jika berasal dari video.
            index_summary: Ringkasan singkat 1-2 kalimat untuk katalog vault_index.json.
            tags: Daftar tag topik huruf kecil (misal: ['python', 'asyncio']).
        """
        trace = f"save_note_to_obsidian(category='{category}', title='{title}')"
        logger.info(f"[AGENT TOOL CALL] {trace}")
        print(f"[AGENT TOOL CALL] {trace}")
        executed_tools_log.append(trace)

        resolved_vid = video_id.strip() or last_fetched_video_id or None
        transcript_to_save = (
            last_fetched_transcript_text
            if resolved_vid and resolved_vid == last_fetched_video_id
            else None
        )

        try:
            save_res = save_markdown_to_vault(
                vault_path=vault_path,
                category=category,
                title=title,
                content=markdown_content,
                video_id=resolved_vid,
                transcript_text=transcript_to_save,
                index_summary=index_summary.strip() or f"Catatan pembelajaran mengenai {title}.",
                tags=tags or [],
            )
            rel_path = f"{save_res.category}/{save_res.file_name}"
            if rel_path not in cited_files:
                cited_files.append(rel_path)

            return _record_tool(
                "save_note_to_obsidian",
                {
                    "category": category,
                    "title": title,
                    "video_id": resolved_vid or "",
                    "index_summary": index_summary,
                    "tags": tags or [],
                },
                f"Sukses! Catatan berhasil disimpan ke '{rel_path}' ({save_res.bytes_written} bytes).",
            )
        except Exception as exc:
            return _record_tool(
                "save_note_to_obsidian",
                {"category": category, "title": title, "video_id": resolved_vid or ""},
                f"Error saat menyimpan catatan ke Obsidian: {str(exc)}",
            )

    # -------------------------------------------------------------------------
    # TOOL 6: Baca Target Belajar Aktif dari my_focus.md
    # -------------------------------------------------------------------------
    def get_learning_focus() -> dict:
        """Membaca konfigurasi target belajar aktif pengguna dari berkas my_focus.md.
        Wajib dipanggil sebelum memodifikasi target belajar agar topik lama tidak tertimpa.
        """
        trace = "get_learning_focus()"
        logger.info(f"[AGENT TOOL CALL] {trace}")
        print(f"[AGENT TOOL CALL] {trace}")
        executed_tools_log.append(trace)

        data = get_focus_targets(vault_path)
        return _record_tool(
            "get_learning_focus",
            {},
            {
                "topics": data.get("topics", []),
                "depth_preset": data.get("depth_preset", "deepdive"),
                "anti_goals": data.get("anti_goals", []),
            },
        )

    # -------------------------------------------------------------------------
    # TOOL 7: Perbarui Target Belajar di my_focus.md
    # -------------------------------------------------------------------------
    def update_learning_focus(
        topics: List[str],
        depth_preset: str = "deepdive",
        anti_goals: Optional[List[str]] = None,
    ) -> str:
        """Memperbarui berkas konfigurasi my_focus.md hanya jika pengguna secara eksplisit meminta perubahan fokus belajar.
        Args:
            topics: Daftar lengkap pilar topik belajar yang ingin disimpan.
            depth_preset: Preferensi kedalaman ('cheatsheet', 'deepdive', atau 'code_action').
            anti_goals: Daftar hal yang dihindari; jika None, pertahankan anti_goals yang sudah ada.
        """
        trace = f"update_learning_focus(topics={topics!r}, depth_preset='{depth_preset}')"
        logger.info(f"[AGENT TOOL CALL] {trace}")
        print(f"[AGENT TOOL CALL] {trace}")
        executed_tools_log.append(trace)

        normalized_depth = (depth_preset or "deepdive").strip().lower()
        valid_depth = (
            normalized_depth
            if normalized_depth in ("cheatsheet", "deepdive", "code_action")
            else "deepdive"
        )
        clean_topics = [t.strip().lstrip("#") for t in topics if t and t.strip()]

        resolved_anti_goals = anti_goals
        if resolved_anti_goals is None:
            resolved_anti_goals = get_focus_targets(vault_path).get("anti_goals", [])

        try:
            query_variations = generate_topic_query_variations(
                topics=clean_topics,
                depth_preset=valid_depth,
                client=gen_client,
            )
            save_focus_targets(
                vault_path,
                {
                    "topics": clean_topics,
                    "depth_preset": valid_depth,
                    "anti_goals": resolved_anti_goals,
                    "query_variations": query_variations,
                },
            )
            return _record_tool(
                "update_learning_focus",
                {
                    "topics": clean_topics,
                    "depth_preset": valid_depth,
                    "anti_goals": resolved_anti_goals,
                },
                (
                    f"Sukses! Target belajar di my_focus.md diperbarui "
                    f"(topics={clean_topics}, depth_preset='{valid_depth}')."
                ),
            )
        except Exception as exc:
            return _record_tool(
                "update_learning_focus",
                {"topics": clean_topics, "depth_preset": valid_depth},
                f"Error saat memperbarui my_focus.md: {str(exc)}",
            )

    # -------------------------------------------------------------------------
    # SYSTEM INSTRUCTION & EKSEKUSI AGENT (AUTOMATIC FUNCTION CALLING)
    # -------------------------------------------------------------------------
    existing_categories = get_existing_categories(vault_path)
    categories_hint = ", ".join(existing_categories) if existing_categories else "Belum ada kategori"

    system_instruction = (
        "Anda adalah StudyTube Level 2 Tool-Using Agent. Anda memiliki kendali otonom atas 7 tools "
        "untuk berinteraksi dengan Obsidian Vault lokal dan YouTube.\n\n"
        f"Kategori folder yang sudah ada di Vault saat ini: [{categories_hint}].\n\n"
        "PANDUAN PENGAMBILAN KEPUTUSAN:\n"
        "1. **Tanya Lintas Vault:** Jika pengguna bertanya tentang materi yang sudah dipelajari/disimpan, "
        "panggil `check_existing_vault()` terlebih dahulu, pilih berkas paling relevan, panggil "
        "`read_note_and_transcript(file_path)`, lalu jawab dengan sitasi `[nama-berkas.md]` dan timestamp `[MM:SS]`.\n"
        "2. **Kurasi Video Otonom:** Jika pengguna meminta dicarikan video lalu dirangkum/disimpan, jalankan berurutan:\n"
        "   a) Panggil `search_youtube_videos(query=...)` dengan kata kunci pencarian yang optimal.\n"
        "   b) Pilih 1 `video_id` yang paling berkualitas/relevan dari hasil pencarian.\n"
        "   c) Panggil `get_video_transcript(video_id=...)` untuk mengambil isi pembahasannya.\n"
        "   d) Susun catatan Markdown terstruktur (sertakan Core Mental Model, Poin Utama ber-timestamp `[MM:SS]`, dan contoh kode jika relevan).\n"
        "   e) Panggil `save_note_to_obsidian(...)` dengan kategori yang sesuai.\n"
        "3. **Pencarian Saja:** Jika pengguna hanya meminta rekomendasi video tanpa minta dirangkum/disimpan, "
        "cukup panggil `search_youtube_videos` dan sajikan daftar rekomendasinya.\n"
        "4. **Multi-Turn Working Memory:** Gunakan riwayat percakapan sebelumnya untuk memahami referensi lanjutan "
        "(seperti 'video kedua', 'catatan tadi', atau perbandingan topik sebelumnya). Jika butuh detail lengkap "
        "dari catatan atau transkrip video yang dirujuk, tetap panggil tool `read_note_and_transcript` atau `get_video_transcript`.\n"
        "5. Selalu berikan jawaban akhir dalam bahasa yang jelas, terstruktur, dan ringkas sesuai bahasa pengguna.\n"
        "6. **Manajemen Fokus Belajar (`my_focus.md`):**\n"
        "   - Wajib memanggil `get_learning_focus()` terlebih dahulu sebelum memodifikasi target belajar agar topik lama tidak hilang tertimpa (read-before-write).\n"
        "   - Hanya boleh memanggil `update_learning_focus(...)` jika pengguna secara eksplisit meminta menambah, menghapus, atau mengubah fokus belajar, kedalaman materi, atau anti-goals (jangan ubah `my_focus.md` jika pengguna hanya bertanya topik selingan biasa).\n"
        "7. **Penanganan Rate-Limit & Anti-Halusinasi Transkrip:**\n"
        "   - Jika `get_video_transcript` mengembalikan error `[RATE_LIMITED]` atau `'Layanan mungkin dibatasi'`, **LANGSUNG BERHENTI**: jangan mencoba `video_id` lain atau memanggil `search_youtube_videos` ulang.\n"
        "   - **DILARANG KERAS** mengarang rangkuman, contoh kode, atau timestamp `[MM:SS]` tanpa transkrip asli, dan **DILARANG** memanggil `save_note_to_obsidian` saat transkrip gagal diambil. Laporkan kendala pembatasan akses YouTube secara jujur kepada pengguna.\n"
        "8. **Penanganan Hasil Pencarian Kosong (`[NO_SEARCH_RESULTS]`):**\n"
        "   - Jika `search_youtube_videos` mengembalikan `[NO_SEARCH_RESULTS]`, agen **DILARANG** mengulang pencarian dengan kueri acak serupa dan **DILARANG** memanggil `save_note_to_obsidian`, melainkan wajib langsung menjawab bahwa video tidak ditemukan."
    )

    conversation_contents = _build_conversation_contents(
        user_message=user_message,
        history=history,
    )
    tools = [
        check_existing_vault,
        read_note_and_transcript,
        search_youtube_videos,
        get_video_transcript,
        save_note_to_obsidian,
        get_learning_focus,
        update_learning_focus,
    ]
    return {
        "gen_client": gen_client,
        "user_message": user_message,
        "eval_scenario_id": eval_scenario_id,
        "eval_category": eval_category,
        "executed_tools_log": executed_tools_log,
        "structured_tool_traces": structured_tool_traces,
        "cited_files": cited_files,
        "tools": tools,
        "system_instruction": system_instruction,
        "conversation_contents": conversation_contents,
    }


def _persist_eval_if_enabled(
    eval_scenario_id: Optional[str],
    eval_category: Optional[str],
    eval_log_path: Optional[Union[str, Path]],
    user_message: str,
    structured_tool_traces: List[dict],
    final_answer: str,
) -> None:
    if eval_scenario_id and eval_category:
        default_log_path = Path(__file__).resolve().parents[4] / "log_youtube.json"
        append_custom_eval_log(
            file_path=eval_log_path or default_log_path,
            scenario_id=eval_scenario_id,
            category=eval_category,
            user_input=user_message,
            tool_traces=structured_tool_traces,
            final_response=final_answer,
        )


def run_autonomous_curator_agent(
    user_message: str,
    history: Optional[Sequence[VaultChatMessage]] = None,
    client: Optional[genai.Client] = None,
    eval_scenario_id: Optional[str] = None,
    eval_category: Optional[str] = None,
    eval_log_path: Optional[Union[str, Path]] = None,
) -> VaultChatResponse:
    """Menjalankan Level 2 Tool-Using Agent untuk riset lintas vault maupun kurasi otonom."""
    session = _prepare_agent_session(
        user_message=user_message,
        history=history,
        client=client,
        eval_scenario_id=eval_scenario_id,
        eval_category=eval_category,
    )

    try:
        response = session["gen_client"].models.generate_content(
            model=settings.GEMINI_MODEL,
            contents=session["conversation_contents"],
            config=types.GenerateContentConfig(
                system_instruction=session["system_instruction"],
                tools=session["tools"],
                temperature=0.2,
            ),
        )

        final_answer = (response.text or "").strip() or "Tugas selesai dieksekusi oleh agen."

        _persist_eval_if_enabled(
            session["eval_scenario_id"],
            session["eval_category"],
            eval_log_path,
            session["user_message"],
            session["structured_tool_traces"],
            final_answer,
        )

        return VaultChatResponse(
            success=True,
            answer=final_answer,
            cited_files=session["cited_files"],
            routed_count=len(session["cited_files"]),
            tool_trace=session["executed_tools_log"],
        )

    except Exception as exc:
        raise LLMServiceError(
            f"Gagal menjalankan eksekusi Level 2 Agent: {str(exc)}",
            details={"user_message": session["user_message"], "error": str(exc)},
        ) from exc


def _sse_event(payload: Dict[str, Any]) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


def stream_autonomous_curator_agent(
    user_message: str,
    history: Optional[Sequence[VaultChatMessage]] = None,
    client: Optional[genai.Client] = None,
    eval_scenario_id: Optional[str] = None,
    eval_category: Optional[str] = None,
    eval_log_path: Optional[Union[str, Path]] = None,
) -> Generator[str, None, None]:
    """Menjalankan Level 2 Agent secara streaming (SSE) dengan manual function calling."""
    session = _prepare_agent_session(
        user_message=user_message,
        history=history,
        client=client,
        eval_scenario_id=eval_scenario_id,
        eval_category=eval_category,
    )
    tool_map = {fn.__name__: fn for fn in session["tools"]}
    contents = list(session["conversation_contents"])
    config = types.GenerateContentConfig(
        system_instruction=session["system_instruction"],
        tools=session["tools"],
        temperature=0.2,
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
    )

    final_parts: List[str] = []
    hit_tool_limit = False

    try:
        for turn_idx in range(MAX_TOOL_ROUNDS + 1):
            pending_calls = []
            model_parts = []
            turn_text_parts: List[str] = []

            stream = session["gen_client"].models.generate_content_stream(
                model=settings.GEMINI_MODEL,
                contents=contents,
                config=config,
            )

            for chunk in stream:
                candidates = getattr(chunk, "candidates", None) or []
                cand_content = getattr(candidates[0], "content", None) if candidates else None
                cand_parts = getattr(cand_content, "parts", None) if cand_content else None

                if isinstance(cand_parts, list) and cand_parts:
                    for part in cand_parts:
                        model_parts.append(part)
                        fc = getattr(part, "function_call", None)
                        if fc:
                            pending_calls.append(fc)
                            yield _sse_event({"type": "tool", "name": fc.name})
                        part_text = getattr(part, "text", None)
                        if part_text and not getattr(part, "thought", False):
                            turn_text_parts.append(part_text)
                            yield _sse_event({"type": "token", "text": part_text})
                    continue

                chunk_calls = getattr(chunk, "function_calls", None) or []
                if chunk_calls:
                    for fc in chunk_calls:
                        pending_calls.append(fc)
                        model_parts.append(types.Part(function_call=fc))
                        yield _sse_event({"type": "tool", "name": fc.name})

                chunk_text = getattr(chunk, "text", None)
                if chunk_text:
                    turn_text_parts.append(chunk_text)
                    model_parts.append(types.Part.from_text(text=chunk_text))
                    yield _sse_event({"type": "token", "text": chunk_text})

            if pending_calls:
                if turn_idx >= MAX_TOOL_ROUNDS:
                    hit_tool_limit = True
                    break
                contents.append(types.Content(role="model", parts=model_parts))
                fn_response_parts = []
                for fc in pending_calls:
                    fn = tool_map.get(fc.name)
                    args = dict(fc.args) if getattr(fc, "args", None) else {}
                    if fn is not None:
                        result = fn(**args)
                    else:
                        result = f"Error: Tool '{fc.name}' tidak ditemukan."
                    fn_response_parts.append(
                        types.Part.from_function_response(
                            name=fc.name,
                            response={"result": result},
                        )
                    )
                contents.append(types.Content(role="user", parts=fn_response_parts))
                continue

            final_parts.extend(turn_text_parts)
            break

        if hit_tool_limit and not final_parts:
            fallback_msg = (
                "Batas maksimum iterasi tool tercapai tanpa hasil akhir yang lengkap. "
                "Silakan periksa kembali kata kunci atau permintaan Anda."
            )
            final_parts.append(fallback_msg)
            yield _sse_event({"type": "token", "text": fallback_msg})

        final_answer = "".join(final_parts).strip() or "Tugas selesai dieksekusi oleh agen."
        _persist_eval_if_enabled(
            session["eval_scenario_id"],
            session["eval_category"],
            eval_log_path,
            session["user_message"],
            session["structured_tool_traces"],
            final_answer,
        )

        yield _sse_event(
            {
                "type": "done",
                "answer": final_answer,
                "cited_files": session["cited_files"],
                "routed_count": len(session["cited_files"]),
                "tool_trace": session["executed_tools_log"],
            }
        )
    except Exception as exc:
        yield _sse_event({"type": "error", "message": f"Gagal menjalankan agen: {str(exc)}"})