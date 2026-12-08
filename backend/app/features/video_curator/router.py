"""FastAPI APIRouter for Video Curator & Obsidian Vault Features.

Exposes endpoints for video processing, review-first synthesis, in-memory Q&A,
and local Obsidian Vault interactions.
"""

from pathlib import Path
from typing import Optional
from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import StreamingResponse

from app.core.config import settings, update_vault_config
from app.features.video_curator.schemas import (
    FocusTargetConfig,
    FocusTargetResponse,
    ProcessVideoRequest,
    ProcessVideoResponse,
    RadarDiscoverRequest,
    RadarDiscoverResponse,
    SaveVaultRequest,
    SaveVaultResponse,
    SaveQuizRequest,
    SaveQuizResponse,
    SynthesizeVideoResponse,
    UpdateVaultSettingsRequest,
    VaultChatRequest,
    VaultChatResponse,
    VaultNotesResponse,
    VaultSettingsResponse,
    VideoQARequest,
    VideoQAResponse,
    VideoQuizRequest,
    VideoQuizResponse,
)
from app.features.video_curator.service import (
    answer_vault_chat,
    answer_video_question,
    generate_active_recall_quiz,
    generate_topic_query_variations,
    list_vault_notes,
    process_video_curation,
    synthesize_video_pipeline,
    triage_radar_videos,
)
from app.features.video_curator.tools.obsidian_tool import (
    get_focus_targets,
    save_focus_targets,
    save_markdown_to_vault,
    append_or_update_quiz_in_vault,
    get_quiz_data,
)

from app.features.video_curator.services.agent_sevice import (
    run_autonomous_curator_agent,
    stream_autonomous_curator_agent,
)
from app.features.video_curator.services.transcript_service import get_cached_transcript
from app.features.video_curator.tools.youtube_tool import extract_video_id, fetch_youtube_transcript

router = APIRouter(prefix="/api/v1/video", tags=["Video Curator"])
vault_router = APIRouter(prefix="/api/v1/vault", tags=["Obsidian Vault"])
focus_router = APIRouter(prefix="/api/v1/focus", tags=["Focus Studio"])
radar_router = APIRouter(prefix="/api/v1/radar", tags=["Learning Radar"])


@router.post(
    "/process",
    response_model=ProcessVideoResponse,
    status_code=status.HTTP_200_OK,
    summary="Kurasi & Rangkum Video ke Obsidian Vault (Langsung)",
    description=(
        "Mengekstrak transkrip YouTube, merangkum konten menggunakan Gemini AI "
        "sesuai konfigurasi parameter, dan menyimpan berkas Markdown langsung ke "
        "subfolder kategori di Obsidian Vault lokal."
    ),
)
def process_video(payload: ProcessVideoRequest) -> ProcessVideoResponse:
    """Endpoint untuk kurasi video YouTube dan persistensi file Obsidian langsung."""
    return process_video_curation(request=payload)


@router.post(
    "/synthesize",
    response_model=SynthesizeVideoResponse,
    status_code=status.HTTP_200_OK,
    summary="Sintesis Materi Video (Review-First, Tanpa Simpan Fisik)",
    description=(
        "Mengekstrak transkrip YouTube, merangkum materi dengan Gemini AI, "
        "dan mengembalikan konten Markdown untuk ditinjau tanpa menulis ke disk."
    ),
)
def synthesize_video(payload: ProcessVideoRequest) -> SynthesizeVideoResponse:
    """Endpoint sintesis materi in-memory untuk alur review-first."""
    return synthesize_video_pipeline(request=payload)


@router.post(
    "/qa",
    response_model=VideoQAResponse,
    status_code=status.HTTP_200_OK,
    summary="Ask & Jump Q&A Berbasis Transkrip In-Memory",
    description=(
        "Menjawab pertanyaan spesifik mengenai isi materi video aktif "
        "berdasarkan transkrip di memori tanpa memuat ulang video."
    ),
)
async def video_qa(payload: VideoQARequest) -> VideoQAResponse:
    """Endpoint untuk sesi tanya-jawab interaktif berbasis video aktif."""
    return answer_video_question(
        video_id=payload.video_id,
        question=payload.question,
    )

@router.post(
    "/quiz",
    response_model=VideoQuizResponse,
    status_code=status.HTTP_200_OK,
    summary="Active Recall Quiz & Flashcards Generator",
    description=(
        "Menghasilkan kuis pilihan ganda konseptual dan flashcard interaktif "
        "berdasarkan materi video aktif untuk memperkuat retensi belajar."
    ),
)
async def video_quiz(payload: VideoQuizRequest) -> VideoQuizResponse:
    """Endpoint untuk kuis active recall dan flashcard materi video."""
    return generate_active_recall_quiz(
        video_id=payload.video_id,
        markdown_content=payload.markdown_content,
        num_questions=payload.num_questions,
    )



