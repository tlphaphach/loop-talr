export type Language = "vi" | "en";

export type ProjectStatus = "draft" | "in_progress" | "completed";
export type StorySource = "ai" | "paste";
export type StoryLength = "short" | "medium" | "long";
export type ExportPreset = "keep_original" | "youtube_16_9" | "tiktok_9_16";

export type BgFillMode = "black" | "blur" | "solid";
export type ChannelPosition = "top_left" | "top_right" | "bottom_left";
export type SubscribeStyle = "state_toggle" | "bounce" | "pulse" | "none";
export type ThumbnailFitMode = "cover" | "contain_blur" | "contain_black";
export type BgmStartMode = "from_start" | "after_intro";
export type StickerKind = "text" | "image" | "gif";
export type StickerShape = "none" | "pill" | "rounded_rect" | "circle";
export type FontFamily = "baloo2" | "be_vietnam_pro" | "nunito" | "patrick_hand" | "playfair";

export interface StickerItem {
  id: string;
  kind: StickerKind;
  x_pct: number;
  y_pct: number;
  width_pct: number;
  opacity: number;
  rotation: number;
  mirror: boolean;
  asset_filename?: string | null;
  text: string;
  font_size: number;
  font_family: FontFamily;
  text_color: string;
  shape: StickerShape;
  sticker_color: string;
}

export interface StickerUploadResponse {
  asset_filename: string;
  kind: "image" | "gif";
  preview_url: string;
  width: number;
  height: number;
}

export interface VideoTemplateConfig {
  enabled: boolean;
  channel_name: string;
  bg_fill_mode: BgFillMode;
  bg_solid_color: string;
  blur_strength: number;
  stickers: StickerItem[];
  channel_position: ChannelPosition;
  channel_font_size: number;
  channel_text_color: string;
  channel_stroke_color: string;
  channel_stroke_width: number;
  channel_shadow: boolean;
  channel_margin_x: number;
  channel_margin_y: number;
  subscribe_style: SubscribeStyle;
  subscribe_scale: number;
  subscribe_margin_x: number;
  subscribe_margin_y: number;
  thumbnail_intro_enabled: boolean;
  thumbnail_intro_sec: number;
  thumbnail_fit_mode: ThumbnailFitMode;
  bgm_volume: number;
  bgm_start_mode: BgmStartMode;
}

export interface ChannelPreset {
  id: string;
  name?: string;
  channel_name?: string;
  template?: VideoTemplateConfig;
  bg_fill_mode?: BgFillMode;
  channel_position?: ChannelPosition;
  channel_font_size?: number;
  channel_text_color?: string;
  channel_stroke_color?: string;
  subscribe_style?: SubscribeStyle;
}

export interface ThumbnailInfo {
  present: boolean;
  filename: string | null;
  preview_url: string | null;
  export_url: string | null;
  download_url: string | null;
  width: number | null;
  height: number | null;
}

export interface BgmInfo {
  present: boolean;
  filename: string | null;
  audio_url: string | null;
  duration_sec: number | null;
}

export interface Project {
  id: string;
  title: string;
  status: ProjectStatus;
  current_step: number;
  story_source: StorySource;
  prompt_text: string;
  story_text: string;
  word_count: number;
  target_words: number;
  llm_model: string | null;
  prompt_tokens: number;
  completion_tokens: number;
  tts_engine: string | null;
  tts_voice: string | null;
  tts_speed: number;
  tts_options: Record<string, unknown>;
  audio_path: string | null;
  audio_duration_sec: number | null;
  intro_text: string;
  intro_audio_path: string | null;
  intro_audio_duration_sec: number | null;
  bgm_audio_path: string | null;
  bgm_audio_duration_sec: number | null;
  thumbnail_path: string | null;
  output_thumbnail_path: string | null;
  video_template: Partial<VideoTemplateConfig>;
  bg_video_path: string | null;
  export_preset: ExportPreset;
  output_video_path: string | null;
  created_at: string;
  updated_at: string;
}

export interface ProjectUpdatePayload {
  title?: string;
  status?: ProjectStatus;
  current_step?: number;
  story_source?: StorySource;
  prompt_text?: string;
  story_text?: string;
  target_words?: number;
  tts_engine?: string | null;
  tts_voice?: string | null;
  tts_speed?: number;
  tts_options?: Record<string, unknown>;
  intro_text?: string;
  video_template?: Partial<VideoTemplateConfig>;
  export_preset?: ExportPreset;
}

export interface HealthStatus {
  status: "ok" | "warning" | "error";
  ram_available_mb: number;
  ram_total_mb: number;
  disk_free_mb: number;
  disk_total_mb: number;
  ffmpeg_ready: boolean;
  ffmpeg_path: string | null;
  ollama_running: boolean;
  ollama_model_ready: boolean;
  ollama_model: string;
  llm_backend?: "ollama" | "managed";
  llm_runtime_ready?: boolean;
  llm_model_ready?: boolean;
  llm_on_demand_supported?: boolean;
  warnings: string[];
}

