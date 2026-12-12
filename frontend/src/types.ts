export type Language = "vi" | "en";

export type ProjectStatus = "draft" | "in_progress" | "completed";
export type StorySource = "ai" | "paste";
export type StoryLength = "short" | "medium" | "long";
export type ExportPreset = "keep_original" | "youtube_16_9" | "tiktok_9_16";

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
  loop_count: number;
  export_preset: ExportPreset;
  output_ready: boolean;
  output_url: string | null;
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
