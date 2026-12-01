"""Autonomous Level 2 Tool-Using Agent Service.

Implements native Google GenAI Automatic Function Calling (AFC) so the LLM
dynamically decides which tools to invoke (YouTube search, transcript extraction,
vault catalog lookup, note reading, and physical Obsidian file persistence).
"""

import logging
from typing import List, Optional, Sequence
from google import genai
from google.genai import types

from app.core.config import settings
from app.core.errors import LLMServiceError
from app.features.video_curator.schemas import VaultChatMessage, VaultChatResponse
from app.features.video_curator.services.llm_client import get_genai_client
from app.features.video_curator.services.transcript_service import store_cached_transcript
from app.features.video_curator.tools.obsidian_tool import (
    get_existing_categories,
    get_vault_index,
    save_markdown_to_vault,
)
from app.features.video_curator.tools.radar_tool import search_candidate_videos
from app.features.video_curator.tools.youtube_tool import fetch_youtube_transcript

logger = logging.getLogger("level2_agent")

MAX_WORKING_MEMORY_MESSAGES = 8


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


def run_autonomous_curator_agent(
    user_message: str,
    history: Optional[Sequence[VaultChatMessage]] = None,
    client: Optional[genai.Client] = None,
) -> VaultChatResponse:
    """Menjalankan Level 2 Tool-Using Agent untuk riset lintas vault maupun kurasi otonom.

    Args:
        user_message: Pertanyaan atau perintah bebas dari pengguna.
        history: Riwayat percakapan ringan sebelumnya (sliding window).
        client: Opsional instance genai.Client (berguna untuk testing/mocking).

    Returns:
        VaultChatResponse berisi jawaban akhir, daftar berkas sitasi, routed_count, dan tool_trace.
    """
    vault_path = settings.curator_vault_path
    gen_client = client or get_genai_client()

    executed_tools_log: List[str] = []
    cited_files: List[str] = []
    last_fetched_transcript_text: str = ""
    last_fetched_video_id: str = ""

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
            return [{"info": "Obsidian Vault masih kosong, belum ada catatan tersimpan."}]
        return items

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
            return f"Error: Berkas '{file_path}' tidak ditemukan di dalam Obsidian Vault."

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

        return content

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
                return [{"info": f"Tidak ditemukan video relevan untuk query '{query}'."}]

            return [
                {
                    "video_id": v.video_id,
                    "title": v.title,
                    "channel": v.channel,
                    "duration": v.duration_str,
                    "description": v.description[:250],
                }
                for v in result.candidates
            ]
        except Exception as exc:
            return [{"error": f"Gagal mencari video YouTube: {str(exc)}"}]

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
            return tr.formatted_text[:16000]
        except Exception as exc:
            return f"Error mengambil transkrip untuk video_id '{video_id}': {str(exc)}"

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

            return f"Sukses! Catatan berhasil disimpan ke '{rel_path}' ({save_res.bytes_written} bytes)."
        except Exception as exc:
            return f"Error saat menyimpan catatan ke Obsidian: {str(exc)}"

    # -------------------------------------------------------------------------
    # SYSTEM INSTRUCTION & EKSEKUSI AGENT (AUTOMATIC FUNCTION CALLING)
    # -------------------------------------------------------------------------
    existing_categories = get_existing_categories(vault_path)
    categories_hint = ", ".join(existing_categories) if existing_categories else "Belum ada kategori"

    system_instruction = (
        "Anda adalah StudyTube Level 2 Tool-Using Agent. Anda memiliki kendali otonom atas 5 tools "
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
        "5. Selalu berikan jawaban akhir dalam bahasa yang jelas, terstruktur, dan ringkas sesuai bahasa pengguna."
    )

    conversation_contents = _build_conversation_contents(
        user_message=user_message,
        history=history,
    )

    try:
        response = gen_client.models.generate_content(
            model=settings.GEMINI_MODEL,
            contents=conversation_contents,
            config=types.GenerateContentConfig(
                system_instruction=system_instruction,
                tools=[
                    check_existing_vault,
                    read_note_and_transcript,
                    search_youtube_videos,
                    get_video_transcript,
                    save_note_to_obsidian,
                ],
                temperature=0.2,
            ),
        )

        final_answer = (response.text or "").strip()
        if not final_answer:
            final_answer = "Tugas selesai dieksekusi oleh agen."

        return VaultChatResponse(
            success=True,
            answer=final_answer,
            cited_files=cited_files,
            routed_count=len(cited_files),
            tool_trace=executed_tools_log,
        )

    except Exception as exc:
        raise LLMServiceError(
            f"Gagal menjalankan eksekusi Level 2 Agent: {str(exc)}",
            details={"user_message": user_message, "error": str(exc)},
        ) from exc