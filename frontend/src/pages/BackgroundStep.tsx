import { useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  Film,
  Loader2,
  Monitor,
  RefreshCw,
  Repeat,
  Smartphone,
  UploadCloud,
  Zap,
} from "lucide-react";
import {
  ApiError,
  getBackgroundInfo,
  resetDefaultBackground,
  startVideoRender,
  uploadCustomBackground,
} from "../api/client";
import { VideoFrame } from "../components/VideoFrame";
import { useI18n } from "../i18n/I18nContext";
import type { BackgroundInfo, ExportPreset, Project, ProjectUpdatePayload } from "../types";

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
  const [starting, setStarting] = useState(false);
  const [dragActive, setDragActive] = useState(false);
  const [previewNonce, setPreviewNonce] = useState(0);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const selectedPreset: ExportPreset = project.export_preset || "keep_original";
  const hasNarration = Boolean(project.audio_path && (project.audio_duration_sec || 0) > 0);

  useEffect(() => {
    let cancelled = false;
    async function load() {
      setLoading(true);
      try {
        const info = await getBackgroundInfo(project.id);
        if (!cancelled) {
          setBgInfo(info);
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

  const handleStartRender = async () => {
    if (!hasNarration) return;
    setStarting(true);
    onError(null);
    try {
      const job = await startVideoRender(project.id, selectedPreset);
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
