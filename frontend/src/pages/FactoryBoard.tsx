import { Columns3, FileSpreadsheet, Play, Plus, RotateCcw, Search, Table2 } from "lucide-react";
import { useMemo, useState } from "react";
import { enqueueEpisode, retryEpisode } from "../api/client";
import { useI18n } from "../i18n/I18nContext";
import type { Episode } from "../types";

interface Props {
  episodes: Episode[];
  search: string;
  onSearchChange: (val: string) => void;
  onOpenEpisode: (ep: Episode) => void;
  onOpenIntake: (mode: "single" | "csv" | "series") => void;
  onRefresh: () => void;
}

interface ColumnDef {
  id: string;
  titleKey: string;
  accent: string;
  match: (ep: Episode) => boolean;
}

export function FactoryBoard({
  episodes,
  search,
  onSearchChange,
  onOpenEpisode,
  onOpenIntake,
  onRefresh,
}: Props) {
  const { t } = useI18n();
  const [viewMode, setViewMode] = useState<"kanban" | "table">("kanban");
  const [busyBatch, setBusyBatch] = useState(false);

  const columns: ColumnDef[] = useMemo(
    () => [
      {
        id: "backlog",
        titleKey: "factory.colBacklog",
        accent: "border-warm-border",
        match: (ep) => ep.status === "backlog" || ep.status === "cancelled",
      },
      {
        id: "story",
        titleKey: "factory.colStory",
        accent: "border-periwinkle",
        match: (ep) => (ep.status === "queued" || ep.status === "running") && ep.current_stage === "story",
      },
      {
        id: "review",
        titleKey: "factory.colReview",
        accent: "border-sunny",
        match: (ep) => ep.status === "awaiting_approval",
      },
      {
        id: "narrator",
        titleKey: "factory.colNarrator",
        accent: "border-periwinkle",
        match: (ep) => (ep.status === "queued" || ep.status === "running") && ep.current_stage === "narrator",
      },
      {
        id: "render",
        titleKey: "factory.colRender",
        accent: "border-periwinkle",
        match: (ep) =>
          (ep.status === "queued" || ep.status === "running") &&
          (ep.current_stage === "render" || ep.current_stage === "package"),
      },
      {
        id: "completed",
        titleKey: "factory.colCompleted",
        accent: "border-sage-border",
        match: (ep) => ep.status === "completed",
      },
      {
        id: "failed",
        titleKey: "factory.colFailed",
        accent: "border-coral-border",
        match: (ep) => ep.status === "failed",
      },
    ],
    [],
  );

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return episodes;
    return episodes.filter(
      (ep) =>
        ep.title.toLowerCase().includes(q) ||
        ep.prompt_text.toLowerCase().includes(q) ||
        ep.channel_name.toLowerCase().includes(q),
    );
  }, [episodes, search]);

  const backlogEpisodes = filtered.filter((ep) => ep.status === "backlog");

  const handleEnqueueAllBacklog = async () => {
    setBusyBatch(true);
    try {
      for (const ep of backlogEpisodes) {
        await enqueueEpisode(ep.id);
      }
      onRefresh();
    } finally {
      setBusyBatch(false);
    }
  };

  return (
    <div className="space-y-5">
      {/* Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-3 bg-card p-4 rounded-2xl border border-warm-border">
        <div className="relative flex-1 min-w-[240px] max-w-md">
          <Search className="w-4 h-4 text-ink-muted absolute left-3.5 top-1/2 -translate-y-1/2" />
          <input
            value={search}
            onChange={(e) => onSearchChange(e.target.value)}
            placeholder={t("factory.searchPlaceholder")}
            className="w-full min-h-[42px] pl-10 pr-4 rounded-xl bg-hero border border-warm-border text-sm text-ink focus:outline-none focus:ring-2 focus:ring-sunny"
          />
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-xl bg-hero p-1 border border-warm-border">
            <button
              type="button"
              onClick={() => setViewMode("kanban")}
              className={`px-3 py-1.5 rounded-lg text-xs font-bold inline-flex items-center gap-1.5 ${
                viewMode === "kanban" ? "bg-sunny text-ink" : "text-ink-muted"
              }`}
            >
              <Columns3 className="w-4 h-4" />
              {t("factory.kanbanView")}
            </button>
            <button
              type="button"
              onClick={() => setViewMode("table")}
              className={`px-3 py-1.5 rounded-lg text-xs font-bold inline-flex items-center gap-1.5 ${
                viewMode === "table" ? "bg-sunny text-ink" : "text-ink-muted"
              }`}
            >
              <Table2 className="w-4 h-4" />
              {t("factory.tableView")}
            </button>
          </div>

          {backlogEpisodes.length > 0 && (
            <button
              type="button"
              disabled={busyBatch}
              onClick={handleEnqueueAllBacklog}
              className="min-h-[42px] px-4 rounded-xl bg-sage-bg border border-sage-border text-sage-text text-xs font-bold inline-flex items-center gap-1.5 disabled:opacity-50"
            >
              <Play className="w-4 h-4" />
              {t("factory.enqueueAllBacklog")} ({backlogEpisodes.length})
            </button>
          )}

          <button
            type="button"
            onClick={() => onOpenIntake("csv")}
            className="min-h-[42px] px-4 rounded-xl bg-hero border border-warm-border text-ink text-xs font-bold inline-flex items-center gap-1.5 hover:bg-card"
          >
            <FileSpreadsheet className="w-4 h-4 text-periwinkle" />
            {t("factory.batchIntake")}
          </button>

          <button
            type="button"
            onClick={() => onOpenIntake("single")}
            className="min-h-[42px] px-4 rounded-xl bg-sunny hover:bg-sunny-hover text-ink text-xs font-bold inline-flex items-center gap-1.5 shadow-sm"
          >
            <Plus className="w-4 h-4" />
            {t("factory.newEpisode")}
          </button>
        </div>
      </div>

      {/* Kanban View */}
      {viewMode === "kanban" ? (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 xl:grid-cols-7 gap-3 items-start">
          {columns.map((col) => {
            const colItems = filtered.filter(col.match);
            return (
              <div
                key={col.id}
                className={`bg-card rounded-2xl border-t-4 ${col.accent} border-x border-b border-warm-border p-3 space-y-2.5 min-h-[260px]`}
              >
                <div className="flex items-center justify-between px-1">
                  <span className="text-xs font-bold uppercase tracking-wider text-ink">
                    {t(col.titleKey)}
                  </span>
                  <span className="px-2 py-0.5 rounded-full bg-hero text-xs font-bold text-ink-muted">
                    {colItems.length}
                  </span>
                </div>

                <div className="space-y-2">
                  {colItems.map((ep) => (
                    <div
                      key={ep.id}
                      onClick={() => onOpenEpisode(ep)}
                      className="p-3 rounded-xl bg-hero hover:bg-sunny/10 border border-warm-border cursor-pointer transition-colors space-y-1.5"
                    >
                      <div className="text-[11px] font-bold text-periwinkle truncate">
                        {ep.channel_name || "Personal Studio"}
                      </div>
                      <div className="text-sm font-bold text-ink line-clamp-2 leading-snug">
                        {ep.title}
                      </div>
                      <div className="flex items-center justify-between text-[11px] text-ink-muted pt-1">
                        <span>{ep.word_count.toLocaleString()}w</span>
                        {ep.status === "backlog" && (
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              enqueueEpisode(ep.id).then(onRefresh);
                            }}
                            className="px-2 py-0.5 rounded-lg bg-sunny text-ink font-bold hover:bg-sunny-hover"
                          >
                            {t("factory.enqueue")}
                          </button>
                        )}
                        {ep.status === "failed" && (
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              retryEpisode(ep.id).then(onRefresh);
                            }}
                            className="px-2 py-0.5 rounded-lg bg-coral-bg text-coral-text font-bold inline-flex items-center gap-1"
                          >
                            <RotateCcw className="w-3 h-3" />
                            {t("factory.retry")}
                          </button>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            );
          })}
        </div>
      ) : (
        /* Table View */
        <div className="bg-card rounded-2xl border border-warm-border overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="bg-hero border-b border-warm-border text-xs uppercase text-ink-muted">
              <tr>
                <th className="px-4 py-3">{t("factory.colEpisode")}</th>
                <th className="px-4 py-3">{t("factory.colChannel")}</th>
                <th className="px-4 py-3">{t("factory.colStage")}</th>
                <th className="px-4 py-3">{t("factory.colStatus")}</th>
                <th className="px-4 py-3">{t("factory.colWords")}</th>
                <th className="px-4 py-3 text-right">{t("factory.colAction")}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-warm-border">
              {filtered.map((ep) => (
                <tr
                  key={ep.id}
                  onClick={() => onOpenEpisode(ep)}
                  className="hover:bg-hero/60 cursor-pointer"
                >
                  <td className="px-4 py-3 font-bold text-ink">{ep.title}</td>
                  <td className="px-4 py-3 text-ink-muted">{ep.channel_name}</td>
                  <td className="px-4 py-3 text-xs font-bold">{t(`factory.stage_${ep.current_stage}`)}</td>
                  <td className="px-4 py-3 text-xs font-bold">{t(`factory.status_${ep.status}`)}</td>
                  <td className="px-4 py-3 text-ink-muted">{ep.word_count.toLocaleString()}</td>
                  <td className="px-4 py-3 text-right">
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        enqueueEpisode(ep.id).then(onRefresh);
                      }}
                      className="px-3 py-1 rounded-lg bg-sunny text-ink text-xs font-bold"
                    >
                      {t("factory.enqueue")}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
