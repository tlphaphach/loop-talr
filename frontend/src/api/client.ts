import type {
  BackgroundInfo,
  BgmInfo,
  ChannelPreset,
  ErrorPayload,
  ExportPreset,
  HealthStatus,
  JobEvent,
  JobResponse,
  NarratorSampleResponse,
  OpenFolderResponse,
  Project,
  ProjectReport,
  ProjectUpdatePayload,
  StickerUploadResponse,
  StoryLength,
  StoryMemoryResponse,
  StorySource,
  StoryStatus,
  StoryStreamEvent,
  StoryTranscribeResponse,
  TTSEnginesResponse,
  ThumbnailInfo,
  VideoTemplateConfig,
} from "../types";

export class ApiError extends Error {
  error_code: string;
  message_en: string;
  message_vi: string;
  suggestion_en: string;
  suggestion_vi: string;
  trace_id: string;
  status: number;

  constructor(payload: Partial<ErrorPayload>, status: number) {
    super(payload.message_en || "API Error");
    this.name = "ApiError";
    this.status = status;
    this.error_code = payload.error_code || `HTTP_${status}`;
    this.message_en = payload.message_en || "Request failed.";
    this.message_vi = payload.message_vi || "Yêu cầu thất bại.";
    this.suggestion_en = payload.suggestion_en || payload.suggestion || "Please try again.";
    this.suggestion_vi = payload.suggestion_vi || "Vui lòng thử lại.";
    this.trace_id = payload.trace_id || "-";
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers || {}),
    },
    ...init,
  });

  if (!res.ok) {
    let payload: Partial<ErrorPayload> = {};
    try {
      payload = (await res.json()) as Partial<ErrorPayload>;
    } catch {
      payload = {
        error_code: `HTTP_${res.status}`,
        message_en: res.statusText || "Request failed",
        message_vi: res.statusText || "Yêu cầu thất bại",
        trace_id: res.headers.get("X-Trace-Id") || "-",
      };
    }
    throw new ApiError(payload, res.status);
  }

  if (res.status === 204) {
    return undefined as T;
  }
  return (await res.json()) as T;
}

export async function getHealth(): Promise<HealthStatus> {
  return request<HealthStatus>("/api/health");
}

export async function listProjects(): Promise<Project[]> {
  const data = await request<{ projects: Project[] }>("/api/projects");
  return data.projects;
}

export async function createProject(title?: string, story_source: StorySource = "ai"): Promise<Project> {
  return request<Project>("/api/projects", {
    method: "POST",
    body: JSON.stringify({ title: title || null, story_source }),
  });
}

export async function getProject(projectId: string): Promise<Project> {
  return request<Project>(`/api/projects/${encodeURIComponent(projectId)}`);
}

