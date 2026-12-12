import { Check, ChevronRight } from "lucide-react";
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
    <nav aria-label="Workflow steps" className="w-full xl:w-auto">
      <ol className="flex flex-wrap sm:flex-nowrap items-center gap-1 sm:gap-1.5">
        {STEP_KEYS.map((step, index) => {
          const isActive = step.num === currentStep;
          const isCompleted = step.num < currentStep;

          return (
            <li key={step.num} className="flex items-center flex-1 sm:flex-initial min-w-0">
              <button
                type="button"
                aria-current={isActive ? "step" : undefined}
                onClick={() => onSelectStep(step.num)}
                className={`w-full sm:w-auto min-h-[42px] px-2.5 lg:px-3.5 py-2 rounded-full text-xs sm:text-sm font-bold flex items-center justify-center gap-1.5 transition-all whitespace-nowrap ${
                  isActive
                    ? "bg-sunny text-ink shadow-sm"
                    : isCompleted
                    ? "bg-sage-bg text-sage-text border border-sage-border hover:brightness-95"
                    : "bg-canvas border border-warm-border text-ink-muted hover:bg-hero/60 hover:text-ink"
                }`}
              >
                <span
                  className={`w-5 h-5 rounded-full text-xs font-bold flex items-center justify-center shrink-0 ${
                    isActive
                      ? "bg-ink text-sunny"
                      : isCompleted
                      ? "bg-sage text-white"
                      : "bg-card border border-warm-border text-ink-muted"
                  }`}
                >
                  {isCompleted ? <Check className="w-3 h-3 stroke-[3]" /> : step.num}
                </span>
                <span>{t(step.key)}</span>
              </button>

              {index < STEP_KEYS.length - 1 && (
                <ChevronRight className="hidden sm:block w-4 h-4 text-warm-border shrink-0 mx-0.5" />
              )}
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