def _resolve_raw_transcript(payload: SaveVaultRequest) -> Optional[str]:
    """Ensures Markdown notes are never persisted as raw transcripts in _transcripts/."""
    raw_transcript = (payload.transcript_text or "").strip()

    if raw_transcript and not raw_transcript.lstrip().startswith("---"):
        return raw_transcript

    vid = payload.video_id
    if not vid:
        try:
            vid = extract_video_id(payload.content)
        except Exception:
            vid = None

    if not vid:
        return None

    cached = get_cached_transcript(vid)
    if cached:
        return cached.formatted_text

    try:
        return fetch_youtube_transcript(vid).formatted_text
    except Exception:
        return None


@vault_router.post(
    "/save",
    response_model=SaveVaultResponse,
    status_code=status.HTTP_200_OK,
    summary="Simpan Catatan ke Obsidian Vault Lokal",
    description="Menuliskan berkas catatan markdown ke subfolder kategori di Obsidian Vault lokal.",
)
def save_vault_note(payload: SaveVaultRequest) -> SaveVaultResponse:
    """Persistensi berkas markdown yang telah ditinjau ke Obsidian Vault."""
    raw_transcript = _resolve_raw_transcript(payload)

    res = save_markdown_to_vault(
        vault_path=settings.curator_vault_path,
        category=payload.category,
        title=payload.title,
        content=payload.content,
        video_id=payload.video_id,
        transcript_text=raw_transcript,
        index_summary=payload.index_summary,
        tags=payload.tags,
        quiz_data=payload.quiz_data,
        auto_link=payload.auto_link,
    )
    return SaveVaultResponse(
        success=True,
        file_name=res.file_name,
        file_path=str(res.file_path),
        category=res.category,
        bytes_written=res.bytes_written,
        message="Catatan berhasil diarsipkan ke Obsidian Vault.",
    )

@vault_router.post(
    "/quiz/save",
    response_model=SaveQuizResponse,
    status_code=status.HTTP_200_OK,
    summary="Simpan Kuis Active Recall ke Obsidian Vault",
    description="Menyimpan file JSON kuis dan menyematkan bagian kuis di file markdown yang ada di vault.",
)
def save_quiz_note(payload: SaveQuizRequest) -> SaveQuizResponse:
    """Persistensi kuis Active Recall dan pembaruan catatan fisik di Obsidian."""
    res = append_or_update_quiz_in_vault(
        vault_path=settings.curator_vault_path,
        video_id=payload.video_id,
        quiz_data=payload.quiz_data,
        file_path=payload.file_path,
    )
    return SaveQuizResponse(
        success=True,
        video_id=payload.video_id,
        quiz_path=res.get("quiz_path"),
        file_path=res.get("file_path"),
        message=res.get("message", "Kuis Active Recall berhasil disimpan ke Obsidian Vault."),
    )


@vault_router.get(
    "/quiz",
    response_model=VideoQuizResponse,
    status_code=status.HTTP_200_OK,
    summary="Ambil Kuis Tersimpan dari Obsidian Vault",
    description="Membaca data kuis dan flashcard dari _quizzes/<video_id>.json.",
)
def get_vault_quiz(
    video_id: str = Query(..., description="11-char YouTube video ID"),
) -> VideoQuizResponse:
    """Membaca data kuis yang pernah diarsipkan di vault."""
    quiz_dict = get_quiz_data(settings.curator_vault_path, video_id)
    if not quiz_dict:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Kuis untuk video ID {video_id} tidak ditemukan di Obsidian Vault.",
        )
    return VideoQuizResponse(
        success=True,
        video_id=quiz_dict.get("video_id", video_id),
        total_questions=quiz_dict.get("total_questions", len(quiz_dict.get("questions", []))),
        questions=quiz_dict.get("questions", []),
    )