export async function updateProject(projectId: string, payload: ProjectUpdatePayload): Promise<Project> {
  return request<Project>(`/api/projects/${encodeURIComponent(projectId)}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export async function deleteProject(projectId: string): Promise<void> {
  return request<void>(`/api/projects/${encodeURIComponent(projectId)}`, {
    method: "DELETE",
  });
}

export async function getPreferences(): Promise<Record<string, unknown>> {
  const data = await request<{ preferences: Record<string, unknown> }>("/api/preferences");
  return data.preferences;
}

export async function setPreference(key: string, value: unknown): Promise<void> {
  await request(`/api/preferences/${encodeURIComponent(key)}`, {
    method: "PUT",
    body: JSON.stringify({ value }),
  });
}

export async function getStoryStatus(): Promise<StoryStatus> {
  return request<StoryStatus>("/api/story/status");
}

export async function transcribeStoryAudio(
  projectId: string,
  audioBlob: Blob,
  filename = "recording.webm",
  language = "vi",
): Promise<StoryTranscribeResponse> {
  const form = new FormData();
  form.append("audio", audioBlob, filename);
  form.append("language", language);

  const res = await fetch(`/api/projects/${encodeURIComponent(projectId)}/story/transcribe`, {
    method: "POST",
    body: form,
  });

  if (!res.ok) {
    let payload: Partial<ErrorPayload> = {};
    try {
      payload = (await res.json()) as Partial<ErrorPayload>;
    } catch {
      payload = {
        error_code: `HTTP_${res.status}`,
        message_en: res.statusText || "Transcription failed",
        message_vi: res.statusText || "Nhận diện giọng nói thất bại",
        trace_id: res.headers.get("X-Trace-Id") || "-",
      };
    }
    throw new ApiError(payload, res.status);
  }

  return (await res.json()) as StoryTranscribeResponse;
}

export async function getStoryMemory(projectId: string): Promise<StoryMemoryResponse> {
  return request<StoryMemoryResponse>(`/api/projects/${encodeURIComponent(projectId)}/story/memory`);
}

export interface StoryStreamCallbacks {
  onStatus?: (ev: Extract<StoryStreamEvent, { type: "status" }>) => void;
  onOutline?: (ev: Extract<StoryStreamEvent, { type: "outline" }>) => void;
  onSceneReplace?: (ev: Extract<StoryStreamEvent, { type: "scene_replace" }>) => void;
  onChunk?: (ev: Extract<StoryStreamEvent, { type: "chunk" }>) => void;
  onDone?: (ev: Extract<StoryStreamEvent, { type: "done" }>) => void;
  onError?: (err: ApiError) => void;
}

export async function generateStoryStream(
  projectId: string,
  payload: { prompt: string; length: StoryLength; target_words?: number; resume_from_scene?: number },
  callbacks: StoryStreamCallbacks,
  signal?: AbortSignal,
): Promise<void> {
  const res = await fetch(`/api/projects/${encodeURIComponent(projectId)}/story/generate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    signal,
  });

  if (!res.ok) {
    let errPayload: Partial<ErrorPayload> = {};
    try {
      errPayload = (await res.json()) as Partial<ErrorPayload>;
    } catch {
      errPayload = {
        error_code: `HTTP_${res.status}`,
        message_en: res.statusText || "Story generation failed",
        message_vi: res.statusText || "Tạo truyện thất bại",
        trace_id: res.headers.get("X-Trace-Id") || "-",
      };
    }
    throw new ApiError(errPayload, res.status);
  }

  if (!res.body) {
    throw new ApiError({ error_code: "EMPTY_STREAM", message_en: "Empty response stream", message_vi: "Luồng phản hồi rỗng" }, 500);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    let sepIndex: number;
    while ((sepIndex = buffer.indexOf("\n\n")) !== -1) {
      const rawEvent = buffer.slice(0, sepIndex);
      buffer = buffer.slice(sepIndex + 2);
      for (const line of rawEvent.split("\n")) {
        if (!line.startsWith("data: ")) continue;
        const jsonStr = line.slice(6).trim();
        if (!jsonStr) continue;
        const parsed = JSON.parse(jsonStr) as StoryStreamEvent;
        if (parsed.type === "status") {
          callbacks.onStatus?.(parsed);
        } else if (parsed.type === "outline") {
          callbacks.onOutline?.(parsed);
        } else if (parsed.type === "scene_replace") {
          callbacks.onSceneReplace?.(parsed);
        } else if (parsed.type === "chunk") {
          callbacks.onChunk?.(parsed);
        } else if (parsed.type === "done") {
          callbacks.onDone?.(parsed);
        } else if (parsed.type === "error") {
          const apiErr = new ApiError(parsed.error, 500);
          callbacks.onError?.(apiErr);
        }
      }
    }
  }
}

export async function getTTSEngines(): Promise<TTSEnginesResponse> {
  return request<TTSEnginesResponse>("/api/tts/engines");
}

