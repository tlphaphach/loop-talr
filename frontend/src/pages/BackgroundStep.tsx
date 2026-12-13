import { useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  Film,
  Image as ImageIcon,
  Loader2,
  Monitor,
  Music,
  RefreshCw,
  Repeat,
  Smartphone,
  Trash2,
  UploadCloud,
  Zap,
} from "lucide-react";
import {
  ApiError,
  deleteBgm,
  deleteStickerAsset,
  deleteThumbnail,
  getBackgroundInfo,
  resetDefaultBackground,
  startVideoRender,
  uploadBgm,
  uploadCustomBackground,
  uploadThumbnail,
} from "../api/client";
import { DEFAULT_VIDEO_TEMPLATE, TemplateControlsPanel } from "../components/TemplateControlsPanel";
import { TemplatePreviewCanvas } from "../components/TemplatePreviewCanvas";
import { VideoFrame } from "../components/VideoFrame";
import { useI18n } from "../i18n/I18nContext";
import type {
  BackgroundInfo,
  BgmInfo,
  ExportPreset,
  Project,
  ProjectUpdatePayload,
  StickerItem,
  ThumbnailInfo,
  VideoTemplateConfig,
} from "../types";

interface Props {
  project: Project;
  onUpdateProject: (payload: ProjectUpdatePayload) => Promise<void>;
  onProjectSynced: (project: Project) => void;
  onError: (err: ApiError | string | null) => void;
  onPrevStep: () => void;
  onRenderStarted: (jobId: string) => void;
}

function formatDuration(sec: number | null | undefined): string {
  if (!sec || sec <= 0) return "0:00";
  const whole = Math.round(sec);
  const mins = Math.floor(whole / 60);
  const rem = whole % 60;
  return `${mins}m ${String(rem).padStart(2, "0")}s`;
}

