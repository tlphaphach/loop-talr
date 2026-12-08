import { useState } from "react";
import { Check, ChevronDown, ChevronUp, Copy, Terminal } from "lucide-react";
import { useI18n } from "../i18n/I18nContext";

interface Props {
  traceId: string;
  lines: string[];
  defaultOpen?: boolean;
}

/**
 * Collapsible Layer 3 "Under the Hood" technical log drawer.
 * Collapsed by default to keep the primary UI clutter-free (NFR-2).
 */
export function ProgressDrawer({ traceId, lines, defaultOpen = false }: Props) {
  const { t } = useI18n();
  const [open, setOpen] = useState(defaultOpen);
  const [copied, setCopied] = useState(false);

  const handleCopy = async (e: React.MouseEvent) => {
    e.stopPropagation();
    try {
      await navigator.clipboard.writeText(traceId || "-");
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      // ignore clipboard errors in headless environments
    }
  };

  return (
    <div className="rounded-2xl bg-logo-dark text-canvas border border-ink-secondary shadow-soft overflow-hidden">
      <div
        role="button"
        tabIndex={0}
        onClick={() => setOpen((prev) => !prev)}
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            setOpen((prev) => !prev);
          }
        }}
        className="w-full px-5 py-3.5 flex flex-wrap items-center justify-between gap-3 cursor-pointer select-none hover:bg-ink-secondary/40 transition-colors"
      >
        <div className="flex items-center gap-2.5 text-sm sm:text-base font-bold">
          {open ? <ChevronUp className="w-4 h-4 text-sunny" /> : <ChevronDown className="w-4 h-4 text-sunny" />}
          <Terminal className="w-4 h-4 text-sunny" />
          <span>{t("render.underTheHood")}</span>
        </div>

        <button
          type="button"
          onClick={handleCopy}
          className="min-h-[38px] px-3.5 rounded-xl bg-sunny hover:bg-sunny-hover text-ink text-xs sm:text-sm font-bold inline-flex items-center gap-1.5 transition-colors"
        >
          {copied ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
          <span>{copied ? t("render.copied") : t("render.copyDiagnosticId")}</span>
        </button>
      </div>

      {open && (
        <div className="px-5 pb-4 pt-2 border-t border-ink-secondary/60 font-mono text-xs sm:text-sm space-y-1.5 max-h-60 overflow-y-auto">
          <div className="text-sunny-soft">$ trace_id: {traceId || "-"}</div>
          {lines.map((line, idx) => (
            <div key={idx} className="text-canvas/85 break-all">
              $ {line}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