@vault_router.get(
    "/settings",
    response_model=VaultSettingsResponse,
    status_code=status.HTTP_200_OK,
    summary="Ambil Konfigurasi Obsidian Vault",
    description="Mengambil informasi konfigurasi direktori Obsidian Vault dan subfolder kurator saat ini.",
)
def get_vault_settings() -> VaultSettingsResponse:
    """Membaca path vault aktif dan status keberadaannya di disk."""
    vault_dir = Path(settings.OBSIDIAN_VAULT_PATH).expanduser().resolve()
    curator_dir = settings.curator_vault_path
    notes = list_vault_notes(curator_dir)
    return VaultSettingsResponse(
        success=True,
        vault_path=str(settings.OBSIDIAN_VAULT_PATH),
        curator_folder_name=settings.CURATOR_FOLDER_NAME,
        curator_vault_path=str(curator_dir),
        exists=vault_dir.exists(),
        writable=True,
        total_notes=len(notes),
        gemini_model=settings.GEMINI_MODEL,
        has_api_key=bool(settings.GEMINI_API_KEY),
        message="Konfigurasi Obsidian Vault berhasil diambil.",
    )


@vault_router.post(
    "/settings",
    response_model=VaultSettingsResponse,
    status_code=status.HTTP_200_OK,
    summary="Perbarui Konfigurasi Lokasi Obsidian Vault",
    description="Mengubah lokasi root Obsidian Vault dan subfolder kurator secara dinamis dan persisten.",
)
def update_vault_settings(payload: UpdateVaultSettingsRequest) -> VaultSettingsResponse:
    """Mengubah konfigurasi path Obsidian Vault dari UI."""
    try:
        res = update_vault_config(
            vault_path=payload.vault_path,
            curator_folder_name=payload.curator_folder_name,
            gemini_model=payload.gemini_model,
            gemini_api_key=payload.gemini_api_key,
        )
        curator_dir = settings.curator_vault_path
        notes = list_vault_notes(curator_dir)
        return VaultSettingsResponse(
            success=True,
            vault_path=res["vault_path"],
            curator_folder_name=res["curator_folder_name"],
            curator_vault_path=res["curator_vault_path"],
            exists=Path(res["vault_path"]).exists(),
            writable=True,
            total_notes=len(notes),
            gemini_model=settings.GEMINI_MODEL,
            has_api_key=bool(settings.GEMINI_API_KEY),
            message="Lokasi Obsidian Vault berhasil diperbarui.",
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Gagal mengatur lokasi Obsidian Vault: {str(exc)}",
        ) from exc


@vault_router.get(
    "/notes",
    response_model=VaultNotesResponse,
    status_code=status.HTTP_200_OK,
    summary="Daftar Catatan di Obsidian Vault",
    description="Mengambil daftar seluruh berkas markdown yang tersimpan di direktori Obsidian Vault.",
)
def get_vault_notes() -> VaultNotesResponse:
    """Mengembalikan daftar catatan lokal untuk tampilan Riwayat Vault."""
    notes = list_vault_notes(settings.curator_vault_path)
    return VaultNotesResponse(
        success=True,
        notes=notes,
        total=len(notes),
    )


@vault_router.get(
    "/note",
    status_code=status.HTTP_200_OK,
    summary="Baca Konten Catatan dari Obsidian Vault",
    description="Membaca teks berkas markdown berdasarkan path relatif maupun absolut di direktori vault.",
)
def get_vault_note_content(path: str = Query(..., description="Relative atau absolute path file markdown")):
    """Membaca isi berkas catatan lokal."""
    raw_path = Path(path).expanduser()
    curator_root = Path(settings.curator_vault_path).expanduser().resolve()
    vault_root = Path(settings.OBSIDIAN_VAULT_PATH).expanduser().resolve()

    # Jika path bersifat relatif, gabungkan dengan folder curator_root terlebih dahulu
    if not raw_path.is_absolute():
        file_path = (curator_root / raw_path).resolve()
        if not file_path.exists():
            file_path = (vault_root / raw_path).resolve()
    else:
        file_path = raw_path.resolve()

    # Security check: pastikan berkas berada di dalam folder Obsidian Vault
    is_inside_curator = str(file_path).startswith(str(curator_root))
    is_inside_vault = str(file_path).startswith(str(vault_root))

    if not (is_inside_curator or is_inside_vault):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Berkas berada di luar batas Obsidian Vault yang diizinkan.",
        )

    if not file_path.exists() or not file_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Berkas catatan tidak ditemukan di Obsidian Vault.",
        )

    content = file_path.read_text(encoding="utf-8")
    return {
        "success": True,
        "file_name": file_path.name,
        "title": file_path.stem.replace("-", " ").capitalize(),
        "file_path": str(file_path),
        "content": content,
    }


