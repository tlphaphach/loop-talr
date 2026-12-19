from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


StickerKind = Literal["text", "image", "gif"]
StickerShape = Literal["none", "pill", "rounded_rect", "circle"]
FontFamily = Literal["baloo2", "be_vietnam_pro", "nunito", "patrick_hand", "playfair"]


class StickerItem(BaseModel):
    id: str = Field(..., min_length=1, max_length=64)
    kind: StickerKind
    x_pct: float = Field(default=16.0, ge=0.0, le=100.0)
    y_pct: float = Field(default=15.0, ge=0.0, le=100.0)
    width_pct: float = Field(default=20.0, ge=5.0, le=60.0)
    opacity: float = Field(default=1.0, ge=0.1, le=1.0)
    rotation: float = Field(default=0.0, ge=-180.0, le=180.0)
    mirror: bool = False
    asset_filename: str | None = None
    text: str = Field(default="", max_length=300)
    font_size: int = Field(default=38, ge=18, le=96)
    font_family: FontFamily = "baloo2"
    text_color: str = "#5C1624"
    shape: StickerShape = "pill"
    sticker_color: str = "#C9A6AC"


class StickerUploadResponse(BaseModel):
    asset_filename: str
    kind: Literal["image", "gif"]
    preview_url: str
    width: int
    height: int


class VideoTemplateConfig(BaseModel):
    enabled: bool = False
    channel_name: str = Field(default="", max_length=120)
    bg_fill_mode: Literal["black", "blur", "solid"] = "blur"
    bg_solid_color: str = "#FDE4EA"
    blur_strength: int = Field(default=28, ge=5, le=60)
    stickers: list[StickerItem] = Field(default_factory=list, max_length=8)
    channel_position: Literal["top_left", "top_right", "bottom_left"] = "top_left"
    channel_font_size: int = Field(default=48, ge=20, le=96)
    channel_text_color: str = "#FFFFFF"
    channel_stroke_color: str = "#000000"
    channel_stroke_width: int = Field(default=4, ge=0, le=12)
    channel_shadow: bool = True
    channel_margin_x: int = Field(default=48, ge=16, le=200)
    channel_margin_y: int = Field(default=40, ge=16, le=200)
    subscribe_style: Literal["state_toggle", "bounce", "pulse", "none"] = "state_toggle"
    subscribe_scale: float = Field(default=1.0, ge=0.6, le=1.6)
    subscribe_margin_x: int = Field(default=48, ge=16, le=200)
    subscribe_margin_y: int = Field(default=44, ge=16, le=200)
    thumbnail_intro_enabled: bool = True
    thumbnail_intro_sec: float = Field(default=2.0, ge=1.0, le=10.0)
    thumbnail_fit_mode: Literal["cover", "contain_blur", "contain_black"] = "cover"
    bgm_volume: int = Field(default=15, ge=1, le=50)
    bgm_start_mode: Literal["from_start", "after_intro"] = "from_start"


class BrandPresetSaveRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    project_id: str
    template: VideoTemplateConfig


