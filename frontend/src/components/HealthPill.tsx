import { useEffect, useRef, useState } from "react";
import { RefreshCw } from "lucide-react";
import { getHealth } from "../api/client";
import { useI18n } from "../i18n/I18nContext";
import type { HealthStatus } from "../types";

export function HealthPill() {
  const { t } = useI18n();
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);

  const refresh = async () => {
    setLoading(true);
    try {
      const data = await getHealth();
      setHealth(data);
    } catch {
      setHealth(null);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    refresh();
  }, []);

  useEffect(() => {
    const onDocClick = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", onDocClick);
    return () => document.removeEventListener("mousedown", onDocClick);
  }, []);

  const status = health?.status ?? "warning";
  const pillStyle =
    status === "ok"
      ? "bg-sage-bg text-sage-text border border-sage-border"
      : status === "error"
      ? "bg-coral-bg text-coral-text border border-coral/30"
      : "bg-hero border border-hero-border text-ink";

  const dotStyle =
    status === "ok"
      ? "bg-sage"
      : status === "error"
      ? "bg-coral"
      : "bg-sunny-hover";

  const label = !health
    ? t("health.loading")
    : status === "ok"
    ? t("health.ready")
    : status === "error"
    ? t("health.error")
    : t("health.warning");

  return (
    <div ref={containerRef} className="relative">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className={`min-h-[48px] px-4 rounded-full text-sm font-bold inline-flex items-center gap-2 transition-colors ${pillStyle}`}
      >
        <span className={`w-2.5 h-2.5 rounded-full shrink-0 ${dotStyle}`} />
        <span className="hidden sm:inline">{label}</span>
      </button>

      {open && (
        <div className="absolute right-0 mt-2 w-80 bg-card border border-warm-border rounded-2xl p-5 shadow-soft-hover z-50 space-y-3 text-sm">
          <div className="flex items-center justify-between">
            <span className="font-bold text-ink text-base">{label}</span>
            <button
              type="button"
              onClick={refresh}
              disabled={loading}
              className="min-h-[38px] px-3 rounded-xl bg-hero border border-hero-border text-ink font-bold inline-flex items-center gap-1.5 hover:bg-sunny transition-colors"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
              <span>{t("health.refresh")}</span>
            </button>
          </div>

          {health && (
            <div className="space-y-2 pt-2 border-t border-warm-border/70">
              <div className="flex justify-between">
                <span className="text-ink-muted">{t("health.ram")}</span>
                <span className="font-bold text-ink">
                  {(health.ram_available_mb / 1024).toFixed(1)} / {(health.ram_total_mb / 1024).toFixed(1)} GB
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-ink-muted">{t("health.disk")}</span>
                <span className="font-bold text-ink">
                  {(health.disk_free_mb / 1024).toFixed(1)} GB
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-ink-muted">{t("health.ffmpeg")}</span>
                <span className={`font-bold ${health.ffmpeg_ready ? "text-sage-text" : "text-coral-text"}`}>
                  {health.ffmpeg_ready ? t("health.readyLabel") : t("health.missingLabel")}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-ink-muted">{t("health.aiEngine")}</span>
                <span className="font-bold text-ink">
                  {health.ollama_running
                    ? health.ollama_model_ready
                      ? t("health.ollamaReady")
                      : t("health.modelMissing")
                    : health.llm_runtime_ready && health.llm_model_ready
                    ? t("health.managedReady")
                    : health.llm_on_demand_supported
                    ? t("health.downloadsOnFirstUse")
                    : t("health.stoppedLabel")}
                </span>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