export async function startTTSModelDownload(
  engineId: string,
  payload: {
    voice?: string;
    force_replace?: boolean;
  },
): Promise<JobResponse> {
  return request<JobResponse>(
    `/api/tts/engines/${encodeURIComponent(engineId)}/download`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
}

export async function synthesizeNarratorSample(
  projectId: string,
  payload: {
    engine: string;
    voice: string;
    speed: number;
    options: Record<string, unknown>;
    sample_text?: string;
  },
): Promise<NarratorSampleResponse> {
  return request<NarratorSampleResponse>(
    `/api/projects/${encodeURIComponent(projectId)}/narrator/sample`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
}

export async function startNarratorSynthesis(
  projectId: string,
  payload: {
    engine: string;
    voice: string;
    speed: number;
    options: Record<string, unknown>;
    intro_text?: string;
  },
): Promise<JobResponse> {
  return request<JobResponse>(
    `/api/projects/${encodeURIComponent(projectId)}/narrator/generate`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
}

export function getNarratorAudioUrl(
  projectId: string,
  kind: "narration" | "sample" | "intro" = "narration",
  file?: string,
): string {
  const params = new URLSearchParams({ kind });
  if (file) params.set("file", file);
  return `/api/projects/${encodeURIComponent(projectId)}/narrator/audio?${params.toString()}`;
}

export function getIntroAudioUrl(projectId: string): string {
  return `/api/projects/${encodeURIComponent(projectId)}/narrator/intro-audio`;
}

export function subscribeJobEvents(
  jobId: string,
  callbacks: {
    onEvent: (event: JobEvent) => void;
    onError?: () => void;
  },
): () => void {
  const es = new EventSource(`/api/jobs/${encodeURIComponent(jobId)}/events`);
  es.onmessage = (msg) => {
    try {
      const parsed = JSON.parse(msg.data) as JobEvent;
      callbacks.onEvent(parsed);
      if (parsed.status === "completed" || parsed.status === "failed" || parsed.status === "cancelled") {
        es.close();
      }
    } catch {
      // ignore malformed keepalive
    }
  };
  es.onerror = () => {
    es.close();
    callbacks.onError?.();
  };
  return () => es.close();
}

export async function cancelJob(jobId: string): Promise<JobResponse> {
  return request<JobResponse>(`/api/jobs/${encodeURIComponent(jobId)}/cancel`, {
    method: "POST",
  });
}

export async function getBackgroundInfo(projectId: string): Promise<BackgroundInfo> {
  return request<BackgroundInfo>(`/api/projects/${encodeURIComponent(projectId)}/video/background`);
}

export async function uploadCustomBackground(projectId: string, file: File): Promise<BackgroundInfo> {
  const form = new FormData();
  form.append("file", file, file.name);

  const res = await fetch(`/api/projects/${encodeURIComponent(projectId)}/video/background`, {
    method: "POST",
    body: form,
  });

  if (!res.ok) {
    let payload: Partial<ErrorPayload> = {};
    try {
      payload = (await res.json()) as Partial<ErrorPayload>;
    } catch {
      payload = {
        error_code: `HTTP_${res.status}`,
        message_en: res.statusText || "Video upload failed",
        message_vi: res.statusText || "Tải lên video nền thất bại",
        trace_id: res.headers.get("X-Trace-Id") || "-",
      };
    }
    throw new ApiError(payload, res.status);
  }

  return (await res.json()) as BackgroundInfo;
}

export async function resetDefaultBackground(projectId: string): Promise<BackgroundInfo> {
  return request<BackgroundInfo>(`/api/projects/${encodeURIComponent(projectId)}/video/background/reset`, {
    method: "POST",
  });
}

export async function uploadThumbnail(projectId: string, file: File): Promise<ThumbnailInfo> {
  const form = new FormData();
  form.append("file", file, file.name);
  const res = await fetch(`/api/projects/${encodeURIComponent(projectId)}/video/thumbnail`, {
    method: "POST",
    body: form,
  });
  if (!res.ok) {
    let payload: Partial<ErrorPayload> = {};
    try {
      payload = (await res.json()) as Partial<ErrorPayload>;
    } catch {
      payload = {
        error_code: `HTTP_${res.status}`,
        message_en: res.statusText || "Thumbnail upload failed",
        message_vi: res.statusText || "Tải lên ảnh thumbnail thất bại",
        trace_id: res.headers.get("X-Trace-Id") || "-",
      };
    }
    throw new ApiError(payload, res.status);
  }
  return (await res.json()) as ThumbnailInfo;
}

export async function deleteThumbnail(projectId: string): Promise<ThumbnailInfo> {
  return request<ThumbnailInfo>(`/api/projects/${encodeURIComponent(projectId)}/video/thumbnail`, {
    method: "DELETE",
  });
}

export function getThumbnailExportUrl(projectId: string, download = false): string {
  const base = `/api/projects/${encodeURIComponent(projectId)}/video/thumbnail/export`;
  return download ? `${base}?download=true` : base;
}

export async function uploadBgm(projectId: string, file: File): Promise<BgmInfo> {
  const form = new FormData();
  form.append("file", file, file.name);
  const res = await fetch(`/api/projects/${encodeURIComponent(projectId)}/video/bgm`, {
    method: "POST",
    body: form,
  });
  if (!res.ok) {
    let payload: Partial<ErrorPayload> = {};
    try {
      payload = (await res.json()) as Partial<ErrorPayload>;
    } catch {
      payload = {
        error_code: `HTTP_${res.status}`,
        message_en: res.statusText || "BGM upload failed",
        message_vi: res.statusText || "Tải lên nhạc nền thất bại",
        trace_id: res.headers.get("X-Trace-Id") || "-",
      };
    }
    throw new ApiError(payload, res.status);
  }
  return (await res.json()) as BgmInfo;
}

export async function deleteBgm(projectId: string): Promise<BgmInfo> {
  return request<BgmInfo>(`/api/projects/${encodeURIComponent(projectId)}/video/bgm`, {
    method: "DELETE",
  });
}

export async function uploadStickerAsset(projectId: string, file: File): Promise<StickerUploadResponse> {
  const form = new FormData();
  form.append("file", file, file.name);
  const res = await fetch(`/api/projects/${encodeURIComponent(projectId)}/video/stickers/upload`, {
    method: "POST",
    body: form,
  });
  if (!res.ok) {
    let payload: Partial<ErrorPayload> = {};
    try {
      payload = (await res.json()) as Partial<ErrorPayload>;
    } catch {
      payload = {
        error_code: `HTTP_${res.status}`,
        message_en: res.statusText || "Sticker upload failed",
        message_vi: res.statusText || "Tải lên sticker thất bại",
        trace_id: res.headers.get("X-Trace-Id") || "-",
      };
    }
    throw new ApiError(payload, res.status);
  }
  return (await res.json()) as StickerUploadResponse;
}

export function getStickerAssetUrl(projectId: string, filename: string): string {
  return `/api/projects/${encodeURIComponent(projectId)}/video/stickers/${encodeURIComponent(filename)}`;
}

export async function deleteStickerAsset(projectId: string, filename: string): Promise<void> {
  await request(`/api/projects/${encodeURIComponent(projectId)}/video/stickers/${encodeURIComponent(filename)}`, {
    method: "DELETE",
  });
}

export async function saveBrandPreset(
  projectId: string,
  name: string,
  template: VideoTemplateConfig,
): Promise<{ preset: ChannelPreset; presets: ChannelPreset[] }> {
  return request<{ preset: ChannelPreset; presets: ChannelPreset[] }>("/api/channel-presets", {
    method: "POST",
    body: JSON.stringify({ project_id: projectId, name, template }),
  });
}

export async function applyBrandPreset(projectId: string, presetId: string): Promise<VideoTemplateConfig> {
  return request<VideoTemplateConfig>(
    `/api/projects/${encodeURIComponent(projectId)}/channel-presets/${encodeURIComponent(presetId)}/apply`,
    { method: "POST" },
  );
}

export async function deleteBrandPreset(presetId: string): Promise<{ presets: ChannelPreset[] }> {
  return request<{ presets: ChannelPreset[] }>(`/api/channel-presets/${encodeURIComponent(presetId)}`, {
    method: "DELETE",
  });
}

export async function startVideoRender(
  projectId: string,
  exportPreset: ExportPreset,
  videoTemplate?: Partial<VideoTemplateConfig>,
): Promise<JobResponse> {
  return request<JobResponse>(`/api/projects/${encodeURIComponent(projectId)}/video/render`, {
    method: "POST",
    body: JSON.stringify({
      export_preset: exportPreset,
      ...(videoTemplate ? { video_template: videoTemplate } : {}),
    }),
  });
}

export function getOutputVideoUrl(projectId: string, download = false): string {
  const base = `/api/projects/${encodeURIComponent(projectId)}/video/output`;
  return download ? `${base}?download=true` : base;
}

export async function getProjectReport(projectId: string): Promise<ProjectReport> {
  return request<ProjectReport>(`/api/projects/${encodeURIComponent(projectId)}/report`);
}

export async function openProjectFolder(projectId: string): Promise<OpenFolderResponse> {
  return request<OpenFolderResponse>(
    `/api/projects/${encodeURIComponent(projectId)}/open-folder`,
    { method: "POST" },
  );
}