class ProjectCreate(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    story_source: Literal["ai", "paste"] = "ai"


class ProjectUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    status: Literal["draft", "in_progress", "completed"] | None = None
    current_step: int | None = Field(default=None, ge=1, le=5)
    story_source: Literal["ai", "paste"] | None = None
    prompt_text: str | None = None
    story_text: str | None = None
    target_words: int | None = Field(default=None, ge=300, le=100000)
    llm_model: str | None = None
    prompt_tokens: int | None = Field(default=None, ge=0)
    completion_tokens: int | None = Field(default=None, ge=0)
    tts_engine: str | None = None
    tts_voice: str | None = None
    tts_speed: float | None = Field(default=None, ge=0.5, le=2.0)
    tts_options: dict[str, Any] | None = None
    audio_path: str | None = None
    audio_duration_sec: float | None = Field(default=None, ge=0)
    intro_text: str | None = None
    intro_audio_path: str | None = None
    intro_audio_duration_sec: float | None = Field(default=None, ge=0)
    bgm_audio_path: str | None = None
    bgm_audio_duration_sec: float | None = Field(default=None, ge=0)
    thumbnail_path: str | None = None
    output_thumbnail_path: str | None = None
    video_template: VideoTemplateConfig | dict[str, Any] | None = None
    bg_video_path: str | None = None
    export_preset: Literal["keep_original", "youtube_16_9", "tiktok_9_16"] | None = None
    output_video_path: str | None = None


class ProjectResponse(BaseModel):
    id: str
    title: str
    status: str
    current_step: int
    story_source: str
    prompt_text: str
    story_text: str
    word_count: int
    target_words: int = 2500
    llm_model: str | None
    prompt_tokens: int
    completion_tokens: int
    tts_engine: str | None
    tts_voice: str | None
    tts_speed: float
    tts_options: dict[str, Any]
    audio_path: str | None
    audio_duration_sec: float | None
    intro_text: str = ""
    intro_audio_path: str | None = None
    intro_audio_duration_sec: float | None = None
    bgm_audio_path: str | None = None
    bgm_audio_duration_sec: float | None = None
    thumbnail_path: str | None = None
    output_thumbnail_path: str | None = None
    video_template: dict[str, Any] = Field(default_factory=dict)
    bg_video_path: str | None
    export_preset: str
    output_video_path: str | None
    created_at: str
    updated_at: str


class ProjectListResponse(BaseModel):
    projects: list[ProjectResponse]


class PreferenceValue(BaseModel):
    value: Any


class HealthResponse(BaseModel):
    status: Literal["ok", "warning", "error"]
    ram_available_mb: float
    ram_total_mb: float
    disk_free_mb: float
    disk_total_mb: float
    ffmpeg_ready: bool
    ffmpeg_path: str | None
    ollama_running: bool
    ollama_model_ready: bool
    ollama_model: str
    llm_backend: Literal["ollama", "managed"] = "managed"
    llm_runtime_ready: bool = False
    llm_model_ready: bool = False
    llm_on_demand_supported: bool = True
    warnings: list[str]


class JobResponse(BaseModel):
    job_id: str
    project_id: str
    job_type: str
    trace_id: str
    status: str
    stage: str
    progress: float
    message_en: str
    message_vi: str
    result: dict[str, Any] | None = None
    error: dict[str, Any] | None = None


class StoryGenerateRequest(BaseModel):
    prompt: str = Field(..., min_length=1, max_length=4000)
    length: Literal["short", "medium", "long"] = "medium"
    target_words: int | None = Field(default=None, ge=300, le=100000)
    resume_from_scene: int | None = Field(default=None, ge=1)
    model: str | None = None


class StoryMemoryResponse(BaseModel):
    project_id: str
    genre_mode: str = "general"
    narrative_bridge: str = ""
    outline: list[dict[str, Any]] = Field(default_factory=list)
    checkpoints: list[dict[str, Any]] = Field(default_factory=list)


class StoryTranscribeResponse(BaseModel):
    text: str
    language: str
    duration_sec: float
    model: str


class StoryStatusResponse(BaseModel):
    ollama_running: bool
    ollama_model_ready: bool
    ollama_model: str
    llm_backend: Literal["ollama", "managed"] = "managed"
    llm_runtime_ready: bool = False
    llm_model_ready: bool = False
    llm_on_demand_supported: bool = True
    stt_available: bool
    whisper_model: str


class NarratorSampleRequest(BaseModel):
    engine: str
    voice: str
    speed: float = Field(default=1.0, ge=0.5, le=2.0)
    options: dict[str, Any] = Field(default_factory=dict)
    sample_text: str | None = Field(default=None, max_length=400)


class NarratorSampleResponse(BaseModel):
    audio_url: str
    duration_sec: float
    engine: str
    voice: str
    sample_text: str


class NarratorGenerateRequest(BaseModel):
    engine: str
    voice: str
    speed: float = Field(default=1.0, ge=0.5, le=2.0)
    options: dict[str, Any] = Field(default_factory=dict)
    intro_text: str | None = None


class TTSEnginesResponse(BaseModel):
    engines: list[dict[str, Any]]
    default_tts_config: dict[str, Any] | None = None


class TTSDownloadRequest(BaseModel):
    voice: str | None = None
    force_replace: bool = False


class ThumbnailInfoResponse(BaseModel):
    present: bool = False
    filename: str | None = None
    preview_url: str | None = None
    export_url: str | None = None
    download_url: str | None = None
    width: int | None = None
    height: int | None = None


class BgmInfoResponse(BaseModel):
    present: bool = False
    filename: str | None = None
    audio_url: str | None = None
    duration_sec: float | None = None


class BackgroundInfoResponse(BaseModel):
    source: Literal["default", "custom"]
    filename: str
    preview_url: str
    width: int
    height: int
    duration_sec: float
    fps: float
    codec: str
    file_size_bytes: int
    audio_duration_sec: float | None = None
    intro_audio_duration_sec: float | None = None
    loop_count: int
    export_preset: Literal["keep_original", "youtube_16_9", "tiktok_9_16"]
    output_ready: bool = False
    output_url: str | None = None
    thumbnail: ThumbnailInfoResponse = Field(default_factory=ThumbnailInfoResponse)
    bgm: BgmInfoResponse = Field(default_factory=BgmInfoResponse)
    video_template: VideoTemplateConfig = Field(default_factory=VideoTemplateConfig)


class VideoRenderRequest(BaseModel):
    export_preset: Literal["keep_original", "youtube_16_9", "tiktok_9_16"] | None = None
    video_template: VideoTemplateConfig | None = None


class StepTimingItem(BaseModel):
    step_name: Literal["story", "narrator", "background", "render"]
    duration_ms: int
    runs: int
    last_ended_at: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class OutputVideoInfo(BaseModel):
    ready: bool
    path: str | None = None
    folder_path: str
    stream_url: str | None = None
    download_url: str | None = None
    width: int | None = None
    height: int | None = None
    duration_sec: float | None = None
    fps: float | None = None
    file_size_bytes: int | None = None
    export_preset: str
    output_thumbnail_url: str | None = None
    output_thumbnail_download_url: str | None = None
    output_thumbnail_path: str | None = None


class ProjectReportResponse(BaseModel):
    project: ProjectResponse
    steps: list[StepTimingItem]
    total_duration_ms: int
    ai_used: bool
    llm_model: str | None
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    output_video: OutputVideoInfo


class OpenFolderResponse(BaseModel):
    opened: bool
    folder_path: str
    platform: str


# ==============================================================================
# v2.0 Multi-Channel Automated Factory Schemas
# ==============================================================================

GatePolicy = Literal["full_auto", "review_after_story", "review_before_render", "review_before_publish"]
AssetRotationMode = Literal["fixed", "round_robin", "random"]
ChannelAssetType = Literal["bg_video", "bgm", "thumbnail_template", "sticker_image", "sticker_gif"]
EpisodeStatus = Literal["backlog", "queued", "running", "awaiting_approval", "completed", "failed", "cancelled"]
PipelineStage = Literal["intake", "story", "narrator", "render", "package", "done"]
ResourceType = Literal["llm", "tts", "ffmpeg", "io"]


class StoryProfile(BaseModel):
    genre_mode: str = "general"
    narrative_pov: Literal["third_person", "first_person"] = "third_person"
    tone: str = "warm_storytelling"
    target_words: int = Field(default=2500, ge=300, le=100000)
    prompt_template: str = ""
    intro_template: str = ""


class VoiceProfile(BaseModel):
    tts_engine: str = "vieneu"
    tts_voice: str = "Bình (nam miền Bắc)"
    tts_speed: float = Field(default=1.0, ge=0.5, le=2.0)
    tts_options: dict[str, Any] = Field(default_factory=dict)


class ChannelCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    story_profile: StoryProfile = Field(default_factory=StoryProfile)
    voice_profile: VoiceProfile = Field(default_factory=VoiceProfile)
    video_template: VideoTemplateConfig = Field(default_factory=VideoTemplateConfig)
    export_preset: Literal["keep_original", "youtube_16_9", "tiktok_9_16"] = "youtube_16_9"
    gate_policy: GatePolicy = "review_after_story"
    asset_rotation_mode: AssetRotationMode = "round_robin"
    schedule_cron: str = ""
    delivery_dir: str = ""
    max_retries: int = Field(default=2, ge=0, le=5)


class ChannelUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    status: Literal["active", "archived"] | None = None
    story_profile: StoryProfile | dict[str, Any] | None = None
    voice_profile: VoiceProfile | dict[str, Any] | None = None
    video_template: VideoTemplateConfig | dict[str, Any] | None = None
    export_preset: Literal["keep_original", "youtube_16_9", "tiktok_9_16"] | None = None
    gate_policy: GatePolicy | None = None
    asset_rotation_mode: AssetRotationMode | None = None
    schedule_cron: str | None = None
    delivery_dir: str | None = None
    max_retries: int | None = Field(default=None, ge=0, le=5)
    is_paused: bool | None = None


class ChannelAssetResponse(BaseModel):
    id: str
    channel_id: str
    asset_type: ChannelAssetType
    filename: str
    file_url: str
    metadata: dict[str, Any] = Field(default_factory=dict)
    use_count: int = 0
    created_at: str


class ChannelResponse(BaseModel):
    id: str
    name: str
    slug: str
    description: str = ""
    status: Literal["active", "archived"] = "active"
    story_profile: dict[str, Any] = Field(default_factory=dict)
    voice_profile: dict[str, Any] = Field(default_factory=dict)
    video_template: dict[str, Any] = Field(default_factory=dict)
    export_preset: str = "youtube_16_9"
    gate_policy: GatePolicy = "review_after_story"
    asset_rotation_mode: AssetRotationMode = "round_robin"
    schedule_cron: str = ""
    delivery_dir: str = ""
    max_retries: int = 2
    is_paused: bool = False
    asset_counts: dict[str, int] = Field(default_factory=dict)
    episode_counts: dict[str, int] = Field(default_factory=dict)
    created_at: str
    updated_at: str


class EpisodeCreate(BaseModel):
    channel_id: str
    title: str = Field(..., min_length=1, max_length=200)
    prompt_text: str = ""
    story_text: str = ""
    story_source: Literal["ai", "paste"] = "ai"
    target_words: int | None = Field(default=None, ge=300, le=100000)
    intro_text: str = ""
    priority: int = Field(default=0, ge=-100, le=100)
    auto_enqueue: bool = False


class EpisodeUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    channel_id: str | None = None
    priority: int | None = Field(default=None, ge=-100, le=100)
    story_source: Literal["ai", "paste"] | None = None
    prompt_text: str | None = None
    story_text: str | None = None
    target_words: int | None = Field(default=None, ge=300, le=100000)
    intro_text: str | None = None
    tts_engine: str | None = None
    tts_voice: str | None = None
    tts_speed: float | None = Field(default=None, ge=0.5, le=2.0)
    tts_options: dict[str, Any] | None = None
    export_preset: Literal["keep_original", "youtube_16_9", "tiktok_9_16"] | None = None
    video_template: VideoTemplateConfig | dict[str, Any] | None = None


class EpisodeStageRunResponse(BaseModel):
    id: int
    episode_id: str
    stage_name: str
    attempt: int
    status: str
    trace_id: str
    started_at: str
    ended_at: str | None = None
    duration_ms: int = 0
    metrics: dict[str, Any] = Field(default_factory=dict)
    error: dict[str, Any] | None = None


class EpisodeResponse(BaseModel):
    id: str
    channel_id: str
    channel_name: str = ""
    batch_id: str | None = None
    series_index: int | None = None
    title: str
    status: EpisodeStatus
    current_stage: PipelineStage
    approval_gate: str | None = None
    priority: int = 0
    story_source: str = "ai"
    prompt_text: str = ""
    story_text: str = ""
    word_count: int = 0
    target_words: int = 2500
    llm_model: str | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    tts_engine: str | None = None
    tts_voice: str | None = None
    tts_speed: float = 1.0
    tts_options: dict[str, Any] = Field(default_factory=dict)
    audio_path: str | None = None
    audio_url: str | None = None
    audio_duration_sec: float | None = None
    intro_text: str = ""
    intro_audio_path: str | None = None
    intro_audio_duration_sec: float | None = None
    bgm_audio_path: str | None = None
    thumbnail_path: str | None = None
    output_thumbnail_path: str | None = None
    thumbnail_url: str | None = None
    video_template: dict[str, Any] = Field(default_factory=dict)
    bg_video_path: str | None = None
    export_preset: str = "youtube_16_9"
    output_video_path: str | None = None
    output_video_url: str | None = None
    seo_metadata: dict[str, Any] = Field(default_factory=dict)
    delivery_path: str | None = None
    error_summary: str | None = None
    last_trace_id: str | None = None
    created_at: str
    updated_at: str


class BatchImportItem(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    prompt: str = ""
    story_text: str = ""
    story_source: Literal["ai", "paste"] | None = None
    target_words: int | None = Field(default=None, ge=300, le=100000)
    intro_text: str = ""
    priority: int = Field(default=0, ge=-100, le=100)


class BatchImportRequest(BaseModel):
    channel_id: str
    batch_name: str = Field(default="Batch Import", max_length=120)
    items: list[BatchImportItem] = Field(..., min_length=1, max_length=200)
    auto_enqueue: bool = False


class SeriesPlanRequest(BaseModel):
    channel_id: str
    premise: str = Field(..., min_length=5, max_length=4000)
    num_episodes: int = Field(default=5, ge=2, le=20)
    target_words: int | None = Field(default=None, ge=300, le=100000)
    auto_enqueue: bool = False


class SeriesPlanResponse(BaseModel):
    batch_id: str
    channel_id: str
    episodes: list[EpisodeResponse]
    used_llm: bool = False


class PipelineJobResponse(BaseModel):
    id: str
    episode_id: str
    episode_title: str = ""
    channel_id: str
    channel_name: str = ""
    stage_name: str
    resource_type: ResourceType
    priority: int
    status: str
    attempts: int
    max_attempts: int
    scheduled_for: str | None = None
    trace_id: str
    error: dict[str, Any] | None = None
    created_at: str
    updated_at: str


class QueueStateResponse(BaseModel):
    paused: bool
    active_resource: str | None = None
    active_job: PipelineJobResponse | None = None
    counts: dict[str, int] = Field(default_factory=dict)
    jobs: list[PipelineJobResponse] = Field(default_factory=list)


class GateDecisionRequest(BaseModel):
    note: str = ""


class RetryStageRequest(BaseModel):
    stage_name: Literal["story", "narrator", "render", "package"] | None = None


class FactoryAnalyticsResponse(BaseModel):
    totals_by_status: dict[str, int] = Field(default_factory=dict)
    total_episodes: int = 0
    total_channels: int = 0
    total_prompt_tokens: int = 0
    total_completion_tokens: int = 0
    avg_stage_duration_ms: dict[str, float] = Field(default_factory=dict)
    channel_breakdown: list[dict[str, Any]] = Field(default_factory=list)
    dlq_jobs: list[PipelineJobResponse] = Field(default_factory=list)
