import { useEffect, useState } from "react";
import {
  ArrowLeft,
  Check,
  Clock,
  Copy,
  Cpu,
  Download,
  Edit3,
  Film,
  FolderOpen,
  LayoutGrid,
  Plus,
  Sparkles,
} from "lucide-react";
import {
  ApiError,
  getProjectReport,
  openProjectFolder,
} from "../api/client";
import { VideoFrame } from "../components/VideoFrame";
import { useI18n } from "../i18n/I18nContext";
import type { ExportPreset, Project, ProjectReport, StepTimingItem } from "../types";

interface Props {
  project: Project;
  onError: (err: ApiError | string | null) => void;
  onPrevStep: () => void;
  onReworkStep: (step: number) => void;
  onGoDashboard: () => void;
  onCreateProject: () => void;
}

function formatDurationMs(ms: number): string {
  if (!ms || ms <= 0) return "0s";
  const totalSec = ms / 1000;
  if (totalSec < 60) {
    return totalSec < 10 ? `${totalSec.toFixed(1)}s` : `${Math.round(totalSec)}s`;
  }
  const mins = Math.floor(totalSec / 60);
  const remSec = Math.round(totalSec % 60);
  if (mins < 60) {
    return `${mins}m ${remSec}s`;
  }
  const hrs = Math.floor(mins / 60);
  const remMin = mins % 60;
  return `${hrs}h ${remMin}m`;
}

function formatMediaDuration(sec: number | null | undefined): string {
  if (sec == null || sec <= 0) return "0:00";
  const total = Math.round(sec);
  const mins = Math.floor(total / 60);
  const rem = total % 60;
  return `${mins}m ${String(rem).padStart(2, "0")}s`;
}

