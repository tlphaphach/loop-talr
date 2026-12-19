import { Cpu, Pause, Play } from "lucide-react";
import { useI18n } from "../i18n/I18nContext";
import type { QueueState } from "../types";

interface Props {
  queueState: QueueState | null;
  onTogglePause: () => void;
}

export function QueueStatusBar({ queueState, onTogglePause }: Props) {
  const { t } = useI18n();
  if (!queueState) return null;

  const queued = queueState.counts.queued ?? 0;
  const running = queueState.counts.running ?? 0;
  const activeRes = queueState.active_resource;

  return (
    <div className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-hero border border-warm-border text-xs font-bold text-ink whitespace-nowrap shrink-0">
      <Cpu className={`w-3.5 h-3.5 shrink-0 ${running > 0 ? "text-periwinkle animate-pulse" : "text-ink-muted"}`} />
      <span>
        {queueState.paused
          ? t("factory.queuePaused")
          : running > 0
            ? `${t("factory.running")}: ${activeRes ? activeRes.toUpperCase() : "LOCAL"}`
            : t("factory.queueRunning")}
      </span>
      {queued > 0 && (
        <span className="px-2 py-0.5 rounded-full bg-sunny/30 text-ink">
          {queued} {t("factory.queued")}
        </span>
      )}
      <button
        type="button"
        onClick={onTogglePause}
        title={queueState.paused ? t("factory.resumeQueue") : t("factory.pauseQueue")}
        className="ml-1 p-1 rounded-full hover:bg-card border border-transparent hover:border-warm-border transition-colors"
      >
        {queueState.paused ? (
          <Play className="w-3.5 h-3.5 text-sage-text" />
        ) : (
          <Pause className="w-3.5 h-3.5 text-ink-muted" />
        )}
      </button>
    </div>
  );
}