export function BackgroundStep({
  project,
  onUpdateProject,
  onError,
  onPrevStep,
  onRenderStarted,
}: Props) {
  const { t } = useI18n();
  const [bgInfo, setBgInfo] = useState<BackgroundInfo | null>(null);
  const [loading, setLoading] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [uploadingThumb, setUploadingThumb] = useState(false);
  const [uploadingBgm, setUploadingBgm] = useState(false);
  const [starting, setStarting] = useState(false);
  const [dragActive, setDragActive] = useState(false);
  const [previewNonce, setPreviewNonce] = useState(0);
  const [thumbNonce, setThumbNonce] = useState(0);
  const [bgmNonce, setBgmNonce] = useState(0);
  const [templateConfig, setTemplateConfig] = useState<VideoTemplateConfig>({
    ...DEFAULT_VIDEO_TEMPLATE,
    ...(project.video_template || {}),
  });
  const [selectedStickerId, setSelectedStickerId] = useState<string | null>(
    () => project.video_template?.stickers?.[0]?.id ?? null,
  );
  const [thumbInfo, setThumbInfo] = useState<ThumbnailInfo | null>(null);
  const [bgmInfo, setBgmInfo] = useState<BgmInfo | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const thumbInputRef = useRef<HTMLInputElement | null>(null);
  const bgmInputRef = useRef<HTMLInputElement | null>(null);
  const saveTimerRef = useRef<number | null>(null);

  const selectedPreset: ExportPreset = templateConfig.enabled
    ? "youtube_16_9"
    : project.export_preset || "keep_original";
  const hasNarration = Boolean(project.audio_path && (project.audio_duration_sec || 0) > 0);

  useEffect(() => {
    let cancelled = false;
    async function load() {
      setLoading(true);
      try {
        const info = await getBackgroundInfo(project.id);
        if (!cancelled) {
          setBgInfo(info);
          setThumbInfo(info.thumbnail ?? null);
          setBgmInfo(info.bgm ?? null);
          if (info.video_template) {
            const merged: VideoTemplateConfig = { ...DEFAULT_VIDEO_TEMPLATE, ...info.video_template };
            if ((!merged.stickers || merged.stickers.length === 0) && merged.channel_name?.trim()) {
              merged.stickers = [
                {
                  id: `stk_migrated_${Date.now()}`,
                  kind: "text",
                  x_pct: 17,
                  y_pct: 12,
                  width_pct: 20,
                  opacity: 1,
                  rotation: 0,
                  mirror: false,
                  text: merged.channel_name.trim(),
                  font_size: merged.channel_font_size || 38,
                  font_family: "baloo2",
                  text_color: merged.channel_text_color || "#5C1624",
                  shape: "pill",
                  sticker_color: "#C9A6AC",
                },
              ];
            }
            setTemplateConfig(merged);
            setSelectedStickerId((prev) => prev ?? merged.stickers?.[0]?.id ?? null);
          }
        }
      } catch (err) {
        if (!cancelled) {
          onError(err instanceof ApiError ? err : String(err));
        }
      } finally {
        if (!cancelled) {
          setLoading(false);
        }
      }
    }
    load();
    return () => {
      cancelled = true;
    };
  }, [project.id, project.bg_video_path]);

  const handleFileUpload = async (file: File | undefined) => {
    if (!file) return;
    setUploading(true);
    onError(null);
    try {
      const info = await uploadCustomBackground(project.id, file);
      setBgInfo(info);
      setPreviewNonce((n) => n + 1);
    } catch (err) {
      onError(err instanceof ApiError ? err : String(err));
    } finally {
      setUploading(false);
      if (fileInputRef.current) {
        fileInputRef.current.value = "";
      }
    }
  };

  const handleResetDefault = async () => {
    setUploading(true);
    onError(null);
    try {
      const info = await resetDefaultBackground(project.id);
      setBgInfo(info);
      setPreviewNonce((n) => n + 1);
    } catch (err) {
      onError(err instanceof ApiError ? err : String(err));
    } finally {
      setUploading(false);
    }
  };

  const handleSelectPreset = async (preset: ExportPreset) => {
    if (preset === selectedPreset) return;
    try {
      await onUpdateProject({ export_preset: preset });
    } catch (err) {
      onError(err instanceof ApiError ? err : String(err));
    }
  };

  const handleTemplateChange = (next: VideoTemplateConfig) => {
    setTemplateConfig(next);
    if (saveTimerRef.current) {
      window.clearTimeout(saveTimerRef.current);
    }
    saveTimerRef.current = window.setTimeout(() => {
      void onUpdateProject({
        video_template: next,
        ...(next.enabled && project.export_preset !== "youtube_16_9"
          ? { export_preset: "youtube_16_9" }
          : {}),
      });
    }, 350);
  };

  const handleUpdateStickerFromCanvas = (id: string, patch: Partial<StickerItem>) => {
    setTemplateConfig((prev) => {
      const next: VideoTemplateConfig = {
        ...prev,
        stickers: (prev.stickers || []).map((s) => (s.id === id ? { ...s, ...patch } : s)),
      };
      if (saveTimerRef.current) {
        window.clearTimeout(saveTimerRef.current);
      }
      saveTimerRef.current = window.setTimeout(() => {
        void onUpdateProject({ video_template: next });
      }, 350);
      return next;
    });
  };

  const handleDeleteSticker = (st: StickerItem) => {
    const remaining = (templateConfig.stickers || []).filter((s) => s.id !== st.id);
    const next: VideoTemplateConfig = { ...templateConfig, stickers: remaining };
    handleTemplateChange(next);
    if (selectedStickerId === st.id) {
      setSelectedStickerId(remaining[0]?.id ?? null);
    }
    if (st.asset_filename) {
      const stillReferenced = remaining.some((s) => s.asset_filename === st.asset_filename);
      if (!stillReferenced) {
        void deleteStickerAsset(project.id, st.asset_filename).catch(() => {});
      }
    }
  };

  const handleThumbUpload = async (file: File | undefined) => {
    if (!file) return;
    setUploadingThumb(true);
    onError(null);
    try {
      const res = await uploadThumbnail(project.id, file);
      setThumbInfo(res);
      setThumbNonce((n) => n + 1);
    } catch (err) {
      onError(err instanceof ApiError ? err : String(err));
    } finally {
      setUploadingThumb(false);
      if (thumbInputRef.current) thumbInputRef.current.value = "";
    }
  };

  const handleDeleteThumb = async () => {
    setUploadingThumb(true);
    onError(null);
    try {
      const res = await deleteThumbnail(project.id);
      setThumbInfo(res);
    } catch (err) {
      onError(err instanceof ApiError ? err : String(err));
    } finally {
      setUploadingThumb(false);
    }
  };

  const handleBgmUpload = async (file: File | undefined) => {
    if (!file) return;
    setUploadingBgm(true);
    onError(null);
    try {
      const res = await uploadBgm(project.id, file);
      setBgmInfo(res);
      setBgmNonce((n) => n + 1);
    } catch (err) {
      onError(err instanceof ApiError ? err : String(err));
    } finally {
      setUploadingBgm(false);
      if (bgmInputRef.current) bgmInputRef.current.value = "";
    }
  };

  const handleDeleteBgm = async () => {
    setUploadingBgm(true);
    onError(null);
    try {
      const res = await deleteBgm(project.id);
      setBgmInfo(res);
    } catch (err) {
      onError(err instanceof ApiError ? err : String(err));
    } finally {
      setUploadingBgm(false);
    }
  };

  const handleStartRender = async () => {
    if (!hasNarration) return;
    setStarting(true);
    onError(null);
    try {
      if (saveTimerRef.current) {
        window.clearTimeout(saveTimerRef.current);
      }
      const job = await startVideoRender(project.id, selectedPreset, templateConfig);
      onRenderStarted(job.job_id);
    } catch (err) {
      onError(err instanceof ApiError ? err : String(err));
    } finally {
      setStarting(false);
    }
  };

  const previewUrl = bgInfo
    ? `${bgInfo.preview_url}?v=${previewNonce}`
    : `/api/projects/${encodeURIComponent(project.id)}/video/background/file`;
  const thumbPreviewUrl =
    thumbInfo?.present && thumbInfo.preview_url ? `${thumbInfo.preview_url}?v=${thumbNonce}` : null;
  const bgmAudioUrl =
    bgmInfo?.present && bgmInfo.audio_url ? `${bgmInfo.audio_url}?v=${bgmNonce}` : null;
  const introAudioDur = bgInfo?.intro_audio_duration_sec ?? project.intro_audio_duration_sec ?? null;
  const effectiveIntroExtended =
    Boolean(thumbInfo?.present && templateConfig.thumbnail_intro_enabled && introAudioDur && introAudioDur > templateConfig.thumbnail_intro_sec);

  const presetCards: Array<{
    id: ExportPreset;
    title: string;
    desc: string;
    icon: React.ReactNode;
  }> = [
    {
      id: "keep_original",
      title: t("background.presetKeepTitle"),
      desc: t("background.presetKeepDesc"),
      icon: <Zap className="w-5 h-5 text-ink" />,
    },
    {
      id: "youtube_16_9",
      title: t("background.presetYoutubeTitle"),
      desc: t("background.presetYoutubeDesc"),
      icon: <Monitor className="w-5 h-5 text-ink" />,
    },
    {
      id: "tiktok_9_16",
      title: t("background.presetTiktokTitle"),
      desc: t("background.presetTiktokDesc"),
      icon: <Smartphone className="w-5 h-5 text-ink" />,
    },
  ];

  return (
    <div className="space-y-6">
      {!hasNarration && (
        <div className="rounded-2xl bg-coral-bg border border-coral/30 px-5 py-4 flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3 text-coral-text font-bold">
            <AlertTriangle className="w-5 h-5 shrink-0" />
            <span>{t("background.noNarrationYet")}</span>
          </div>
          <button
            type="button"
            onClick={onPrevStep}
            className="min-h-[44px] px-4 rounded-xl bg-card border border-coral/40 text-coral-text font-bold hover:bg-hero transition-colors"
          >
            {t("background.goToNarrator")}
          </button>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        {/* Left: Bounded Background Preview */}
        <section className="lg:col-span-7 bg-card border border-warm-border rounded-2xl p-6 shadow-soft space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-xl font-bold text-ink">{t("background.previewTitle")}</h2>
            {bgInfo && (
              <span className="px-3 py-1 rounded-full bg-hero border border-hero-border text-xs font-bold text-ink">
                {bgInfo.width}×{bgInfo.height} · {Math.round(bgInfo.duration_sec)}s · {bgInfo.fps} fps
              </span>
            )}
          </div>

          {loading ? (
            <div className="aspect-video max-h-[440px] w-full rounded-2xl bg-hero border border-warm-border flex items-center justify-center">
              <Loader2 className="w-8 h-8 animate-spin text-ink-muted" />
            </div>
          ) : templateConfig.enabled || thumbPreviewUrl ? (
            <TemplatePreviewCanvas
              projectId={project.id}
              videoSrc={previewUrl}
              thumbnailSrc={thumbPreviewUrl}
              config={templateConfig}
              selectedStickerId={selectedStickerId}
              onSelectSticker={setSelectedStickerId}
              onUpdateSticker={handleUpdateStickerFromCanvas}
              onDeleteSticker={handleDeleteSticker}
            />
          ) : (
            <VideoFrame
              src={previewUrl}
              aspectPreset={selectedPreset}
              loop
              muted
              autoPlay
              controls
            />
          )}

          {bgInfo && (
            <div className="rounded-2xl bg-hero/70 border border-hero-border px-4 py-3 flex flex-wrap items-center gap-2.5 text-sm font-bold text-ink">
              <Repeat className="w-4 h-4 text-periwinkle-text shrink-0" />
              <span>
                {bgInfo.source === "custom" ? bgInfo.filename : t("background.defaultTitle")} (
                {Math.round(bgInfo.duration_sec)}s) → {t("background.loopSummary")} {bgInfo.loop_count}
                {t("background.timesToMatch")}{" "}
                {bgInfo.audio_duration_sec
                  ? `${formatDuration(bgInfo.audio_duration_sec)} ${t("background.narrationUnit")}`
                  : "narration"}
              </span>
            </div>
          )}
        </section>

        {/* Right: Source + Export Preset + Start Render */}
        <div className="lg:col-span-5 space-y-5">
          {/* Background Source Card */}
          <section className="bg-card border border-warm-border rounded-2xl p-6 shadow-soft space-y-4">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-xl font-bold text-ink">{t("background.sourceTitle")}</h2>
              {bgInfo?.source === "custom" && (
                <button
                  type="button"
                  disabled={uploading}
                  onClick={handleResetDefault}
                  className="text-xs font-bold text-periwinkle-text hover:underline inline-flex items-center gap-1"
                >
                  <RefreshCw className="w-3.5 h-3.5" />
                  <span>{t("background.resetToDefault")}</span>
                </button>
              )}
            </div>

            {/* Default Mascot Card */}
            <button
              type="button"
              disabled={uploading}
              onClick={handleResetDefault}
              className={`w-full text-left rounded-2xl p-4 border transition-all flex items-center gap-3.5 ${
                bgInfo?.source !== "custom"
                  ? "bg-hero border-sunny shadow-soft"
                  : "bg-canvas border-warm-border hover:bg-hero/50"
              }`}
            >
              <div className="w-11 h-11 rounded-xl bg-sunny flex items-center justify-center shrink-0">
                <Film className="w-5 h-5 text-ink" />
              </div>
              <div className="flex-1 min-w-0">
                <div className="font-bold text-ink">{t("background.defaultTitle")}</div>
                <div className="text-xs text-ink-muted">{t("background.defaultDesc")}</div>
              </div>
              {bgInfo?.source !== "custom" && (
                <CheckCircle2 className="w-5 h-5 text-sage shrink-0" />
              )}
            </button>

            {/* Upload Custom Video Dropzone */}
            <div
              onDragOver={(e) => {
                e.preventDefault();
                setDragActive(true);
              }}
              onDragLeave={() => setDragActive(false)}
              onDrop={(e) => {
                e.preventDefault();
                setDragActive(false);
                const dropped = e.dataTransfer.files?.[0];
                void handleFileUpload(dropped);
              }}
              onClick={() => fileInputRef.current?.click()}
              role="button"
              tabIndex={0}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  fileInputRef.current?.click();
                }
              }}
              className={`rounded-2xl p-4 border-2 border-dashed transition-all cursor-pointer flex items-center gap-3.5 ${
                dragActive
                  ? "border-sunny bg-hero"
                  : bgInfo?.source === "custom"
                  ? "border-sunny bg-hero/70"
                  : "border-warm-border bg-canvas hover:bg-hero/40"
              }`}
            >
              <input
                ref={fileInputRef}
                type="file"
                accept=".mp4,.mov,.mkv,.webm,video/*"
                className="hidden"
                onChange={(e) => void handleFileUpload(e.target.files?.[0])}
              />
              <div className="w-11 h-11 rounded-xl bg-card border border-warm-border flex items-center justify-center shrink-0">
                {uploading ? (
                  <Loader2 className="w-5 h-5 animate-spin text-ink" />
                ) : (
                  <UploadCloud className="w-5 h-5 text-ink-muted" />
                )}
              </div>
              <div className="flex-1 min-w-0">
                <div className="font-bold text-ink leading-snug">
                  {uploading
                    ? t("background.uploading")
                    : bgInfo?.source === "custom"
                    ? `${t("background.customBadge")}: ${bgInfo.filename}`
                    : t("background.uploadTitle")}
                </div>
                <div className="text-xs text-ink-muted mt-0.5">{t("background.uploadDesc")}</div>
              </div>
              {bgInfo?.source === "custom" && !uploading && (
                <CheckCircle2 className="w-5 h-5 text-sage shrink-0" />
              )}
            </div>
          </section>

          {/* YouTube Video Template Controls */}
          <TemplateControlsPanel
            projectId={project.id}
            config={templateConfig}
            selectedStickerId={selectedStickerId}
            onSelectSticker={setSelectedStickerId}
            onChange={handleTemplateChange}
            onDeleteSticker={handleDeleteSticker}
            onError={(msg) => onError(msg)}
          />

          {/* Thumbnail Intro (1-10s) & 1280x720 Export */}
          <section className="bg-card border border-warm-border rounded-2xl p-6 shadow-soft space-y-4">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2.5">
                <div className="w-9 h-9 rounded-xl bg-periwinkle-bg flex items-center justify-center shrink-0">
                  <ImageIcon className="w-4 h-4 text-periwinkle-text" />
                </div>
                <div>
                  <h2 className="text-lg font-bold text-ink">{t("background.thumbTitle")}</h2>
                  <p className="text-xs text-ink-muted">{t("background.thumbDesc")}</p>
                </div>
              </div>
              {thumbInfo?.present && (
                <button
                  type="button"
                  disabled={uploadingThumb}
                  onClick={handleDeleteThumb}
                  className="text-xs font-bold text-coral-text hover:underline inline-flex items-center gap-1"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                  <span>{t("background.thumbRemove")}</span>
                </button>
              )}
            </div>

            <div
              onClick={() => thumbInputRef.current?.click()}
              role="button"
              tabIndex={0}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  thumbInputRef.current?.click();
                }
              }}
              className="rounded-2xl p-3.5 border-2 border-dashed border-warm-border bg-canvas hover:bg-hero/40 cursor-pointer flex items-center gap-3.5 transition-colors"
            >
              <input
                ref={thumbInputRef}
                type="file"
                accept=".jpg,.jpeg,.png,.webp,image/*"
                className="hidden"
                onChange={(e) => void handleThumbUpload(e.target.files?.[0])}
              />
              {thumbPreviewUrl ? (
                <img
                  src={thumbPreviewUrl}
                  alt="Thumbnail"
                  className="w-16 h-10 rounded-lg object-cover border border-warm-border shrink-0"
                />
              ) : (
                <div className="w-11 h-11 rounded-xl bg-card border border-warm-border flex items-center justify-center shrink-0">
                  {uploadingThumb ? (
                    <Loader2 className="w-5 h-5 animate-spin text-ink" />
                  ) : (
                    <UploadCloud className="w-5 h-5 text-ink-muted" />
                  )}
                </div>
              )}
              <div className="flex-1 min-w-0">
                <div className="text-sm font-bold text-ink truncate">
                  {thumbInfo?.present ? thumbInfo.filename : t("background.thumbUpload")}
                </div>
                {thumbInfo?.present && (
                  <div className="text-xs text-sage-text font-bold">1280×720 JPG</div>
                )}
              </div>
            </div>

            {thumbInfo?.present && (
              <div className="space-y-3 pt-1">
                <label className="flex items-center justify-between gap-2 cursor-pointer">
                  <span className="text-sm font-bold text-ink">{t("background.thumbIntroEnable")}</span>
                  <input
                    type="checkbox"
                    checked={templateConfig.thumbnail_intro_enabled}
                    onChange={(e) =>
                      handleTemplateChange({ ...templateConfig, thumbnail_intro_enabled: e.target.checked })
                    }
                    className="accent-sunny w-4 h-4"
                  />
                </label>

                {templateConfig.thumbnail_intro_enabled && (
                  <div className="space-y-2">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-bold text-ink-muted">{t("background.thumbIntroDuration")}</span>
                      <div className="flex items-center gap-1">
                        <input
                          type="number"
                          min={1}
                          max={10}
                          step={0.5}
                          value={templateConfig.thumbnail_intro_sec}
                          onChange={(e) => {
                            const raw = parseFloat(e.target.value);
                            if (!Number.isNaN(raw)) {
                              const clamped = Math.max(1, Math.min(10, raw));
                              handleTemplateChange({ ...templateConfig, thumbnail_intro_sec: clamped });
                            }
                          }}
                          className="w-16 min-h-[34px] px-2 rounded-lg bg-canvas border border-warm-border text-xs font-bold text-ink text-center"
                        />
                        <span className="text-xs font-bold text-ink-muted">s</span>
                      </div>
                    </div>
                    <input
                      type="range"
                      min={1}
                      max={10}
                      step={0.5}
                      value={templateConfig.thumbnail_intro_sec}
                      onChange={(e) =>
                        handleTemplateChange({
                          ...templateConfig,
                          thumbnail_intro_sec: parseFloat(e.target.value),
                        })
                      }
                      className="w-full accent-sunny cursor-pointer"
                    />
                    {introAudioDur && introAudioDur > 0 && (
                      <div className="rounded-xl bg-hero border border-hero-border px-3 py-2 text-xs font-bold text-ink">
                        {effectiveIntroExtended
                          ? `${t("background.thumbIntroVoiceExtended")} (${introAudioDur.toFixed(1)}s)`
                          : `${t("background.thumbIntroVoiceActive")} (${introAudioDur.toFixed(1)}s)`}
                      </div>
                    )}
                  </div>
                )}
              </div>
            )}
          </section>

          {/* Background Music (BGM: 1-50% volume, Voice stays 100%) */}
          <section className="bg-card border border-warm-border rounded-2xl p-6 shadow-soft space-y-4">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2.5">
                <div className="w-9 h-9 rounded-xl bg-sage-bg border border-sage-border flex items-center justify-center shrink-0">
                  <Music className="w-4 h-4 text-sage-text" />
                </div>
                <div>
                  <h2 className="text-lg font-bold text-ink">{t("background.bgmTitle")}</h2>
                  <p className="text-xs text-ink-muted">{t("background.bgmDesc")}</p>
                </div>
              </div>
              {bgmInfo?.present && (
                <button
                  type="button"
                  disabled={uploadingBgm}
                  onClick={handleDeleteBgm}
                  className="text-xs font-bold text-coral-text hover:underline inline-flex items-center gap-1"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                  <span>{t("background.bgmRemove")}</span>
                </button>
              )}
            </div>

            <div
              onClick={() => bgmInputRef.current?.click()}
              role="button"
              tabIndex={0}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  bgmInputRef.current?.click();
                }
              }}
              className="rounded-2xl p-3.5 border-2 border-dashed border-warm-border bg-canvas hover:bg-hero/40 cursor-pointer flex items-center gap-3.5 transition-colors"
            >
              <input
                ref={bgmInputRef}
                type="file"
                accept=".mp3,.wav,.m4a,.aac,.ogg,.flac,audio/*"
                className="hidden"
                onChange={(e) => void handleBgmUpload(e.target.files?.[0])}
              />
              <div className="w-11 h-11 rounded-xl bg-card border border-warm-border flex items-center justify-center shrink-0">
                {uploadingBgm ? (
                  <Loader2 className="w-5 h-5 animate-spin text-ink" />
                ) : (
                  <UploadCloud className="w-5 h-5 text-ink-muted" />
                )}
              </div>
              <div className="flex-1 min-w-0">
                <div className="text-sm font-bold text-ink truncate">
                  {bgmInfo?.present ? bgmInfo.filename : t("background.bgmUpload")}
                </div>
                {bgmInfo?.present && bgmInfo.duration_sec && (
                  <div className="text-xs text-ink-muted font-medium">
                    {formatDuration(bgmInfo.duration_sec)}
                  </div>
                )}
              </div>
            </div>

            {bgmInfo?.present && (
              <div className="space-y-3 pt-1">
                {bgmAudioUrl && (
                  <audio controls src={bgmAudioUrl} className="w-full h-9" />
                )}
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between text-xs font-bold">
                    <span className="text-ink">{t("background.bgmVolume")}</span>
                    <span className="px-2 py-0.5 rounded-full bg-sunny text-ink">
                      {templateConfig.bgm_volume}%
                    </span>
                  </div>
                  <input
                    type="range"
                    min={1}
                    max={50}
                    step={1}
                    value={templateConfig.bgm_volume}
                    onChange={(e) =>
                      handleTemplateChange({
                        ...templateConfig,
                        bgm_volume: Number(e.target.value),
                      })
                    }
                    className="w-full accent-sunny cursor-pointer"
                  />
                  <p className="text-[11px] font-medium text-ink-muted">{t("background.bgmVolumeHint")}</p>
                </div>

                <div className="space-y-1.5">
                  <span className="block text-xs font-bold text-ink">{t("background.bgmStartMode")}</span>
                  <div className="grid grid-cols-2 gap-2">
                    {(
                      [
                        { id: "from_start", label: t("background.bgmFromStart") },
                        { id: "after_intro", label: t("background.bgmAfterIntro") },
                      ] as const
                    ).map((opt) => (
                      <button
                        key={opt.id}
                        type="button"
                        onClick={() =>
                          handleTemplateChange({ ...templateConfig, bgm_start_mode: opt.id })
                        }
                        className={`min-h-[38px] px-2.5 rounded-xl border text-xs font-bold transition-colors ${
                          templateConfig.bgm_start_mode === opt.id
                            ? "bg-hero border-sunny text-ink shadow-sm"
                            : "bg-canvas border-warm-border text-ink-muted hover:text-ink"
                        }`}
                      >
                        {opt.label}
                      </button>
                    ))}
                  </div>
                </div>
              </div>
            )}
          </section>

          {/* Export Preset Card */}
          <section className="bg-card border border-warm-border rounded-2xl p-6 shadow-soft space-y-3.5">
            <h2 className="text-xl font-bold text-ink">{t("background.presetTitle")}</h2>

            <div className="space-y-2.5">
              {presetCards.map((preset) => {
                const active = selectedPreset === preset.id;
                return (
                  <button
                    key={preset.id}
                    type="button"
                    onClick={() => void handleSelectPreset(preset.id)}
                    className={`w-full text-left rounded-2xl p-4 border transition-all flex items-start gap-3.5 ${
                      active
                        ? "bg-hero border-sunny shadow-soft"
                        : "bg-canvas border-warm-border hover:bg-hero/50"
                    }`}
                  >
                    <div
                      className={`w-10 h-10 rounded-xl flex items-center justify-center shrink-0 ${
                        active ? "bg-sunny" : "bg-card border border-warm-border"
                      }`}
                    >
                      {preset.icon}
                    </div>
                    <div className="flex-1 min-w-0">
                      <div className="font-bold text-ink text-sm sm:text-base">{preset.title}</div>
                      <div className="text-xs text-ink-muted mt-0.5">{preset.desc}</div>
                    </div>
                    {active && <CheckCircle2 className="w-5 h-5 text-sage shrink-0 mt-0.5" />}
                  </button>
                );
              })}
            </div>
          </section>

          {/* Actions */}
          <div className="flex flex-wrap items-center justify-between gap-3">
            <button
              type="button"
              onClick={onPrevStep}
              className="min-h-[48px] px-5 rounded-xl bg-card border border-warm-border text-ink font-bold inline-flex items-center gap-2 hover:bg-hero transition-colors"
            >
              <ArrowLeft className="w-4 h-4" />
              <span>{t("background.backToNarrator")}</span>
            </button>

            <button
              type="button"
              disabled={!hasNarration || starting || uploading}
              onClick={handleStartRender}
              className="flex-1 min-h-[52px] px-6 rounded-xl bg-sunny hover:bg-sunny-hover text-ink font-bold inline-flex items-center justify-center gap-2 shadow-soft disabled:opacity-45 disabled:cursor-not-allowed transition-colors"
            >
              {starting ? (
                <>
                  <Loader2 className="w-5 h-5 animate-spin" />
                  <span>{t("background.startingRender")}</span>
                </>
              ) : (
                <>
                  <span>{t("background.startRender")}</span>
                  <ArrowRight className="w-5 h-5" />
                </>
              )}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
