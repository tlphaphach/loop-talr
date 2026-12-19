import { FileSpreadsheet, Sparkles, X } from "lucide-react";
import { useState } from "react";
import { createEpisode, importCsvBatch, planAiSeries } from "../api/client";
import { useI18n } from "../i18n/I18nContext";
import type { Channel } from "../types";

interface Props {
  open: boolean;
  channels: Channel[];
  defaultChannelId: string;
  initialMode?: "single" | "csv" | "series";
  onClose: () => void;
  onCreated: () => void;
}

const SAMPLE_CSV = `title,prompt,target_words,priority
Đêm Mưa Ở Ga Xép,Một người lữ khách lỡ chuyến tàu cuối gặp cô gái bán hoa kỳ lạ ở ga xép miền núi.,2500,5
Bức Thư Không Người Nhận,Người đưa thư già tìm thấy lá thư viết từ 40 năm trước vẫn còn nguyên dấu niêm phong.,2500,3`;

export function BatchIntakeModal({
  open,
  channels,
  defaultChannelId,
  initialMode = "single",
  onClose,
  onCreated,
}: Props) {
  const { t } = useI18n();
  const [tab, setTab] = useState<"single" | "csv" | "series">(initialMode);
  const [channelId, setChannelId] = useState(defaultChannelId || channels[0]?.id || "ch_default");
  const [autoEnqueue, setAutoEnqueue] = useState(true);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  // Single
  const [title, setTitle] = useState("");
  const [promptText, setPromptText] = useState("");
  const [storyText, setStoryText] = useState("");
  const [storySource, setStorySource] = useState<"ai" | "paste">("ai");
  const [targetWords, setTargetWords] = useState(2500);

  // CSV
  const [batchName, setBatchName] = useState("Batch Import");
  const [csvText, setCsvText] = useState(SAMPLE_CSV);

  // Series
  const [premise, setPremise] = useState("");
  const [numEpisodes, setNumEpisodes] = useState(5);

  if (!open) return null;

  const activeChId = channelId || channels[0]?.id || "ch_default";

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setErr(null);
    try {
      if (tab === "single") {
        await createEpisode({
          channel_id: activeChId,
          title: title.trim() || "Untitled Episode",
          prompt_text: promptText,
          story_text: storyText,
          story_source: storySource,
          target_words: targetWords,
          auto_enqueue: autoEnqueue,
        });
      } else if (tab === "csv") {
        await importCsvBatch({
          channel_id: activeChId,
          batch_name: batchName.trim() || "CSV Batch",
          csv_text: csvText,
          auto_enqueue: autoEnqueue,
        });
      } else {
        await planAiSeries({
          channel_id: activeChId,
          premise: premise.trim(),
          num_episodes: numEpisodes,
          target_words: targetWords,
          auto_enqueue: autoEnqueue,
        });
      }
      onCreated();
      onClose();
    } catch (error) {
      setErr(error instanceof Error ? error.message : String(error));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-ink/40 backdrop-blur-xs flex items-center justify-center p-4">
      <div className="bg-card border border-warm-border rounded-2xl shadow-xl w-full max-w-2xl overflow-hidden">
        <div className="px-6 py-4 border-b border-warm-border flex items-center justify-between">
          <h2 className="text-lg font-bold text-ink">{t("factory.intakeTitle")}</h2>
          <button type="button" onClick={onClose} className="p-2 rounded-lg hover:bg-hero">
            <X className="w-5 h-5 text-ink-muted" />
          </button>
        </div>

        <div className="px-6 pt-4 flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => setTab("single")}
            className={`px-4 py-2 rounded-xl text-sm font-bold ${
              tab === "single" ? "bg-sunny text-ink" : "bg-hero text-ink-muted"
            }`}
          >
            {t("factory.tabSingleEpisode")}
          </button>
          <button
            type="button"
            onClick={() => setTab("csv")}
            className={`px-4 py-2 rounded-xl text-sm font-bold inline-flex items-center gap-1.5 ${
              tab === "csv" ? "bg-sunny text-ink" : "bg-hero text-ink-muted"
            }`}
          >
            <FileSpreadsheet className="w-4 h-4" />
            {t("factory.tabCsvBatch")}
          </button>
          <button
            type="button"
            onClick={() => setTab("series")}
            className={`px-4 py-2 rounded-xl text-sm font-bold inline-flex items-center gap-1.5 ${
              tab === "series" ? "bg-sunny text-ink" : "bg-hero text-ink-muted"
            }`}
          >
            <Sparkles className="w-4 h-4" />
            {t("factory.tabSeriesPlanner")}
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-6 space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className="block text-xs font-bold text-ink-muted mb-1">{t("factory.colChannel")}</label>
              <select
                value={activeChId}
                onChange={(e) => setChannelId(e.target.value)}
                className="w-full min-h-[42px] px-3 rounded-xl bg-hero border border-warm-border text-sm font-bold text-ink"
              >
                {channels.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
            </div>
            <div className="flex items-end pb-2">
              <label className="inline-flex items-center gap-2 text-sm font-bold text-ink cursor-pointer">
                <input
                  type="checkbox"
                  checked={autoEnqueue}
                  onChange={(e) => setAutoEnqueue(e.target.checked)}
                  className="w-4 h-4 accent-sunny"
                />
                {t("factory.autoEnqueueLabel")}
              </label>
            </div>
          </div>

          {tab === "single" && (
            <div className="space-y-3">
              <div>
                <label className="block text-xs font-bold text-ink-muted mb-1">{t("factory.episodeTitle")}</label>
                <input
                  required
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder={t("factory.episodeTitlePlaceholder")}
                  className="w-full min-h-[42px] px-3 rounded-xl bg-hero border border-warm-border text-sm text-ink"
                />
              </div>
              <div className="flex gap-3">
                <button
                  type="button"
                  onClick={() => setStorySource("ai")}
                  className={`px-3 py-1.5 rounded-lg text-xs font-bold ${
                    storySource === "ai" ? "bg-periwinkle text-white" : "bg-hero text-ink-muted"
                  }`}
                >
                  {t("factory.sourceAi")}
                </button>
                <button
                  type="button"
                  onClick={() => setStorySource("paste")}
                  className={`px-3 py-1.5 rounded-lg text-xs font-bold ${
                    storySource === "paste" ? "bg-periwinkle text-white" : "bg-hero text-ink-muted"
                  }`}
                >
                  {t("factory.sourcePaste")}
                </button>
              </div>
              {storySource === "ai" ? (
                <>
                  <div>
                    <label className="block text-xs font-bold text-ink-muted mb-1">{t("factory.storyPromptLabel")}</label>
                    <textarea
                      rows={3}
                      value={promptText}
                      onChange={(e) => setPromptText(e.target.value)}
                      placeholder={t("factory.storyPromptPlaceholder")}
                      className="w-full p-3 rounded-xl bg-hero border border-warm-border text-sm text-ink"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-bold text-ink-muted mb-1">{t("factory.targetWordsLabel")}</label>
                    <input
                      type="number"
                      min={300}
                      max={100000}
                      value={targetWords}
                      onChange={(e) => setTargetWords(Number(e.target.value) || 2500)}
                      className="w-40 min-h-[40px] px-3 rounded-xl bg-hero border border-warm-border text-sm text-ink"
                    />
                  </div>
                </>
              ) : (
                <div>
                  <label className="block text-xs font-bold text-ink-muted mb-1">{t("factory.prewrittenScriptLabel")}</label>
                  <textarea
                    rows={5}
                    value={storyText}
                    onChange={(e) => setStoryText(e.target.value)}
                    placeholder={t("factory.prewrittenScriptPlaceholder")}
                    className="w-full p-3 rounded-xl bg-hero border border-warm-border text-sm text-ink"
                  />
                </div>
              )}
            </div>
          )}

          {tab === "csv" && (
            <div className="space-y-3">
              <div>
                <label className="block text-xs font-bold text-ink-muted mb-1">{t("factory.batchNameLabel")}</label>
                <input
                  value={batchName}
                  onChange={(e) => setBatchName(e.target.value)}
                  className="w-full min-h-[40px] px-3 rounded-xl bg-hero border border-warm-border text-sm text-ink"
                />
              </div>
              <div>
                <label className="block text-xs font-bold text-ink-muted mb-1">
                  {t("factory.csvRowsLabel")}
                </label>
                <textarea
                  rows={6}
                  value={csvText}
                  onChange={(e) => setCsvText(e.target.value)}
                  className="w-full p-3 rounded-xl bg-hero border border-warm-border text-xs font-mono text-ink"
                />
              </div>
            </div>
          )}

          {tab === "series" && (
            <div className="space-y-3">
              <div>
                <label className="block text-xs font-bold text-ink-muted mb-1">{t("factory.seriesPremiseLabel")}</label>
                <textarea
                  required
                  rows={3}
                  value={premise}
                  onChange={(e) => setPremise(e.target.value)}
                  placeholder={t("factory.seriesPremisePlaceholder")}
                  className="w-full p-3 rounded-xl bg-hero border border-warm-border text-sm text-ink"
                />
              </div>
              <div className="grid grid-cols-2 gap-4">
                <div>
                  <label className="block text-xs font-bold text-ink-muted mb-1">{t("factory.episodesCountLabel")}</label>
                  <input
                    type="number"
                    min={2}
                    max={20}
                    value={numEpisodes}
                    onChange={(e) => setNumEpisodes(Number(e.target.value) || 5)}
                    className="w-full min-h-[40px] px-3 rounded-xl bg-hero border border-warm-border text-sm text-ink"
                  />
                </div>
                <div>
                  <label className="block text-xs font-bold text-ink-muted mb-1">{t("factory.wordsPerEpisodeLabel")}</label>
                  <input
                    type="number"
                    min={300}
                    max={100000}
                    value={targetWords}
                    onChange={(e) => setTargetWords(Number(e.target.value) || 2500)}
                    className="w-full min-h-[40px] px-3 rounded-xl bg-hero border border-warm-border text-sm text-ink"
                  />
                </div>
              </div>
            </div>
          )}

          {err && (
            <div className="p-3 rounded-xl bg-coral-bg border border-coral-border text-coral-text text-sm font-semibold">
              {err}
            </div>
          )}

          <div className="flex justify-end gap-3 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="min-h-[42px] px-4 rounded-xl border border-warm-border text-sm font-bold text-ink-muted hover:text-ink"
            >
              {t("factory.cancel")}
            </button>
            <button
              type="submit"
              disabled={busy}
              className="min-h-[42px] px-5 rounded-xl bg-sunny hover:bg-sunny-hover text-ink text-sm font-bold shadow-sm disabled:opacity-50"
            >
              {busy ? t("factory.working") : tab === "series" ? t("factory.submitSeries") : t("factory.submitCreate")}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
