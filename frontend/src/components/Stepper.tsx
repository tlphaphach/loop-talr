import { ChevronRight } from "lucide-react";
import { useI18n } from "../i18n/I18nContext";

interface Props {
  currentStep: number;
  onSelectStep: (step: number) => void;
}

const STEP_KEYS = [
  { num: 1, key: "steps.story" },
  { num: 2, key: "steps.narrator" },
  { num: 3, key: "steps.background" },
  { num: 4, key: "steps.render" },
  { num: 5, key: "steps.report" },
];

export function Stepper({ currentStep, onSelectStep }: Props) {
  const { t } = useI18n();

  return (
    <nav
      aria-label="Workflow steps"
      className="w-full bg-card rounded-2xl border border-warm-border p-3 shadow-soft"
    >
      <ol className="flex items-center justify-between gap-2 overflow-x-auto">
        {STEP_KEYS.map((step, index) => {
          const isActive = step.num === currentStep;
          const isCompleted = step.num < currentStep;

          return (
            <li key={step.num} className="flex items-center flex-1 min-w-fit">
              <button
                type="button"
                aria-current={isActive ? "step" : undefined}
                onClick={() => onSelectStep(step.num)}
                className={`w-full min-h-[48px] px-4 py-2.5 rounded-xl text-base font-bold flex items-center justify-center gap-2.5 transition-all ${
                  isActive
                    ? "bg-sunny text-ink shadow-sm"
                    : isCompleted
                    ? "bg-hero text-ink hover:bg-sunny-soft/60"
                    : "text-ink-muted hover:bg-hero/50 hover:text-ink"
                }`}
              >
                <span
                  className={`w-7 h-7 rounded-full text-sm font-bold flex items-center justify-center shrink-0 ${
                    isActive
                      ? "bg-ink text-sunny"
                      : isCompleted
                      ? "bg-periwinkle text-white"
                      : "bg-card border border-warm-border text-ink-muted"
                  }`}
                >
                  {step.num}
                </span>
                <span className="whitespace-nowrap">{t(step.key)}</span>
              </button>

              {index < STEP_KEYS.length - 1 && (
                <ChevronRight className="w-5 h-5 text-warm-border shrink-0 mx-1" />
              )}
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
