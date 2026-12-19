import { AlertTriangle, CheckCircle2, RotateCcw } from "lucide-react";
import { useEffect, useState } from "react";
import { getFactoryAnalytics, retryQueueJob } from "../api/client";
import { useI18n } from "../i18n/I18nContext";
import type { FactoryAnalytics as AnalyticsData } from "../types";

export function FactoryAnalytics() {
  const { t } = useI18n();
  const [data, setData] = useState<AnalyticsData | null>(null);
  const [loading, setLoading] = useState(true);

  const load = () => {
    setLoading(true);
    getFactoryAnalytics()
      .then(setData)
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    load();
  }, []);

  if (loading || !data) {
    return <div className="p-8 text-center text-ink-muted font-bold">{t("factory.loadingAnalytics")}</div>;
  }

  const gateLabel = (policy: string) => {
    if (policy === "full_auto") return t("factory.gateFullAuto");
    if (policy === "review_before_render") return t("factory.gateBeforeRender");
    if (policy === "review_before_publish") return t("factory.gateBeforePublish");
    return t("factory.gateAfterStory");
  };

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold text-ink">{t("factory.analyticsTitle")}</h1>

      {/* KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="p-5 rounded-2xl bg-card border border-warm-border">
          <div className="text-xs font-bold text-ink-muted uppercase">{t("factory.totalEpisodes")}</div>
          <div className="text-3xl font-bold text-ink mt-1">{data.total_episodes}</div>
        </div>
        <div className="p-5 rounded-2xl bg-card border border-warm-border">
          <div className="text-xs font-bold text-ink-muted uppercase">{t("factory.activeChannels")}</div>
          <div className="text-3xl font-bold text-ink mt-1">{data.total_channels}</div>
        </div>
        <div className="p-5 rounded-2xl bg-card border border-warm-border">
          <div className="text-xs font-bold text-ink-muted uppercase">{t("factory.completed")}</div>
          <div className="text-3xl font-bold text-sage-text mt-1">
            {data.totals_by_status.completed ?? 0}
          </div>
        </div>
        <div className="p-5 rounded-2xl bg-card border border-warm-border">
          <div className="text-xs font-bold text-ink-muted uppercase">{t("factory.totalTokens")}</div>
          <div className="text-3xl font-bold text-periwinkle mt-1">
            {(data.total_prompt_tokens + data.total_completion_tokens).toLocaleString()}
          </div>
        </div>
      </div>

      {/* Per-Channel Breakdown */}
      <div className="bg-card rounded-2xl border border-warm-border p-5 space-y-3">
        <h2 className="text-base font-bold text-ink">{t("factory.channelThroughput")}</h2>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="text-xs uppercase text-ink-muted border-b border-warm-border">
              <tr>
                <th className="py-2 pr-4">{t("factory.thChannel")}</th>
                <th className="py-2 pr-4">{t("factory.thGatePolicy")}</th>
                <th className="py-2 pr-4">{t("factory.thTotal")}</th>
                <th className="py-2 pr-4">{t("factory.thCompleted")}</th>
                <th className="py-2 pr-4">{t("factory.thNeedsReview")}</th>
                <th className="py-2">{t("factory.thFailed")}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-warm-border">
              {data.channel_breakdown.map((row) => (
                <tr key={row.channel_id}>
                  <td className="py-2.5 pr-4 font-bold text-ink">{row.channel_name}</td>
                  <td className="py-2.5 pr-4 text-xs text-ink-muted">{gateLabel(row.gate_policy)}</td>
                  <td className="py-2.5 pr-4">{row.total_episodes}</td>
                  <td className="py-2.5 pr-4 font-bold text-sage-text">{row.completed_episodes}</td>
                  <td className="py-2.5 pr-4 font-bold text-ink">{row.awaiting_approval}</td>
                  <td className="py-2.5 font-bold text-coral-text">{row.failed_episodes}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Dead-Letter Queue */}
      <div className="bg-card rounded-2xl border border-warm-border p-5 space-y-3">
        <h2 className="text-base font-bold text-ink flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 text-coral-text" />
          {t("factory.dlqTitle")}
        </h2>
        {data.dlq_jobs.length === 0 ? (
          <div className="p-4 rounded-xl bg-sage-bg border border-sage-border text-sage-text text-sm font-bold flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4" />
            {t("factory.noDlq")}
          </div>
        ) : (
          <div className="space-y-2">
            {data.dlq_jobs.map((job) => (
              <div
                key={job.id}
                className="p-4 rounded-xl bg-hero border border-coral-border flex flex-wrap items-center justify-between gap-3"
              >
                <div>
                  <div className="text-sm font-bold text-ink">
                    {job.episode_title} ({job.stage_name})
                  </div>
                  <div className="text-xs text-ink-muted">
                    {job.channel_name} · trace_id: <span className="font-mono">{job.trace_id}</span>
                  </div>
                  {job.error && (
                    <div className="text-xs text-coral-text mt-1">
                      {String(job.error.message_en || "")}
                    </div>
                  )}
                </div>
                <button
                  type="button"
                  onClick={() => retryQueueJob(job.id).then(load)}
                  className="min-h-[38px] px-4 rounded-xl bg-sunny hover:bg-sunny-hover text-ink text-xs font-bold inline-flex items-center gap-1.5"
                >
                  <RotateCcw className="w-4 h-4" />
                  {t("factory.retry")}
                </button>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