export interface ErrorPayload {
  error_code: string;
  message_en: string;
  message_vi: string;
  suggestion?: string;
  suggestion_en?: string;
  suggestion_vi?: string;
  trace_id: string;
  details?: unknown;
}

export interface StoryStatus {
  ollama_running: boolean;
  ollama_model_ready: boolean;
  ollama_model: string;
  llm_backend?: "ollama" | "managed";
  llm_runtime_ready?: boolean;
  llm_model_ready?: boolean;
  llm_on_demand_supported?: boolean;
  stt_available: boolean;
  whisper_model: string;
}

export interface StoryTranscribeResponse {
  text: string;
  language: string;
  duration_sec: number;
  model: string;
}

export interface StoryOutlineBeat {
  index: number;
  summary: string;
}

export interface StoryMemoryCheckpoint {
  scene_index: number;
  beat_summary: string;
  scene_summary: string;
  word_count: number;
}

export interface StoryMemoryResponse {
  project_id: string;
  genre_mode: string;
  narrative_bridge: string;
  outline: StoryOutlineBeat[];
  checkpoints: StoryMemoryCheckpoint[];
}

export type StoryStreamEvent =
  | {
      type: "status";
      stage: string;
      progress: number;
      message_en: string;
      message_vi: string;
      trace_id?: string;
      active_beat?: number;
    }
  | {
      type: "outline";
      beats: StoryOutlineBeat[];
      narrative_bridge?: string;
    }
  | {
      type: "scene_replace";
      scene_index: number;
      text: string;
      full_text: string;
      word_count: number;
    }
  | {
      type: "chunk";
      text: string;
      word_count: number;
    }
  | {
      type: "done";
      project: Project;
      prompt_tokens: number;
      completion_tokens: number;
      duration_ms: number;
      trace_id?: string;
    }
  | {
      type: "error";
      error: ErrorPayload;
    };

export interface TTSVoiceInfo {
  id: string;
  label: string;
  language: string;
  gender: string;
  region: string;
}

export interface TTSOptionSpec {
  key: string;
  label_en: string;
  label_vi: string;
  type: "boolean" | "number";
  default: boolean | number;
  min_value?: number | null;
  max_value?: number | null;
  step?: number | null;
}

export interface TTSEngineInfo {
  id: string;
  name: string;
  tagline_en: string;
  tagline_vi: string;
  status: "ready" | "coming_soon";
  installed: boolean;
  model_cached?: boolean;
  model_size_mb?: number;
  supports_on_demand_download?: boolean;
  voices: TTSVoiceInfo[];
  options: TTSOptionSpec[];
  install_hint_en?: string | null;
  install_hint_vi?: string | null;
  install_command?: string | null;
}

export interface TTSDefaultConfig {
  engine: string;
  voice: string;
  speed: number;
  options: Record<string, unknown>;
}

export interface TTSEnginesResponse {
  engines: TTSEngineInfo[];
  default_tts_config: TTSDefaultConfig | null;
}

export interface NarratorSampleResponse {
  audio_url: string;
  duration_sec: number;
  engine: string;
  voice: string;
  sample_text: string;
}

export interface JobResponse {
  job_id: string;
  project_id: string;
  job_type: string;
  trace_id: string;
  status: string;
  stage: string;
  progress: number;
  message_en: string;
  message_vi: string;
  result?: Record<string, unknown> | null;
  error?: ErrorPayload | null;
}

export interface JobEvent {
  job_id: string;
  project_id: string;
  job_type: string;
  trace_id: string;
  status: "queued" | "running" | "completed" | "failed" | "cancelled";
  stage: string;
  progress: number;
  message_en: string;
  message_vi: string;
  technical?: Record<string, unknown>;
  result?: Record<string, unknown> | null;
  error?: ErrorPayload | null;
  timestamp: number;
}

export interface BackgroundInfo {
  source: "default" | "custom";
  filename: string;
  preview_url: string;
  width: number;
  height: number;
  duration_sec: number;
  fps: number;
  codec: string;
  file_size_bytes: number;
  audio_duration_sec: number | null;
  intro_audio_duration_sec?: number | null;
  loop_count: number;
  export_preset: ExportPreset;
  output_ready: boolean;
  output_url: string | null;
  thumbnail?: ThumbnailInfo;
  bgm?: BgmInfo;
  video_template?: VideoTemplateConfig;
}

export interface StepTimingItem {
  step_name: "story" | "narrator" | "background" | "render";
  duration_ms: number;
  runs: number;
  last_ended_at: string | null;
  metadata: Record<string, unknown>;
}

export interface OutputVideoInfo {
  ready: boolean;
  path: string | null;
  folder_path: string;
  stream_url: string | null;
  download_url: string | null;
  width: number | null;
  height: number | null;
  duration_sec: number | null;
  fps: number | null;
  file_size_bytes: number | null;
  export_preset: ExportPreset;
  output_thumbnail_url?: string | null;
  output_thumbnail_download_url?: string | null;
  output_thumbnail_path?: string | null;
}