# @vault_router.post(
#     "/chat",
#     response_model=VaultChatResponse,
#     status_code=status.HTTP_200_OK,
#     summary="Dialog Lintas Catatan Vault (2-Stage Router RAG)",
#     description="Menjawab pertanyaan global pengguna berbasis katalog vault_index.json dan dokumen catatan lokal.",
# )
# def chat_vault(payload: VaultChatRequest) -> VaultChatResponse:
#     """Endpoint untuk RAG multi-catatan menggunakan 2-stage hierarchical router."""
#     return answer_vault_chat(question=payload.question)
@vault_router.post("/chat", response_model=VaultChatResponse)
async def chat_vault(payload: VaultChatRequest):
    """Endpoint unified Level 2 Agent (Tanya Lintas Vault + Autonomous YouTube Curator)."""
    return run_autonomous_curator_agent(
        user_message=payload.question,
        history=payload.history,
        eval_scenario_id=payload.eval_scenario_id,
        eval_category=payload.eval_category,
    )


@vault_router.post("/chat/stream")
def chat_vault_stream(payload: VaultChatRequest) -> StreamingResponse:
    """SSE streaming endpoint for Level 2 Agent (real-time tool status and token output)."""
    return StreamingResponse(
        stream_autonomous_curator_agent(
            user_message=payload.question,
            history=payload.history,
            eval_scenario_id=payload.eval_scenario_id,
            eval_category=payload.eval_category,
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@focus_router.get(
    "",
    response_model=FocusTargetResponse,
    status_code=status.HTTP_200_OK,
    summary="Ambil Target Belajar dari my_focus.md",
    description="Membaca konfigurasi pilar topik dan sasaran belajar pengguna dari berkas lokal my_focus.md.",
)
def get_focus() -> FocusTargetResponse:
    """Mengembalikan konfigurasi target belajar aktif."""
    data = get_focus_targets(settings.curator_vault_path)
    return FocusTargetResponse(
        success=True,
        topics=data.get("topics", []),
        depth_preset=data.get("depth_preset", "deepdive"),
        anti_goals=data.get("anti_goals", []),
        query_variations=data.get("query_variations", {}),
        raw_markdown=data.get("raw_markdown", ""),
        is_custom=data.get("is_custom", False),
    )


@focus_router.post(
    "",
    response_model=FocusTargetResponse,
    status_code=status.HTTP_200_OK,
    summary="Simpan Target Belajar ke my_focus.md",
    description="Menyimpan atau memperbarui berkas my_focus.md secara fisik di root Obsidian Vault.",
)
def update_focus(payload: FocusTargetConfig) -> FocusTargetResponse:
    """Menulis konfigurasi target belajar ke my_focus.md."""
    # Pre-compute query variations if not provided and topics exist
    vars_to_save = payload.query_variations
    if not vars_to_save and payload.topics:
        try:
            vars_to_save = generate_topic_query_variations(
                topics=payload.topics,
                depth_preset=payload.depth_preset,
            )
        except Exception:
            vars_to_save = {}

    data_to_save = payload.model_dump()
    data_to_save["query_variations"] = vars_to_save

    res = save_focus_targets(settings.curator_vault_path, data_to_save)
    return FocusTargetResponse(
        success=True,
        topics=res.get("topics", []),
        depth_preset=res.get("depth_preset", "deepdive"),
        anti_goals=res.get("anti_goals", []),
        query_variations=res.get("query_variations", {}),
        raw_markdown=res.get("raw_markdown", ""),
        file_path=res.get("file_path"),
        is_custom=True,
    )


@focus_router.post(
    "/variations",
    status_code=status.HTTP_200_OK,
    summary="Pre-komputasi Variasi Kueri YouTube via Gemini",
    description="Menghasilkan variasi kata kunci YouTube untuk pilar topik agar pencarian radar kaya variasi tanpa latensi on-the-fly.",
)
def generate_variations(payload: FocusTargetConfig):
    """Menghasilkan variasi kueri eksplorasi secara offline/asinkron."""
    variations = generate_topic_query_variations(
        topics=payload.topics,
        depth_preset=payload.depth_preset,
    )
    return {"success": True, "variations": variations}


@radar_router.post(
    "/discover",
    response_model=RadarDiscoverResponse,
    status_code=status.HTTP_200_OK,
    summary="Autonomous Learning Radar (Scrape Wide & Lazy Micro-Triage)",
    description="Menemukan video YouTube kandidat secara deterministik (24 item), deduplikasi 3-layer, dan batch micro-triage per 6 video.",
)
def discover_radar(payload: RadarDiscoverRequest) -> RadarDiscoverResponse:
    """Pencarian video cerdas berdasarkan pilar minat target belajar."""
    return triage_radar_videos(
        query=payload.query,
        sort_by=payload.sort_by,
        search_id=payload.search_id,
        dismissed_ids=payload.dismissed_ids,
    )
