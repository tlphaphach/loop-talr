import { useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  Check,
  Clock,
  Download,
  Hourglass,
  Loader2,
  Play,
  RefreshCw,
  XCircle,
} from "lucide-react";
import {
  ApiError,
  cancelJob,
  getOutputVideoUrl,
  getProject,
  getThumbnailExportUrl,
  startVideoRender,
  subscribeJobEvents,
} from "../api/client";
import { ProgressDrawer } from "../components/ProgressDrawer";
import { VideoFrame } from "../components/VideoFrame";
import { useI18n } from "../i18n/I18nContext";
import type { JobEvent, Project } from "../types";

interface Props {
  project: Project;
  activeJobId: string | null;
  onSetActiveJobId: (jobId: string | null) => void;
  onProjectSynced: (project: Project) => void;
  onError: (err: ApiError | string | null) => void;
  onPrevStep: () => void;
  onNextStep: () => void;
}

function formatElapsed(seconds: number): string {
  const mins = Math.floor(seconds / 60);
  const rem = seconds % 60;
  return `${String(mins).padStart(2, "0")}:${String(rem).padStart(2, "0")}`;
}

export function RenderStep({
  project,
  activeJobId,
  onSetActiveJobId,
  onProjectSynced,
  onError,
  onPrevStep,
  onNextStep,
}: Props) {
  const { lang, t } = useI18n();
  const [jobEvent, setJobEvent] = useState<JobEvent | null>(null);
  const [techLines, setTechLines] = useState<string[]>([]);
  const [elapsedSec, setElapsedSec] = useState(0);
  const [starting, setStarting] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const unsubRef = useRef<(() => void) | null>(null);

  const isCancelled = jobEvent?.status === "cancelled";
  const isRunning = Boolean(
    activeJobId &&
      (!jobEvent ||
        (jobEvent.status !== "completed" &&
          jobEvent.status !== "failed" &&
          jobEvent.status !== "cancelled")),
  );
  const isCompleted =
    jobEvent?.status === "completed" ||
    ((!activeJobId || isCancelled) && Boolean(project.output_video_path));
  const isFailed = jobEvent?.status === "failed";

  // Elapsed timer while rendering
  useEffect(() => {
    if (!isRunning) return;
    setElapsedSec(0);
    const timer = window.setInterval(() => {
      setElapsedSec((prev) => prev + 1);
    }, 1000);
    return () => window.clearInterval(timer);
  }, [activeJobId, isRunning]);

  // Subscribe to SSE job events
  useEffect(() => {
    if (unsubRef.current) {
      unsubRef.current();
      unsubRef.current = null;
    }
    if (!activeJobId) return;

    setJobEvent(null);
    setTechLines([]);

    const unsub = subscribeJobEvents(activeJobId, {
      onEvent: async (ev) => {
        setJobEvent(ev);
        if (ev.technical) {
          const parts: string[] = [];
          if (ev.technical.preset) parts.push(`preset=${String(ev.technical.preset)}`);
          if (ev.technical.target_resolution) {
            parts.push(`res=${String(ev.technical.target_resolution)}`);
          }
          if (ev.technical.ffmpeg_speed) parts.push(`speed=${String(ev.technical.ffmpeg_speed)}`);
          if (ev.technical.ffmpeg_fps) parts.push(`fps=${String(ev.technical.ffmpeg_fps)}`);
          if (ev.technical.ram_available_mb) {
            parts.push(`ram_avail=${String(ev.technical.ram_available_mb)}MB`);
          }
          if (parts.length > 0) {
            const line = `[${ev.stage}] ${parts.join(", ")}`;
            setTechLines((prev) => {
              if (prev[prev.length - 1] === line) return prev;
              return [...prev.slice(-24), line];
            });
          }
        }

        if (ev.status === "completed") {
          setCancelling(false);
          try {
            const latest = await getProject(project.id);
            onProjectSynced(latest);
          } catch {
            // ignore sync error
          }
        } else if (ev.status === "cancelled") {
          setCancelling(false);
          onSetActiveJobId(null);
        } else if (ev.status === "failed" && ev.error) {
          setCancelling(false);
          onError(new ApiError(ev.error, 500));
        }
      },
    });

    unsubRef.current = unsub;
    return () => {
      unsub();
    };
  }, [activeJobId, project.id]);

  const handleTriggerRender = async () => {
    setStarting(true);
    setCancelling(false);
    onError(null);
    try {
      const job = await startVideoRender(project.id, project.export_preset || "keep_original");
      onSetActiveJobId(job.job_id);
    } catch (err) {
      onError(err instanceof ApiError ? err : String(err));
    } finally {
      setStarting(false);
    }
  };

  const handleCancelRender = async () => {
    if (!activeJobId || cancelling) return;
    setCancelling(true);
    try {
      await cancelJob(activeJobId);
    } catch {
      // SSE handler will clear running state
    }
  };

  const pct = isCompleted ? 100 : Math.round(jobEvent?.progress ?? (activeJobId ? 5 : 0));
  const stage = jobEvent?.stage || (isCompleted ? "completed" : "queued");

  const stages = useMemo(() => {
    const order = [
      "validating_inputs",
      "generating_overlays",
      "mixing_audio",
      "preframing",
      "rendering_video",
      "verifying_output",
      "completed",
    ];
    const currentIdx = order.indexOf(stage);

    const resolveStatus = (targetStage: string): "done" | "in_progress" | "pending" => {
      if (isCompleted) return "done";
      if (!activeJobId) return "pending";
      const targetIdx = order.indexOf(targetStage);
      if (currentIdx > targetIdx) return "done";
      if (currentIdx === targetIdx) return "in_progress";
      return "pending";
    };

    const items = [
      { id: "validating_inputs", label: t("render.stageValidate"), state: resolveStatus("validating_inputs") },
      ...(project.video_template?.enabled || project.thumbnail_path
        ? [{ id: "generating_overlays", label: t("render.stageOverlays"), state: resolveStatus("generating_overlays") }]
        : []),
      ...(project.intro_audio_path || project.bgm_audio_path || project.thumbnail_path
        ? [{ id: "mixing_audio", label: t("render.stageMixAudio"), state: resolveStatus("mixing_audio") }]
        : []),
      { id: "preframing", label: t("render.stagePreframe"), state: resolveStatus("preframing") },
      { id: "rendering_video", label: t("render.stageLoop"), state: resolveStatus("rendering_video") },
      { id: "verifying_output", label: t("render.stageVerify"), state: resolveStatus("verifying_output") },
    ];
    return items;
  }, [stage, isCompleted, activeJobId, project.video_template, project.thumbnail_path, project.intro_audio_path, project.bgm_audio_path, t]);

  const statusText = jobEvent
    ? lang === "vi"
      ? jobEvent.message_vi
      : jobEvent.message_en
    : isCompleted
    ? t("render.readyTitle")
    : t("render.idleDesc");

  return (
    <div className="space-y-6">
      {/* Main Progress / Result Card */}
      <section className="bg-card border border-warm-border rounded-2xl p-6 sm:p-8 shadow-soft space-y-6">
        {/* Mascot + Title */}
        <div className="text-center space-y-3">
          <div className="w-20 h-20 rounded-2xl bg-hero border border-hero-border mx-auto flex items-center justify-center overflow-hidden shadow-soft">
            <img src="/logo.png" alt="LoopTalr Mascot" className="w-16 h-16 object-contain" />
          </div>
          <h2 className="text-2xl sm:text-3xl font-bold text-ink">
            {isFailed
              ? t("render.failedTitle")
              : isCancelled
              ? t("render.cancelledTitle")
              : isCompleted
              ? t("render.readyTitle")
              : activeJobId
              ? t("render.creatingTitle")
              : t("render.idleTitle")}
          </h2>
          <p className="text-sm sm:text-base text-ink-muted max-w-2xl mx-auto">{statusText}</p>
        </div>

        {/* Progress Bar + Elapsed Pill */}
        {(activeJobId || isCompleted) && (
          <div className="space-y-2.5 max-w-3xl mx-auto">
            <div className="flex items-center justify-between gap-3">
              <span className="text-2xl font-bold text-ink">{pct}%</span>
              <span className="px-3.5 py-1.5 rounded-full bg-hero border border-hero-border text-xs sm:text-sm font-bold text-ink inline-flex items-center gap-1.5">
                <Clock className="w-4 h-4 text-ink-muted" />
                <span>
                  {formatElapsed(elapsedSec)} {t("render.elapsed")}
                </span>
              </span>
            </div>

            <div className="w-full h-3.5 rounded-full bg-hero border border-warm-border overflow-hidden">
              <div
                className={`h-full rounded-full transition-all duration-300 ${
                  isFailed ? "bg-coral" : "bg-sunny"
                }`}
                style={{ width: `${Math.max(4, pct)}%` }}
              />
            </div>
          </div>
        )}

        {/* Layer 2: Render Stages Checklist */}
        <div className="max-w-3xl mx-auto rounded-2xl bg-canvas border border-warm-border p-4 sm:p-5 space-y-3">
          <h3 className="text-base font-bold text-ink">{t("render.stagesTitle")}</h3>
          <div className="divide-y divide-warm-border/70">
            {stages.map((item) => (
              <div key={item.id} className="py-3 flex items-center justify-between gap-3">
                <div className="flex items-center gap-3 min-w-0">
                  {item.state === "done" ? (
                    <span className="w-7 h-7 rounded-full bg-sage-bg border border-sage-border text-sage-text flex items-center justify-center shrink-0">
                      <Check className="w-4 h-4" />
                    </span>
                  ) : item.state === "in_progress" ? (
                    <span className="w-7 h-7 rounded-full bg-sunny text-ink flex items-center justify-center shrink-0">
                      <Hourglass className="w-4 h-4 animate-pulse" />
                    </span>
                  ) : isFailed ? (
                    <span className="w-7 h-7 rounded-full bg-coral-bg text-coral-text flex items-center justify-center shrink-0">
                      <XCircle className="w-4 h-4" />
                    </span>
                  ) : (
                    <span className="w-7 h-7 rounded-full bg-hero border border-warm-border text-ink-muted flex items-center justify-center shrink-0">
                      <span className="w-2 h-2 rounded-full bg-ink-muted/40" />
                    </span>
                  )}
                  <span className="text-sm sm:text-base font-bold text-ink truncate">{item.label}</span>
                </div>

                <span
                  className={`px-3 py-1 rounded-full text-xs font-bold shrink-0 ${
                    item.state === "done"
                      ? "bg-sage-bg text-sage-text border border-sage-border"
                      : item.state === "in_progress"
                      ? "bg-sunny text-ink"
                      : "bg-hero text-ink-muted"
                  }`}
                >
                  {item.state === "done"
                    ? t("render.statusDone")
                    : item.state === "in_progress"
                    ? t("render.statusInProgress")
                    : t("render.statusPending")}
                </span>
              </div>
            ))}
          </div>
        </div>

        {/* Bounded Output Player when Completed */}
        {isCompleted && project.output_video_path && (
          <div className="max-w-3xl mx-auto pt-2 space-y-4">
            <VideoFrame
              src={`${getOutputVideoUrl(project.id)}?t=${encodeURIComponent(project.updated_at)}`}
              aspectPreset={project.export_preset || "keep_original"}
              controls
            />

            {project.output_thumbnail_path && (
              <div className="rounded-2xl bg-hero border border-hero-border p-4 flex flex-wrap items-center justify-between gap-4">
                <div className="flex items-center gap-3">
                  <img
                    src={`${getThumbnailExportUrl(project.id)}?t=${encodeURIComponent(project.updated_at)}`}
                    alt="1280x720 Thumbnail"
                    className="w-24 h-14 rounded-lg object-cover border border-warm-border shrink-0"
                  />
                  <div>
                    <p className="font-bold text-ink text-sm">{t("report.thumbnailReady")}</p>
                    <p className="text-xs text-ink-muted">1280×720 JPEG</p>
                  </div>
                </div>
                <a
                  href={getThumbnailExportUrl(project.id, true)}
                  download
                  className="min-h-[42px] px-4 rounded-xl bg-sunny hover:bg-sunny-hover text-ink text-sm font-bold inline-flex items-center gap-2 transition-colors"
                >
                  <Download className="w-4 h-4" />
                  <span>{t("report.downloadThumbnail")}</span>
                </a>
              </div>
            )}
          </div>
        )}

        {/* Navigation / Action Buttons */}
        <div className="flex flex-wrap items-center justify-between gap-3 pt-2 max-w-3xl mx-auto">
          <button
            type="button"
            disabled={isRunning}
            onClick={onPrevStep}
            className="min-h-[48px] px-5 rounded-xl bg-card border border-warm-border text-ink font-bold inline-flex items-center gap-2 hover:bg-hero disabled:opacity-45 transition-colors"
          >
            <ArrowLeft className="w-4 h-4" />
            <span>{t("render.backToBackground")}</span>
          </button>

          <div className="flex flex-wrap items-center gap-3">
            {isRunning && activeJobId && (
              <button
                type="button"
                disabled={cancelling}
                onClick={handleCancelRender}
                className="min-h-[48px] px-5 rounded-xl bg-coral-bg border border-coral text-coral-text font-bold inline-flex items-center gap-2 hover:opacity-90 disabled:opacity-50 transition-opacity"
              >
                <XCircle className="w-4 h-4" />
                <span>{cancelling ? t("render.cancelling") : t("render.cancelRender")}</span>
              </button>
            )}

            {(!activeJobId || isCompleted || isFailed || isCancelled) && (
              <button
                type="button"
                disabled={starting || !project.audio_path}
                onClick={handleTriggerRender}
                className="min-h-[48px] px-5 rounded-xl bg-card border border-warm-border text-ink font-bold inline-flex items-center gap-2 hover:bg-hero disabled:opacity-45 transition-colors"
              >
                {starting ? (
                  <Loader2 className="w-4 h-4 animate-spin" />
                ) : isCompleted ? (
                  <RefreshCw className="w-4 h-4" />
                ) : (
                  <Play className="w-4 h-4" />
                )}
                <span>{isCompleted ? t("render.rerender") : t("background.startRender")}</span>
              </button>
            )}

            <button
              type="button"
              disabled={!isCompleted}
              onClick={onNextStep}
              className="min-h-[48px] px-6 rounded-xl bg-sunny hover:bg-sunny-hover text-ink font-bold inline-flex items-center gap-2 disabled:opacity-45 disabled:cursor-not-allowed transition-colors"
            >
              <span>{t("render.continueToReport")}</span>
              <ArrowRight className="w-4 h-4" />
            </button>
          </div>
        </div>
      </section>

      {/* Layer 3: Collapsible Under the Hood Technical Log */}
      <ProgressDrawer
        traceId={jobEvent?.trace_id || "-"}
        lines={
          techLines.length > 0
            ? techLines
            : [
                `preset: ${project.export_preset || "keep_original"}`,
                `audio_duration_sec: ${project.audio_duration_sec ?? "-"}`,
              ]
        }
      />
    </div>
  );
}
