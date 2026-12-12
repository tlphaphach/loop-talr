import { useMemo, useState } from "react";
import { BookOpen, Check, Edit3, Plus, Search, Trash2, X } from "lucide-react";
import { useI18n } from "../i18n/I18nContext";
import type { Project, ProjectStatus } from "../types";

interface Props {
  projects: Project[];
  loading: boolean;
  onCreateProject: () => void;
  onOpenProject: (project: Project) => void;
  onRenameProject: (projectId: string, newTitle: string) => Promise<void>;
  onDeleteProject: (projectId: string) => Promise<void>;
}

const STEP_LABELS = ["steps.story", "steps.narrator", "steps.background", "steps.render", "steps.report"];

export function ProjectsDashboard({
  projects,
  loading,
  onCreateProject,
  onOpenProject,
  onRenameProject,
  onDeleteProject,
}: Props) {
  const { lang, t } = useI18n();
  const [editingId, setEditingId] = useState<string | null>(null);
  const [draftTitle, setDraftTitle] = useState("");
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState<"all" | ProjectStatus>("all");

  const filteredProjects = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return projects.filter((p) => {
      if (statusFilter !== "all" && p.status !== statusFilter) return false;
      if (q && !p.title.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [projects, searchQuery, statusFilter]);

  const formatDate = (iso: string) => {
    try {
      return new Intl.DateTimeFormat(lang === "vi" ? "vi-VN" : "en-US", {
        dateStyle: "medium",
        timeStyle: "short",
      }).format(new Date(iso));
    } catch {
      return iso;
    }
  };

  const statusBadge = (status: Project["status"]) => {
    if (status === "completed") {
      return (
        <span className="inline-flex items-center px-3 py-1 rounded-full bg-sage-bg border border-sage-border text-sage-text text-xs font-bold">
          {t("dashboard.statusCompleted")}
        </span>
      );
    }
    if (status === "in_progress") {
      return (
        <span className="inline-flex items-center px-3 py-1 rounded-full bg-hero text-ink border border-sunny-hover text-xs font-bold">
          {t("dashboard.statusInProgress")}
        </span>
      );
    }
    return (
      <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-coral-bg text-coral-text text-xs font-bold">
        <span className="w-2 h-2 rounded-full bg-coral" />
        <span>{t("dashboard.statusDraft")}</span>
      </span>
    );
  };

  const startEdit = (p: Project) => {
    setEditingId(p.id);
    setDraftTitle(p.title);
    setConfirmDeleteId(null);
  };

  const saveEdit = async (projectId: string) => {
    const trimmed = draftTitle.trim();
    if (trimmed) {
      await onRenameProject(projectId, trimmed);
    }
    setEditingId(null);
  };

  return (
    <div className="space-y-8">
      {/* Hero Banner matching DESIGN.md & 01-projects-dashboard.png */}
      <section className="relative overflow-hidden rounded-3xl bg-hero border border-hero-border p-6 sm:p-8 flex items-center justify-between gap-6">
        <div className="flex flex-col sm:flex-row items-center gap-6 text-center sm:text-left relative z-10">
          <div className="w-[72px] h-[72px] shrink-0 rounded-2xl bg-logo-dark overflow-hidden flex items-center justify-center shadow-md">
            <img
              src="/logo.png"
              alt="LoopTalr mascot"
              className="w-full h-full object-cover"
            />
          </div>
          <div className="space-y-1">
            <h1 className="text-[28px] leading-tight font-bold tracking-tight text-ink">
              {t("dashboard.welcomeTitle")}
            </h1>
            <p className="text-base text-ink-muted max-w-2xl">{t("dashboard.welcomeSubtitle")}</p>
          </div>
        </div>

        {/* Subtle 4-point sparkle accent */}
        <div aria-hidden="true" className="hidden md:flex items-center relative z-10 opacity-90 shrink-0 pr-2">
          <svg fill="none" height="30" viewBox="0 0 28 28" width="30">
            <path
              d="M14 0L16.8 11.2L28 14L16.8 16.8L14 28L11.2 16.8L0 14L11.2 11.2L14 0Z"
              fill="#FFD820"
            />
          </svg>
        </div>
      </section>

      {/* Search & Status Filter Toolbar */}
      {!loading && projects.length > 0 && (
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div className="relative w-full sm:max-w-xs">
            <Search className="w-4 h-4 text-ink-muted pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2" />
            <input
              type="search"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder={t("dashboard.searchPlaceholder")}
              className="w-full min-h-[44px] pl-10 pr-4 rounded-xl bg-card border border-warm-border text-sm font-medium text-ink placeholder:text-ink-muted"
            />
          </div>

          <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Filter projects">
            {(
              [
                { id: "all", label: t("dashboard.filterAll") },
                { id: "in_progress", label: t("dashboard.statusInProgress") },
                { id: "completed", label: t("dashboard.statusCompleted") },
                { id: "draft", label: t("dashboard.statusDraft") },
              ] as const
            ).map((opt) => {
              const active = statusFilter === opt.id;
              return (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => setStatusFilter(opt.id)}
                  className={`min-h-[38px] px-4 rounded-full text-xs sm:text-sm font-bold transition-colors ${
                    active
                      ? "bg-ink text-card shadow-sm"
                      : "bg-card border border-warm-border text-ink-muted hover:text-ink hover:bg-hero/60"
                  }`}
                >
                  {opt.label}
                </button>
              );
            })}
          </div>
        </div>
      )}

      {/* Projects Grid or Empty State */}
      {loading ? (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
          {[1, 2, 3].map((n) => (
            <div
              key={n}
              className="h-64 rounded-2xl bg-card border border-warm-border p-6 animate-pulse"
            />
          ))}
        </div>
      ) : projects.length === 0 ? (
        <section className="rounded-2xl bg-card border border-warm-border p-12 text-center shadow-soft space-y-5">
          <div className="w-16 h-16 rounded-2xl bg-hero border border-hero-border mx-auto flex items-center justify-center text-ink">
            <BookOpen className="w-8 h-8" />
          </div>
          <div className="space-y-2">
            <h2 className="text-2xl font-bold text-ink">{t("dashboard.emptyTitle")}</h2>
            <p className="text-base text-ink-muted max-w-md mx-auto">{t("dashboard.emptySubtitle")}</p>
          </div>
          <button
            type="button"
            onClick={onCreateProject}
            className="min-h-[48px] px-6 rounded-xl bg-sunny hover:bg-sunny-hover text-ink text-base font-bold inline-flex items-center gap-2 shadow-sm transition-all"
          >
            <Plus className="w-5 h-5" />
            <span>{t("dashboard.createFirst").replace(/^\+\s*/, "")}</span>
          </button>
        </section>
      ) : filteredProjects.length === 0 ? (
        <section className="rounded-2xl bg-card border border-warm-border p-10 text-center shadow-soft space-y-4">
          <p className="text-lg font-bold text-ink">{t("dashboard.noMatches")}</p>
          <button
            type="button"
            onClick={() => {
              setSearchQuery("");
              setStatusFilter("all");
            }}
            className="min-h-[44px] px-5 rounded-xl bg-sunny hover:bg-sunny-hover text-ink text-sm font-bold inline-flex items-center justify-center transition-colors"
          >
            {t("dashboard.clearFilters")}
          </button>
        </section>
      ) : (
        <section aria-label={t("dashboard.welcomeTitle")}>
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
            {filteredProjects.map((p) => {
              const stepKey = STEP_LABELS[Math.max(0, Math.min(4, p.current_step - 1))];
              const isEditing = editingId === p.id;
              const isConfirmingDelete = confirmDeleteId === p.id;
              const isCompleted = p.status === "completed";

              return (
                <article
                  key={p.id}
                  onClick={() => {
                    if (!isEditing && !isConfirmingDelete) {
                      onOpenProject(p);
                    }
                  }}
                  className={`bg-card rounded-2xl border border-warm-border p-6 shadow-soft hover:-translate-y-0.5 hover:shadow-soft-hover flex flex-col justify-between gap-6 transition-all duration-200 ${
                    !isEditing && !isConfirmingDelete ? "cursor-pointer" : ""
                  }`}
                >
                  <div className="space-y-4">
                    <div className="flex items-center justify-between gap-2">
                      {statusBadge(p.status)}
                      <div className="flex items-center gap-1" onClick={(e) => e.stopPropagation()}>
                        <button
                          type="button"
                          onClick={() => startEdit(p)}
                          title={t("dashboard.rename")}
                          aria-label={t("dashboard.rename")}
                          className="min-h-[38px] min-w-[38px] rounded-xl text-ink-muted hover:text-ink hover:bg-hero inline-flex items-center justify-center transition-colors"
                        >
                          <Edit3 className="w-4 h-4" />
                        </button>
                        <button
                          type="button"
                          onClick={() =>
                            setConfirmDeleteId(isConfirmingDelete ? null : p.id)
                          }
                          title={t("dashboard.delete")}
                          aria-label={t("dashboard.delete")}
                          className="min-h-[38px] min-w-[38px] rounded-xl text-ink-muted hover:text-coral-text hover:bg-coral-bg inline-flex items-center justify-center transition-colors"
                        >
                          <Trash2 className="w-4 h-4" />
                        </button>
                      </div>
                    </div>

                    {isEditing ? (
                      <div className="flex items-center gap-2" onClick={(e) => e.stopPropagation()}>
                        <input
                          type="text"
                          value={draftTitle}
                          onChange={(e) => setDraftTitle(e.target.value)}
                          onKeyDown={(e) => {
                            if (e.key === "Enter") saveEdit(p.id);
                            if (e.key === "Escape") setEditingId(null);
                          }}
                          autoFocus
                          className="flex-1 min-w-0 min-h-[44px] px-3 rounded-xl bg-hero border border-hero-border text-base font-bold text-ink"
                        />
                        <button
                          type="button"
                          onClick={() => saveEdit(p.id)}
                          className="min-h-[44px] min-w-[44px] rounded-xl bg-sunny text-ink inline-flex items-center justify-center"
                          aria-label={t("dashboard.saveName")}
                        >
                          <Check className="w-4 h-4" />
                        </button>
                        <button
                          type="button"
                          onClick={() => setEditingId(null)}
                          className="min-h-[44px] min-w-[44px] rounded-xl bg-card border border-warm-border text-ink-muted inline-flex items-center justify-center"
                          aria-label={t("dashboard.cancel")}
                        >
                          <X className="w-4 h-4" />
                        </button>
                      </div>
                    ) : (
                      <h2 className="text-xl leading-snug font-bold text-ink line-clamp-2">
                        {p.title}
                      </h2>
                    )}

                    <div className="space-y-2 pt-2 border-t border-warm-border/60 text-sm">
                      <div className="flex justify-between gap-2">
                        <span className="text-ink-muted">{t("dashboard.wordCount")}</span>
                        <span className="font-bold text-ink">
                          {p.word_count.toLocaleString()} {t("dashboard.wordsUnit")}
                        </span>
                      </div>
                      <div className="flex justify-between gap-2">
                        <span className="text-ink-muted">{t("dashboard.lastStep")}</span>
                        <span className="font-bold text-ink">
                          {p.current_step}. {t(stepKey)}
                        </span>
                      </div>
                      <div className="flex justify-between gap-2 text-xs pt-0.5">
                        <span className="text-ink-muted">{t("dashboard.updatedAt")}</span>
                        <span className="text-ink-muted">{formatDate(p.updated_at)}</span>
                      </div>
                    </div>
                  </div>

                  {isConfirmingDelete ? (
                    <div
                      onClick={(e) => e.stopPropagation()}
                      className="rounded-xl bg-coral-bg border border-coral/40 p-3.5 space-y-2.5"
                    >
                      <p className="text-sm font-bold text-ink">{t("dashboard.confirmDelete")}</p>
                      <p className="text-xs text-ink-muted">{t("dashboard.confirmDeleteDesc")}</p>
                      <div className="flex items-center gap-2">
                        <button
                          type="button"
                          onClick={() => onDeleteProject(p.id)}
                          className="flex-1 min-h-[44px] px-3 rounded-xl bg-coral text-white text-sm font-bold hover:opacity-90 transition-opacity"
                        >
                          {t("dashboard.delete")}
                        </button>
                        <button
                          type="button"
                          onClick={() => setConfirmDeleteId(null)}
                          className="flex-1 min-h-[44px] px-3 rounded-xl bg-card border border-warm-border text-ink text-sm font-bold"
                        >
                          {t("dashboard.cancel")}
                        </button>
                      </div>
                    </div>
                  ) : (
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        onOpenProject(p);
                      }}
                      className={`w-full min-h-[46px] px-4 rounded-xl text-base font-bold inline-flex items-center justify-center active:scale-[0.98] transition-all ${
                        isCompleted
                          ? "bg-card border border-warm-border text-ink hover:bg-hero/60"
                          : "bg-sunny hover:bg-sunny-hover text-ink"
                      }`}
                    >
                      {isCompleted ? t("dashboard.viewReport") : t("dashboard.resume")}
                    </button>
                  )}
                </article>
              );
            })}
          </div>
        </section>
      )}
    </div>
  );
}
