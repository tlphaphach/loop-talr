import { useState } from "react";
import { AlertTriangle, Check, Copy, X } from "lucide-react";
import { ApiError } from "../api/client";
import { useI18n } from "../i18n/I18nContext";

interface Props {
  error: ApiError | string | null;
  onDismiss?: () => void;
}

export function ErrorBanner({ error, onDismiss }: Props) {
  const { lang, t } = useI18n();
  const [copied, setCopied] = useState(false);

  if (!error) return null;

  const isApi = error instanceof ApiError;
  const message = isApi ? (lang === "vi" ? error.message_vi : error.message_en) : error;
  const suggestion = isApi ? (lang === "vi" ? error.suggestion_vi : error.suggestion_en) : "";
  const traceId = isApi ? error.trace_id : "-";

  const handleCopy = () => {
    if (traceId && traceId !== "-") {
      navigator.clipboard?.writeText(traceId);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    }
  };

  return (
    <div
      role="alert"
      className="rounded-2xl bg-coral-bg border border-coral/40 p-5 shadow-soft flex flex-col sm:flex-row sm:items-start justify-between gap-4"
    >
      <div className="flex items-start gap-3.5">
        <div className="w-10 h-10 rounded-xl bg-coral/15 text-coral-text flex items-center justify-center shrink-0 mt-0.5">
          <AlertTriangle className="w-5 h-5" />
        </div>
        <div className="space-y-1">
          <p className="font-bold text-ink text-base">{message}</p>
          {suggestion && <p className="text-sm text-ink-muted">{suggestion}</p>}
          {traceId !== "-" && (
            <p className="text-xs text-ink-muted font-mono pt-1">
              {t("errors.diagnosticId")}: {traceId}
            </p>
          )}
        </div>
      </div>

      <div className="flex items-center gap-2 shrink-0">
        {traceId !== "-" && (
          <button
            type="button"
            onClick={handleCopy}
            className="min-h-[48px] px-4 rounded-xl bg-card border border-warm-border text-sm font-semibold text-ink hover:bg-card-warm inline-flex items-center gap-2 transition-colors"
          >
            {copied ? <Check className="w-4 h-4 text-periwinkle" /> : <Copy className="w-4 h-4" />}
            <span>{copied ? t("errors.copied") : t("errors.copyId")}</span>
          </button>
        )}
        {onDismiss && (
          <button
            type="button"
            onClick={onDismiss}
            aria-label={t("errors.dismiss")}
            className="min-h-[48px] min-w-[48px] rounded-xl bg-card border border-warm-border text-ink-muted hover:text-ink inline-flex items-center justify-center transition-colors"
          >
            <X className="w-5 h-5" />
          </button>
        )}
      </div>
    </div>
  );
}