function formatBytes(bytes: number | null | undefined): string {
  if (!bytes || bytes <= 0) return "—";
  const mb = bytes / (1024 * 1024);
  if (mb >= 1024) {
    return `${(mb / 1024).toFixed(2)} GB`;
  }
  if (mb >= 1) {
    return `${mb.toFixed(1)} MB`;
  }
  return `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

export function ReportPage({
  project,
  onError,
  onPrevStep,
  onReworkStep,
  onGoDashboard,
  onCreateProject,
}: Props) {
  const { t } = useI18n();
  const [report, setReport] = useState<ProjectReport | null>(null);
  const [loading, setLoading] = useState(true);
  const [openingFolder, setOpeningFolder] = useState(false);
  const [folderOpenedToast, setFolderOpenedToast] = useState(false);
  const [copiedPath, setCopiedPath] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    getProjectReport(project.id)
      .then((data) => {
        if (!cancelled) {
          setReport(data);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          onError(err instanceof ApiError ? err : String(err));
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [project.id, project.updated_at]);

  const handleOpenFolder = async () => {
    setOpeningFolder(true);
    onError(null);
    try {
      await openProjectFolder(project.id);
      setFolderOpenedToast(true);
      window.setTimeout(() => setFolderOpenedToast(false), 2500);
    } catch (err) {
      onError(err instanceof ApiError ? err : String(err));
    } finally {
      setOpeningFolder(false);
    }
  };

  const handleCopyPath = async (text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedPath(true);
      window.setTimeout(() => setCopiedPath(false), 2000);
    } catch {
      // ignore clipboard denial
    }
  };

  const presetLabel = (preset: string): string => {
    if (preset === "youtube_16_9") return t("report.presetYoutube");
    if (preset === "tiktok_9_16") return t("report.presetTiktok");
    return t("report.presetKeep");
  };

  const stepLabel = (name: StepTimingItem["step_name"]): string => {
    if (name === "story") return t("report.step1");
    if (name === "narrator") return t("report.step2");
    if (name === "background") return t("report.step3");
    return t("report.step4");
  };

  const stepBarColor = (name: StepTimingItem["step_name"]): string => {
    if (name === "story") return "bg-sunny";
    if (name === "narrator") return "bg-ink";
    if (name === "background") return "bg-periwinkle";
    return "bg-periwinkle-text";
  };

  if (loading && !report) {
    return (
      <div className="space-y-6 animate-pulse">
        <div className="h-36 rounded-3xl bg-hero border border-hero-border" />
        <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
          <div className="h-32 rounded-2xl bg-card border border-warm-border" />
          <div className="h-32 rounded-2xl bg-card border border-warm-border" />
          <div className="h-32 rounded-2xl bg-card border border-warm-border" />
        </div>
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
          <div className="lg:col-span-5 h-80 rounded-2xl bg-card border border-warm-border" />
          <div className="lg:col-span-7 h-80 rounded-2xl bg-card border border-warm-border" />
        </div>
      </div>
    );
  }

  const out = report?.output_video;
  const ready = Boolean(out?.ready && out.stream_url);
  const totalMs = report?.total_duration_ms ?? 0;
  const steps = report?.steps ?? [];
  const maxStepMs = Math.max(1, ...steps.map((s) => s.duration_ms));
  const resolutionTag =
    out?.width && out?.height ? `${out.width}×${out.height}` : presetLabel(project.export_preset);
  const fpsTag = out?.fps ? `${Math.round(out.fps)}fps` : "MP4";
  const displayPath = out?.path || out?.folder_path || "";

  return (
    <div className="space-y-6">
      {/* Hero Banner */}
      <section className="rounded-3xl bg-hero border border-hero-border p-6 sm:p-8 shadow-soft flex flex-col lg:flex-row lg:items-center lg:justify-between gap-6">
        <div className="flex flex-col sm:flex-row items-center sm:items-start gap-5 text-center sm:text-left">
          <div className="w-20 h-20 rounded-2xl bg-card border border-hero-border shrink-0 overflow-hidden flex items-center justify-center shadow-sm">
            <img src="/logo.png" alt="LoopTalr Mascot" className="w-16 h-16 object-contain" />
          </div>
          <div className="space-y-2">
            <span
              className={`inline-flex items-center gap-1.5 px-3.5 py-1 rounded-full text-xs font-bold ${
                ready
                  ? "bg-sage-bg border border-sage-border text-sage-text"
                  : "bg-coral-bg text-coral-text"
              }`}
            >
              <Sparkles className="w-3.5 h-3.5" />
              <span>{ready ? t("report.exportComplete") : t("report.pendingBadge")}</span>
            </span>
            <h2 className="text-2xl sm:text-3xl font-bold text-ink">
              {ready ? t("report.readyTitle") : t("report.pendingTitle")}
            </h2>
            <p className="text-sm sm:text-base text-ink-muted max-w-2xl">
              {ready ? t("report.readySubtitle") : t("report.pendingSubtitle")}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-center lg:justify-end gap-3 shrink-0">
          {ready && out?.download_url ? (
            <a
              href={out.download_url}
              download
              className="min-h-[48px] px-6 rounded-xl bg-sunny hover:bg-sunny-hover text-ink font-bold inline-flex items-center gap-2 shadow-sm transition-colors"
            >
              <Download className="w-5 h-5" />
              <span>{t("report.downloadMp4")}</span>
            </a>
          ) : (
            <button
              type="button"
              onClick={() => onReworkStep(3)}
              className="min-h-[48px] px-6 rounded-xl bg-sunny hover:bg-sunny-hover text-ink font-bold inline-flex items-center gap-2 shadow-sm transition-colors"
            >
              <Film className="w-5 h-5" />
              <span>{t("report.goToRender")}</span>
            </button>
          )}

          <button
            type="button"
            disabled={openingFolder}
            onClick={handleOpenFolder}
            className="min-h-[48px] px-6 rounded-xl bg-ink hover:opacity-90 text-white font-bold inline-flex items-center gap-2 shadow-sm disabled:opacity-50 transition-opacity"
          >
            {folderOpenedToast ? (
              <Check className="w-5 h-5" />
            ) : (
              <FolderOpen className="w-5 h-5" />
            )}
            <span>
              {folderOpenedToast ? t("report.folderOpened") : t("report.openFolder")}
            </span>
          </button>
        </div>
      </section>

      {/* 3 Summary Metric Cards */}
      <section className="grid grid-cols-1 md:grid-cols-3 gap-5">
        {/* Card 1: Total Workflow Time */}
        <div className="bg-card border border-warm-border rounded-2xl p-6 shadow-soft flex items-start gap-4">
          <div className="w-12 h-12 rounded-xl bg-hero border border-hero-border flex items-center justify-center shrink-0 text-ink">
            <Clock className="w-6 h-6" />
          </div>
          <div className="min-w-0 space-y-1">
            <p className="text-sm font-bold text-ink-muted">{t("report.totalWorkflowTime")}</p>
            <p className="text-xl sm:text-2xl font-bold text-ink whitespace-nowrap">
              {formatDurationMs(totalMs)}
            </p>
            <p className="text-xs text-ink-muted">{t("report.processedOffline")}</p>
          </div>
        </div>

        {/* Card 2: AI Tokens Used */}
        <div className="bg-card border border-warm-border rounded-2xl p-6 shadow-soft flex items-start gap-4">
          <div className="w-12 h-12 rounded-xl bg-periwinkle-bg flex items-center justify-center shrink-0 text-periwinkle-text">
            <Cpu className="w-6 h-6" />
          </div>
          <div className="min-w-0 space-y-1">
            <p className="text-sm font-bold text-ink-muted">{t("report.aiTokensUsed")}</p>
            {report?.ai_used ? (
              <>
                <p className="text-xl sm:text-2xl font-bold text-ink whitespace-nowrap">
                  {report.total_tokens.toLocaleString()}{" "}
                  <span className="text-sm font-semibold text-ink-muted">{t("report.tokensUnit")}</span>
                </p>
                <p className="text-xs text-ink-muted">
                  {t("report.promptLabel")}: {report.prompt_tokens.toLocaleString()} ·{" "}
                  {t("report.storyLabel")}: {report.completion_tokens.toLocaleString()}
                </p>
              </>
            ) : (
              <>
                <p className="text-xl sm:text-2xl font-bold text-ink">
                  {t("report.naPasted")}
                </p>
                <p className="text-xs text-ink-muted">{t("report.pastedSubtitle")}</p>
              </>
            )}
          </div>
        </div>

        {/* Card 3: Final Video */}
        <div className="bg-card border border-warm-border rounded-2xl p-6 shadow-soft flex items-start gap-4">
          <div className="w-12 h-12 rounded-xl bg-sage-bg border border-sage-border flex items-center justify-center shrink-0 text-sage-text">
            <Film className="w-6 h-6" />
          </div>
          <div className="min-w-0 space-y-1">
            <p className="text-sm font-bold text-ink-muted">{t("report.finalVideo")}</p>
            {ready ? (
              <>
                <p className="text-xl sm:text-2xl font-bold text-ink whitespace-nowrap">
                  {formatMediaDuration(out?.duration_sec ?? project.audio_duration_sec)} ·{" "}
                  {formatBytes(out?.file_size_bytes)}
                </p>
                <p className="text-xs text-ink-muted">
                  {resolutionTag} · {presetLabel(project.export_preset)}
                </p>
              </>
            ) : (
              <>
                <p className="text-2xl font-bold text-ink">{t("report.notRenderedYet")}</p>
                <p className="text-xs text-ink-muted">{presetLabel(project.export_preset)}</p>
              </>
            )}
          </div>
        </div>
      </section>

      {/* 2-Column Detail Grid */}
      <section className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        {/* Per-Step Time Breakdown */}
        <div className="lg:col-span-5 bg-card border border-warm-border rounded-2xl p-6 shadow-soft space-y-5">
          <div className="flex items-center justify-between gap-3">
            <h3 className="text-lg font-bold text-ink">{t("report.breakdownTitle")}</h3>
            <span className="px-3 py-1 rounded-full bg-hero border border-hero-border text-xs font-bold text-ink whitespace-nowrap shrink-0">
              {formatDurationMs(totalMs)} {t("report.totalSuffix")}
            </span>
          </div>

          <div className="space-y-4">
            {steps.map((step) => {
              const pct =
                step.duration_ms > 0
                  ? Math.max(8, Math.round((step.duration_ms / maxStepMs) * 100))
                  : 0;
              return (
                <div key={step.step_name} className="space-y-1.5">
                  <div className="flex items-center justify-between gap-2 text-sm">
                    <span className="font-bold text-ink">{stepLabel(step.step_name)}</span>
                    <span className="font-bold text-ink-muted">
                      {step.runs > 0 ? formatDurationMs(step.duration_ms) : t("report.notRun")}
                    </span>
                  </div>
                  <div className="w-full h-2.5 rounded-full bg-hero border border-warm-border overflow-hidden">
                    <div
                      className={`h-full rounded-full transition-all duration-300 ${stepBarColor(
                        step.step_name,
                      )}`}
                      style={{ width: `${pct}%` }}
                    />
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        {/* Final Video Preview (Strictly Bounded per NFR-3) */}
        <div className="lg:col-span-7 bg-card border border-warm-border rounded-2xl p-6 shadow-soft space-y-4">
          <div className="flex items-center justify-between gap-3">
            <h3 className="text-lg font-bold text-ink">{t("report.previewTitle")}</h3>
            <span className="px-3 py-1 rounded-full bg-periwinkle-bg text-periwinkle-text text-xs font-bold">
              {resolutionTag} · {fpsTag}
            </span>
          </div>

          {ready && out?.stream_url ? (
            <VideoFrame
              src={`${out.stream_url}?t=${encodeURIComponent(project.updated_at)}`}
              aspectPreset={(out.export_preset as ExportPreset) || "keep_original"}
              controls
            />
          ) : (
            <div className="rounded-2xl bg-hero border border-hero-border p-8 text-center space-y-4">
              <p className="text-base font-bold text-ink">{t("report.pendingTitle")}</p>
              <p className="text-sm text-ink-muted max-w-md mx-auto">
                {t("report.pendingSubtitle")}
              </p>
              <button
                type="button"
                onClick={() => onReworkStep(3)}
                className="min-h-[48px] px-5 rounded-xl bg-sunny hover:bg-sunny-hover text-ink font-bold inline-flex items-center gap-2 transition-colors"
              >
                <Film className="w-4 h-4" />
                <span>{t("report.goToRender")}</span>
              </button>
            </div>
          )}

          {/* Exported 1280x720 YouTube Thumbnail */}
          {out?.output_thumbnail_download_url && out?.output_thumbnail_url && (
            <div className="rounded-xl bg-hero border border-hero-border p-4 flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-3">
                <img
                  src={`${out.output_thumbnail_url}?t=${encodeURIComponent(project.updated_at)}`}
                  alt="1280x720 Thumbnail"
                  className="w-24 h-14 rounded-lg object-cover border border-warm-border shrink-0"
                />
                <div>
                  <p className="text-sm font-bold text-ink">{t("report.thumbnailReady")}</p>
                  <p className="text-xs text-ink-muted">1280×720 JPEG</p>
                </div>
              </div>
              <a
                href={out.output_thumbnail_download_url}
                download
                className="min-h-[42px] px-4 rounded-xl bg-sunny hover:bg-sunny-hover text-ink text-xs sm:text-sm font-bold inline-flex items-center gap-2 transition-colors"
              >
                <Download className="w-4 h-4" />
                <span>{t("report.downloadThumbnail")}</span>
              </a>
            </div>
          )}

          {/* Output Path + Copy */}
          <div className="rounded-xl bg-canvas border border-warm-border px-4 py-3 flex items-center justify-between gap-3">
            <div className="flex items-center gap-2.5 min-w-0">
              <FolderOpen className="w-4 h-4 text-ink-muted shrink-0" />
              <code className="text-xs sm:text-sm text-ink truncate" title={displayPath}>
                {displayPath}
              </code>
            </div>
            <button
              type="button"
              onClick={() => handleCopyPath(displayPath)}
              className="min-h-[40px] px-3.5 rounded-lg bg-card border border-warm-border hover:bg-hero text-ink text-xs font-bold inline-flex items-center gap-1.5 shrink-0 transition-colors"
            >
              {copiedPath ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
              <span>{copiedPath ? t("report.copiedPath") : t("report.copyPath")}</span>
            </button>
          </div>
        </div>
      </section>

      {/* Footer Actions */}
      <footer className="bg-card border border-warm-border rounded-2xl px-6 py-4 shadow-soft flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <button
            type="button"
            onClick={onPrevStep}
            className="min-h-[48px] px-5 rounded-xl bg-card border border-warm-border hover:bg-hero text-ink font-bold inline-flex items-center gap-2 transition-colors"
          >
            <ArrowLeft className="w-4 h-4" />
            <span>{t("report.backToRender")}</span>
          </button>

          <button
            type="button"
            onClick={() => onReworkStep(1)}
            className="min-h-[48px] px-5 rounded-xl bg-card border border-warm-border hover:bg-hero text-ink font-bold inline-flex items-center gap-2 transition-colors"
          >
            <Edit3 className="w-4 h-4" />
            <span>{t("report.reworkStory")}</span>
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <button
            type="button"
            onClick={onGoDashboard}
            className="min-h-[48px] px-5 rounded-xl bg-card border border-warm-border hover:bg-hero text-ink font-bold inline-flex items-center gap-2 transition-colors"
          >
            <LayoutGrid className="w-4 h-4" />
            <span>{t("report.backToProjects")}</span>
          </button>

          <button
            type="button"
            onClick={onCreateProject}
            className="min-h-[48px] px-6 rounded-xl bg-sunny hover:bg-sunny-hover text-ink font-bold inline-flex items-center gap-2 transition-colors"
          >
            <Plus className="w-4 h-4" />
            <span>{t("report.createNewStory").replace(/^\+\s*/, "")}</span>
          </button>
        </div>
      </footer>
    </div>
  );
}
