import { useCallback, useEffect, useState } from "react";
import {
  ApiError,
  createProject,
  deleteProject,
  getProject,
  listProjects,
  updateProject,
} from "./api/client";
import { ErrorBanner } from "./components/ErrorBanner";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { TopNavBar } from "./components/TopNavBar";
import { I18nProvider, useI18n } from "./i18n/I18nContext";
import { ProjectsDashboard } from "./pages/ProjectsDashboard";
import { ProjectWizard } from "./pages/ProjectWizard";
import type { Project, ProjectUpdatePayload } from "./types";

const ACTIVE_PROJECT_KEY = "looptalr_active_project_id";

function AppShell() {
  const { t } = useI18n();
  const [projects, setProjects] = useState<Project[]>([]);
  const [activeProject, setActiveProject] = useState<Project | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<ApiError | string | null>(null);

  const loadDashboard = useCallback(async (tryResume: boolean) => {
    setLoading(true);
    try {
      const items = await listProjects();
      setProjects(items);
      if (tryResume) {
        const savedId = localStorage.getItem(ACTIVE_PROJECT_KEY);
        if (savedId) {
          const match = items.find((p) => p.id === savedId);
          if (match) {
            const full = await getProject(match.id);
            setActiveProject(full);
          } else {
            localStorage.removeItem(ACTIVE_PROJECT_KEY);
          }
        }
      }
    } catch (err) {
      setError(err instanceof ApiError ? err : String(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadDashboard(true);
  }, [loadDashboard]);

  const handleCreateProject = async () => {
    setError(null);
    try {
      const created = await createProject(t("app.untitledStory"), "ai");
      localStorage.setItem(ACTIVE_PROJECT_KEY, created.id);
      setProjects((prev) => [created, ...prev]);
      setActiveProject(created);
    } catch (err) {
      setError(err instanceof ApiError ? err : String(err));
    }
  };

  const handleOpenProject = async (project: Project) => {
    setError(null);
    try {
      let full = await getProject(project.id);
      if (full.status === "completed" && full.current_step < 5) {
        full = await updateProject(full.id, { current_step: 5 });
      }
      localStorage.setItem(ACTIVE_PROJECT_KEY, full.id);
      setActiveProject(full);
    } catch (err) {
      setError(err instanceof ApiError ? err : String(err));
    }
  };

  const handleGoDashboard = async () => {
    localStorage.removeItem(ACTIVE_PROJECT_KEY);
    setActiveProject(null);
    await loadDashboard(false);
  };

  const handleUpdateActiveProject = async (payload: ProjectUpdatePayload) => {
    if (!activeProject) return;
    setSaving(true);
    setError(null);
    try {
      const updated = await updateProject(activeProject.id, payload);
      setActiveProject(updated);
      setProjects((prev) => prev.map((p) => (p.id === updated.id ? updated : p)));
    } catch (err) {
      setError(err instanceof ApiError ? err : String(err));
    } finally {
      setSaving(false);
    }
  };

  const handleProjectSynced = (updated: Project) => {
    setActiveProject(updated);
    setProjects((prev) => prev.map((p) => (p.id === updated.id ? updated : p)));
  };

  const handleRenameProject = async (projectId: string, newTitle: string) => {
    setError(null);
    try {
      const updated = await updateProject(projectId, { title: newTitle });
      setProjects((prev) => prev.map((p) => (p.id === updated.id ? updated : p)));
    } catch (err) {
      setError(err instanceof ApiError ? err : String(err));
    }
  };

  const handleDeleteProject = async (projectId: string) => {
    setError(null);
    try {
      await deleteProject(projectId);
      setProjects((prev) => prev.filter((p) => p.id !== projectId));
      if (activeProject?.id === projectId) {
        localStorage.removeItem(ACTIVE_PROJECT_KEY);
        setActiveProject(null);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err : String(err));
    }
  };

  return (
    <div className="min-h-screen bg-canvas text-ink flex flex-col">
      <TopNavBar
        mode={activeProject ? "wizard" : "dashboard"}
        projectTitle={activeProject?.title}
        saving={saving}
        onGoDashboard={handleGoDashboard}
        onNewProject={handleCreateProject}
      />

      <main className="flex-1 w-full max-w-7xl mx-auto px-4 sm:px-8 py-8 space-y-6">
        <ErrorBanner error={error} onDismiss={() => setError(null)} />

        {activeProject ? (
          <ProjectWizard
            project={activeProject}
            onUpdateProject={handleUpdateActiveProject}
            onProjectSynced={handleProjectSynced}
            onError={setError}
            onGoDashboard={handleGoDashboard}
            onCreateProject={handleCreateProject}
          />
        ) : (
          <ProjectsDashboard
            projects={projects}
            loading={loading}
            onCreateProject={handleCreateProject}
            onOpenProject={handleOpenProject}
            onRenameProject={handleRenameProject}
            onDeleteProject={handleDeleteProject}
          />
        )}
      </main>
    </div>
  );
}

export default function App() {
  return (
    <ErrorBoundary>
      <I18nProvider>
        <AppShell />
      </I18nProvider>
    </ErrorBoundary>
  );
}
