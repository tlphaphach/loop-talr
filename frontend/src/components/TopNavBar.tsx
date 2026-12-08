import { ArrowLeft, CheckCircle2, Loader2 } from "lucide-react";
import { useI18n } from "../i18n/I18nContext";
import { HealthPill } from "./HealthPill";

interface Props {
  mode: "dashboard" | "wizard";
  projectTitle?: string;
  saving?: boolean;
  onGoDashboard?: () => void;
  onNewProject?: () => void;
}

export function TopNavBar({ mode, projectTitle, saving, onGoDashboard, onNewProject }: Props) {
  const { lang, setLang, t } = useI18n();

  return (
    <header className="sticky top-0 z-30 w-full bg-card border-b border-warm-border">
      <div className="max-w-7xl mx-auto px-4 sm:px-8 py-4 flex items-center justify-between gap-4">
        {/* Left: 40x40px cosmic-navy squircle logo + bold LoopTalr wordmark */}
        <div className="flex items-center gap-3 sm:gap-4 shrink-0">
          <button
            type="button"
            onClick={onGoDashboard}
            className="flex items-center gap-3 rounded-xl p-0.5 group text-left"
          >
            <div className="w-10 h-10 rounded-xl bg-logo-dark overflow-hidden flex items-center justify-center shadow-sm shrink-0 transition-transform duration-200 group-hover:scale-105">
              <img
                src="/logo.png"
                alt="LoopTalr"
                className="w-full h-full object-cover"
              />
            </div>
            <span className="text-[26px] leading-tight font-bold tracking-tight text-ink">
              LoopTalr
            </span>
          </button>

          {mode === "wizard" && onGoDashboard && (
            <>
              <div className="hidden sm:block h-6 w-px bg-warm-border" />
              <button
                type="button"
                onClick={onGoDashboard}
                className="min-h-[48px] px-4 rounded-xl bg-card hover:bg-hero border border-warm-border text-ink text-base font-bold inline-flex items-center gap-2 transition-colors shrink-0"
              >
                <ArrowLeft className="w-4 h-4 text-ink-muted" />
                <span>{t("app.projectsButton")}</span>
              </button>
            </>
          )}
        </div>

        {/* Center: Active project title + Auto-saved badge */}
        {mode === "wizard" && projectTitle !== undefined && (
          <div className="hidden lg:flex flex-1 justify-center items-center gap-3 min-w-0 px-2">
            <span className="text-lg font-bold text-ink truncate max-w-[260px]">{projectTitle}</span>
            <span className="inline-flex items-center gap-1.5 px-3.5 py-1 rounded-full bg-periwinkle-bg text-periwinkle-text text-xs font-bold shrink-0">
              {saving ? (
                <>
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  <span>{t("app.saving")}</span>
                </>
              ) : (
                <>
                  <CheckCircle2 className="w-3.5 h-3.5" />
                  <span>{t("app.autoSaved")} ✓</span>
                </>
              )}
            </span>
          </div>
        )}

        {/* Right: VI | EN toggle, HealthPill, + New Project */}
        <div className="flex items-center gap-3 sm:gap-4 shrink-0">
          <div
            role="group"
            aria-label="Language toggle"
            className="inline-flex items-center rounded-full bg-card border border-warm-border p-1"
          >
            <button
              type="button"
              onClick={() => setLang("vi")}
              className={`min-h-[38px] px-3.5 rounded-full text-sm font-bold transition-colors ${
                lang === "vi" ? "bg-sunny text-ink" : "text-ink-muted hover:text-ink"
              }`}
            >
              VI
            </button>
            <button
              type="button"
              onClick={() => setLang("en")}
              className={`min-h-[38px] px-3.5 rounded-full text-sm font-bold transition-colors ${
                lang === "en" ? "bg-sunny text-ink" : "text-ink-muted hover:text-ink"
              }`}
            >
              EN
            </button>
          </div>

          <HealthPill />

          {mode === "dashboard" && onNewProject && (
            <button
              type="button"
              onClick={onNewProject}
              className="min-h-[48px] px-6 rounded-xl bg-sunny hover:bg-sunny-hover text-ink text-base font-bold inline-flex items-center justify-center shadow-sm active:scale-[0.98] transition-all"
            >
              {t("app.newProject")}
            </button>
          )}
        </div>
      </div>
    </header>
  );
}