export interface ProjectReport {
  project: Project;
  steps: StepTimingItem[];
  total_duration_ms: number;
  ai_used: boolean;
  llm_model: string | null;
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  output_video: OutputVideoInfo;
}

export interface OpenFolderResponse {
  opened: boolean;
  folder_path: string;
  platform: string;
}

// ============================================================================
// v2.0 Multi-Channel Automated Factory Types
// ============================================================================

export type GatePolicy = "full_auto" | "review_after_story" | "review_before_render" | "review_before_publish";
export type AssetRotationMode = "fixed" | "round_robin" | "random";
export type ChannelAssetType = "bg_video" | "bgm" | "thumbnail_template" | "sticker_image" | "sticker_gif";
export type EpisodeStatus = "backlog" | "queued" | "running" | "awaiting_approval" | "completed" | "failed" | "cancelled";
export type PipelineStage = "intake" | "story" | "narrator" | "render" | "package" | "done";
export type ResourceType = "llm" | "tts" | "ffmpeg" | "io";

export interface StoryProfile {
  genre_mode: string;
  narrative_pov: "third_person" | "first_person";
  tone: string;
  target_words: number;
  prompt_template: string;
  intro_template: string;
}

export interface VoiceProfile {
  tts_engine: string;
  tts_voice: string;
  tts_speed: number;
  tts_options: Record<string, unknown>;
}

export interface ChannelAsset {
  id: string;
  channel_id: string;
  asset_type: ChannelAssetType;
  filename: string;
  file_url: string;
  metadata: Record<string, unknown>;
  use_count: number;
  created_at: string;
}

export interface Channel {
  id: string;
  name: string;
  slug: string;
  description: string;
  status: "active" | "archived";
  story_profile: Partial<StoryProfile>;
  voice_profile: Partial<VoiceProfile>;
  video_template: Partial<VideoTemplateConfig>;
  export_preset: ExportPreset;
  gate_policy: GatePolicy;
  asset_rotation_mode: AssetRotationMode;
  schedule_cron: string;
  delivery_dir: string;
  max_retries: number;
  is_paused: boolean;
  asset_counts: Record<string, number>;
  episode_counts: Record<string, number>;
  created_at: string;
  updated_at: string;
}

export interface EpisodeStageRun {
  id: number;
  episode_id: string;
  stage_name: string;
  attempt: number;
  status: string;
  trace_id: string;
  started_at: string;
  ended_at: string | null;
  duration_ms: number;
  metrics: Record<string, unknown>;
  error: Record<string, unknown> | null;
}

export interface Episode {
  id: string;
  channel_id: string;
  channel_name: string;
  batch_id: string | null;
  series_index: number | null;
  title: string;
  status: EpisodeStatus;
  current_stage: PipelineStage;
  approval_gate: string | null;
  priority: number;
  story_source: StorySource;
  prompt_text: string;
  story_text: string;
  word_count: number;
  target_words: number;
  llm_model: string | null;
  prompt_tokens: number;
  completion_tokens: number;
  tts_engine: string | null;
  tts_voice: string | null;
  tts_speed: number;
  tts_options: Record<string, unknown>;
  audio_path: string | null;
  audio_url: string | null;
  audio_duration_sec: number | null;
  intro_text: string;
  intro_audio_path: string | null;
  intro_audio_duration_sec: number | null;
  bgm_audio_path: string | null;
  thumbnail_path: string | null;
  output_thumbnail_path: string | null;
  thumbnail_url: string | null;
  video_template: Partial<VideoTemplateConfig>;
  bg_video_path: string | null;
  export_preset: ExportPreset;
  output_video_path: string | null;
  output_video_url: string | null;
  seo_metadata: Record<string, unknown>;
  delivery_path: string | null;
  error_summary: string | null;
  last_trace_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface PipelineJob {
  id: string;
  episode_id: string;
  episode_title: string;
  channel_id: string;
  channel_name: string;
  stage_name: string;
  resource_type: ResourceType;
  priority: number;
  status: string;
  attempts: number;
  max_attempts: number;
  scheduled_for: string | null;
  trace_id: string;
  error: Record<string, unknown> | null;
  created_at: string;
  updated_at: string;
}

export interface QueueState {
  paused: boolean;
  active_resource: string | null;
  active_job: PipelineJob | null;
  counts: Record<string, number>;
  jobs: PipelineJob[];
}

export interface FactoryAnalytics {
  totals_by_status: Record<string, number>;
  total_episodes: number;
  total_channels: number;
  total_prompt_tokens: number;
  total_completion_tokens: number;
  avg_stage_duration_ms: Record<string, number>;
  channel_breakdown: Array<{
    channel_id: string;
    channel_name: string;
    gate_policy: GatePolicy;
    total_episodes: number;
    completed_episodes: number;
    awaiting_approval: number;
    failed_episodes: number;
  }>;
  dlq_jobs: PipelineJob[];
}
