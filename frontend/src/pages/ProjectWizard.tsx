import { useEffect, useState } from "react";
import { Check, Edit3 } from "lucide-react";
import { ApiError } from "../api/client";
import { Stepper } from "../components/Stepper";
import { useI18n } from "../i18n/I18nContext";
import type { Project, ProjectUpdatePayload } from "../types";
import { StoryStep } from "./StoryStep";
import { NarratorStep } from "./NarratorStep";
import { BackgroundStep } from "./BackgroundStep";
import { RenderStep } from "./RenderStep";
import { ReportPage } from "./ReportPage";

interface Props {
  project: Project;
  onUpdateProject: (payload: ProjectUpdatePayload) => Promise<void>;
  onProjectSynced: (project: Project) => void;
  onError: (err: ApiError | string | null) => void;
  onGoDashboard: () => void;
  onCreateProject: () => void;
}

export function ProjectWizard({
  project,
  onUpdateProject,
  onProjectSynced,
  onError,
  onGoDashboard,
  onCreateProject,
}: Props) {
  const { t } = useI18n();
  const [editingTitle, setEditingTitle] = useState(false);
  const [titleDraft, setTitleDraft] = useState(project.title);
  const [activeRenderJobId, setActiveRenderJobId] = useState<string | null>(null);

  useEffect(() => {
    setTitleDraft(project.title);
    setEditingTitle(false);
    setActiveRenderJobId(null);
  }, [project.id]);

  const step = Math.max(1, Math.min(5, project.current_step));

  const goToStep = async (nextStep: number) => {
    const clamped = Math.max(1, Math.min(5, nextStep));
    if (clamped !== project.current_step) {
      await onUpdateProject({
        current_step: clamped,
        status: project.status === "draft" ? "in_progress" : project.status,
      });
    }
  };

  const commitTitle = async () => {
    const trimmed = titleDraft.trim();
    if (trimmed && trimmed !== project.title) {
      await onUpdateProject({ title: trimmed });
    }
    setEditingTitle(false);
  };

  return (
    <div className="space-y-6">
      {/* Unified Project Title + Word Count + Zero-Scroll 5-Stage Stepper */}
      <div className="bg-card border border-warm-border rounded-2xl px-5 py-3.5 shadow-soft flex flex-col xl:flex-row xl:items-center justify-between gap-4">
        {editingTitle ? (
          <div className="flex items-center gap-2 flex-1 min-w-[240px]">
            <input
              type="text"
              value={titleDraft}
              onChange={(e) => setTitleDraft(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") commitTitle();
                if (e.key === "Escape") {
                  setTitleDraft(project.title);
                  setEditingTitle(false);
                }
              }}
              autoFocus
              className="flex-1 min-h-[44px] px-3.5 rounded-xl bg-hero border border-hero-border text-lg font-bold text-ink"
            />
            <button
              type="button"
              onClick={commitTitle}
              className="min-h-[44px] px-4 rounded-xl bg-sunny hover:bg-sunny-hover text-ink text-sm font-bold inline-flex items-center gap-1.5"
            >
              <Check className="w-4 h-4" />
              <span>{t("dashboard.saveName")}</span>
            </button>
          </div>
        ) : (
          <div className="flex items-center gap-2.5 min-w-0">
            <h1 className="text-xl font-bold text-ink truncate">{project.title}</h1>
            <button
              type="button"
              onClick={() => {
                setTitleDraft(project.title);
                setEditingTitle(true);
              }}
              aria-label={t("dashboard.rename")}
              className="min-h-[36px] min-w-[36px] rounded-xl text-ink-muted hover:text-ink hover:bg-hero inline-flex items-center justify-center transition-colors shrink-0"
            >
              <Edit3 className="w-4 h-4" />
            </button>
            <span className="px-3 py-1 rounded-full bg-periwinkle-bg text-periwinkle-text text-xs font-bold whitespace-nowrap shrink-0">
              {project.word_count.toLocaleString()} {t("dashboard.wordsUnit")}
            </span>
          </div>
        )}

        <Stepper currentStep={step} onSelectStep={goToStep} />
      </div>

      {/* Focused Stage Content */}
      {step === 1 ? (
        <StoryStep
          project={project}
          onUpdateProject={onUpdateProject}
          onProjectSynced={onProjectSynced}
          onError={onError}
          onNextStep={() => goToStep(2)}
        />
      ) : step === 2 ? (
        <NarratorStep
          project={project}
          onUpdateProject={onUpdateProject}
          onProjectSynced={onProjectSynced}
          onError={onError}
          onPrevStep={() => goToStep(1)}
          onNextStep={() => goToStep(3)}
        />
      ) : step === 3 ? (
        <BackgroundStep
          project={project}
          onUpdateProject={onUpdateProject}
          onProjectSynced={onProjectSynced}
          onError={onError}
          onPrevStep={() => goToStep(2)}
          onRenderStarted={(jobId) => {
            setActiveRenderJobId(jobId);
            void goToStep(4);
          }}
        />
      ) : step === 4 ? (
        <RenderStep
          project={project}
          activeJobId={activeRenderJobId}
          onSetActiveJobId={setActiveRenderJobId}
          onProjectSynced={onProjectSynced}
          onError={onError}
          onPrevStep={() => goToStep(3)}
          onNextStep={() => goToStep(5)}
        />
      ) : (
        <ReportPage
          project={project}
          onError={onError}
          onPrevStep={() => goToStep(4)}
          onReworkStep={(target) => void goToStep(target)}
          onGoDashboard={onGoDashboard}
          onCreateProject={onCreateProject}
        />
      )}
    </div>
  );
}
