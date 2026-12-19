import { CheckCircle2, Download, FolderOpen, Play, RotateCcw, Save, Trash2, X, XCircle } from "lucide-react";
import { useEffect, useState } from "react";
import {
  approveEpisode,
  cancelEpisode,
  deleteEpisode,
  enqueueEpisode,
  getTTSEngines,
  listEpisodeRuns,
  openEpisodeFolder,
  rejectEpisode,
  retryEpisode,
  updateEpisode,
} from "../api/client";
import { useI18n } from "../i18n/I18nContext";
import type { Episode, EpisodeStageRun, TTSEngineInfo } from "../types";
import { AudioPlayer } from "./AudioPlayer";
import { VideoFrame } from "./VideoFrame";

interface Props {
  episode: Episode | null;
  onClose: () => void;
  onUpdated: (ep: Episode) => void;
  onDeleted: (episodeId: string) => void;
}

export function EpisodeInspectorDrawer({ episode, onClose, onUpdated, onDeleted }: Props) {
  const { t } = useI18n();
  const [tab, setTab] = useState<"story" | "narrator" | "media">("story");
  const [runs, setRuns] = useState<EpisodeStageRun[]>([]);
  const [saving, setSaving] = useState(false);
  const [busyAction, setBusyAction] = useState(false);

  const [title, setTitle] = useState("");
  const [promptText, setPromptText] = useState("");
  const [storyText, setStoryText] = useState("");
  const [storySource, setStorySource] = useState<"ai" | "paste">("ai");
  const [targetWords, setTargetWords] = useState(2500);
  const [introText, setIntroText] = useState("");
  const [ttsEngine, setTtsEngine] = useState("vieneu");
  const [ttsVoice, setTtsVoice] = useState("");
  const [ttsSpeed, setTtsSpeed] = useState(1.0);
  const [ttsEngines, setTtsEngines] = useState<TTSEngineInfo[]>([]);

  useEffect(() => {
    getTTSEngines()
      .then((res) => setTtsEngines(res.engines.filter((e) => e.status !== "coming_soon")))
      .catch(() => {});
  }, []);

  useEffect(() => {
    if (!episode) return;
    setTitle(episode.title);
    setPromptText(episode.prompt_text);
    setStoryText(episode.story_text);
    setStorySource(episode.story_source);
    setTargetWords(episode.target_words);
    setIntroText(episode.intro_text || "");
    setTtsEngine(episode.tts_engine || "vieneu");
    setTtsVoice(episode.tts_voice || "");
    setTtsSpeed(episode.tts_speed || 1.0);
    listEpisodeRuns(episode.id).then(setRuns).catch(() => setRuns([]));
  }, [episode]);

  if (!episode) return null;

  const handleSave = async () => {
    setSaving(true);
    try {
      const updated = await updateEpisode(episode.id, {
        title,
        prompt_text: promptText,
        story_text: storyText,
        story_source: storySource,
        target_words: targetWords,
        intro_text: introText,
        tts_engine: ttsEngine,
        tts_voice: ttsVoice || null,
        tts_speed: ttsSpeed,
      });
      onUpdated(updated);
    } finally {
      setSaving(false);
    }
  };

  const handleRunAction = async (fn: () => Promise<Episode | { episode: Episode }>) => {
    setBusyAction(true);
    try {
      const res = await fn();
      const updated = "episode" in res ? res.episode : res;
      onUpdated(updated);
      listEpisodeRuns(episode.id).then(setRuns).catch(() => {});
    } finally {
      setBusyAction(false);
    }
  };

  const handleDelete = async () => {
    setBusyAction(true);
    try {
      await deleteEpisode(episode.id);
      onDeleted(episode.id);
      onClose();
    } finally {
      setBusyAction(false);
    }
  };

  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-ink/30 backdrop-blur-xs">
      <div className="w-full max-w-2xl bg-card border-l border-warm-border h-full flex flex-col shadow-2xl">
        {/* Header */}
        <div className="px-6 py-4 border-b border-warm-border flex items-start justify-between gap-4">
          <div className="min-w-0">
            <div className="flex items-center gap-2 text-xs font-bold text-ink-muted mb-1">
              <span className="px-2 py-0.5 rounded-full bg-hero border border-warm-border">{episode.channel_name}</span>
              <span>{t(`factory.status_${episode.status}`)}</span>
              <span>· {t(`factory.stage_${episode.current_stage}`)}</span>
            </div>
            <h2 className="text-lg font-bold text-ink truncate">{episode.title}</h2>
          </div>
          <button type="button" onClick={onClose} className="p-2 rounded-xl hover:bg-hero">
            <X className="w-5 h-5 text-ink-muted" />
          </button>
        </div>

        {/* HITL Gate Banner */}
        {episode.status === "awaiting_approval" && (
          <div className="px-6 py-3 bg-sunny/20 border-b border-sunny flex flex-wrap items-center justify-between gap-3">
            <div className="text-sm font-bold text-ink">
              {t("factory.waitingApproval")} ({episode.approval_gate})
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={busyAction}
                onClick={() => handleRunAction(() => rejectEpisode(episode.id))}
                className="min-h-[36px] px-3 rounded-xl bg-card border border-warm-border text-xs font-bold text-ink-muted hover:text-ink inline-flex items-center gap-1"
              >
                <XCircle className="w-4 h-4" />
                {t("factory.reject")}
              </button>
              <button
                type="button"
                disabled={busyAction}
                onClick={() => handleRunAction(() => approveEpisode(episode.id))}
                className="min-h-[36px] px-4 rounded-xl bg-sage-bg border border-sage-border text-xs font-bold text-sage-text inline-flex items-center gap-1"
              >
                <CheckCircle2 className="w-4 h-4" />
                {t("factory.approve")}
              </button>
            </div>
          </div>
        )}

        {/* Tabs */}
        <div className="px-6 pt-3 border-b border-warm-border flex gap-2">
          {(["story", "narrator", "media"] as const).map((tKey) => (
            <button
              key={tKey}
              type="button"
              onClick={() => setTab(tKey)}
              className={`px-4 py-2 rounded-t-xl text-sm font-bold border-b-2 transition-colors ${
                tab === tKey
                  ? "border-sunny text-ink bg-hero/60"
                  : "border-transparent text-ink-muted hover:text-ink"
              }`}
            >
              {tKey === "story"
                ? t("factory.tabInspectorStory")
                : tKey === "narrator"
                  ? t("factory.tabInspectorNarrator")
                  : t("factory.tabInspectorMedia")}
            </button>
          ))}
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto p-6 space-y-4">
          {tab === "story" && (
            <>
              <div>
                <label className="block text-xs font-bold text-ink-muted mb-1">{t("factory.episodeTitle")}</label>
                <input
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  className="w-full min-h-[42px] px-3 rounded-xl bg-hero border border-warm-border text-sm font-bold text-ink"
                />
              </div>
              <div className="flex items-center gap-3">
                <select
                  value={storySource}
                  onChange={(e) => setStorySource(e.target.value as "ai" | "paste")}
                  className="min-h-[38px] px-3 rounded-xl bg-hero border border-warm-border text-xs font-bold text-ink"
                >
                  <option value="ai">{t("factory.sourceAi")}</option>
                  <option value="paste">{t("factory.sourcePaste")}</option>
                </select>
                <input
                  type="number"
                  min={300}
                  max={100000}
                  value={targetWords}
                  onChange={(e) => setTargetWords(Number(e.target.value) || 2500)}
                  className="w-32 min-h-[38px] px-3 rounded-xl bg-hero border border-warm-border text-xs font-bold text-ink"
                />
                <span className="text-xs text-ink-muted font-semibold">
                  {t("factory.currentWords").replace(
                    "{count}",
                    storyText.trim() ? storyText.trim().split(/\s+/).length.toLocaleString() : "0",
                  )}
                </span>
              </div>
              <div>
                <label className="block text-xs font-bold text-ink-muted mb-1">{t("factory.storyPromptLabel")}</label>
                <textarea
                  rows={3}
                  value={promptText}
                  onChange={(e) => setPromptText(e.target.value)}
                  className="w-full p-3 rounded-xl bg-hero border border-warm-border text-sm text-ink"
                />
              </div>
              <div>
                <label className="block text-xs font-bold text-ink-muted mb-1">{t("factory.storyScriptLabel")}</label>
                <textarea
                  rows={10}
                  value={storyText}
                  onChange={(e) => setStoryText(e.target.value)}
                  className="w-full p-3 rounded-xl bg-hero border border-warm-border text-sm text-ink leading-relaxed"
                />
              </div>
            </>
          )}

          {tab === "narrator" && (
            <>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                <div>
                  <label className="block text-xs font-bold text-ink-muted mb-1">{t("factory.ttsEngine")}</label>
                  <select
                    value={ttsEngine}
                    onChange={(e) => {
                      const nextId = e.target.value;
                      setTtsEngine(nextId);
                      const found = ttsEngines.find((eng) => eng.id === nextId);
                      if (found && ttsVoice && !found.voices.some((v) => v.id === ttsVoice)) {
                        setTtsVoice("");
                      }
                    }}
                    className="w-full min-h-[40px] px-3 rounded-xl bg-hero border border-warm-border text-sm font-bold text-ink"
                  >
                    {ttsEngines.length > 0 ? (
                      ttsEngines.map((eng) => (
                        <option key={eng.id} value={eng.id}>
                          {eng.name}
                        </option>
                      ))
                    ) : (
                      <>
                        <option value="vieneu">VieNeu-TTS</option>
                        <option value="piper">Piper TTS</option>
                      </>
                    )}
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-bold text-ink-muted mb-1">{t("factory.voiceSelect")}</label>
                  <select
                    value={ttsVoice}
                    onChange={(e) => setTtsVoice(e.target.value)}
                    className="w-full min-h-[40px] px-3 rounded-xl bg-hero border border-warm-border text-sm font-bold text-ink"
                  >
                    <option value="">{t("factory.channelDefaultVoice")}</option>
                    {(ttsEngines.find((e) => e.id === ttsEngine)?.voices || []).map((v) => (
                      <option key={v.id} value={v.id}>
                        {v.label}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between">
                    <label className="text-xs font-bold text-ink-muted">{t("factory.readingSpeed")}</label>
                    <span className="px-2 py-0.5 rounded-full bg-sunny text-ink text-xs font-bold">
                      {ttsSpeed.toFixed(1)}x
                    </span>
                  </div>
                  <input
                    type="range"
                    min={0.5}
                    max={2.0}
                    step={0.1}
                    value={ttsSpeed}
                    onChange={(e) => setTtsSpeed(parseFloat(e.target.value))}
                    className="w-full accent-sunny cursor-pointer"
                  />
                  <div className="flex justify-between text-[11px] text-ink-muted font-medium">
                    <span>0.5x</span>
                    <span>1.0x</span>
                    <span>2.0x</span>
                  </div>
                </div>
              </div>
              <div>
                <label className="block text-xs font-bold text-ink-muted mb-1">{t("factory.introVoiceLabel")}</label>
                <textarea
                  rows={3}
                  value={introText}
                  onChange={(e) => setIntroText(e.target.value)}
                  className="w-full p-3 rounded-xl bg-hero border border-warm-border text-sm text-ink"
                />
              </div>
              {episode.audio_url && (
                <div className="p-4 rounded-xl bg-hero border border-warm-border space-y-2">
                  <div className="text-xs font-bold text-ink">
                    {t("factory.generatedNarration").replace("{sec}", String(Math.round(episode.audio_duration_sec || 0)))}
                  </div>
                  <AudioPlayer src={episode.audio_url} />
                </div>
              )}
            </>
          )}

          {tab === "media" && (
            <>
              {episode.output_video_url && (
                <div className="space-y-3">
                  <VideoFrame src={episode.output_video_url} aspectPreset={episode.export_preset} />
                  <div className="flex flex-wrap gap-2">
                    <a
                      href={`${episode.output_video_url}?download=true`}
                      className="min-h-[40px] px-4 rounded-xl bg-sunny hover:bg-sunny-hover text-ink text-xs font-bold inline-flex items-center gap-1.5"
                    >
                      <Download className="w-4 h-4" />
                      {t("factory.downloadMp4")}
                    </a>
                    {episode.thumbnail_url && (
                      <a
                        href={episode.thumbnail_url}
                        download
                        className="min-h-[40px] px-4 rounded-xl bg-hero border border-warm-border text-ink text-xs font-bold inline-flex items-center gap-1.5"
                      >
                        <Download className="w-4 h-4" />
                        {t("factory.downloadThumb")}
                      </a>
                    )}
                    <button
                      type="button"
                      onClick={() => openEpisodeFolder(episode.id)}
                      className="min-h-[40px] px-4 rounded-xl bg-hero border border-warm-border text-ink text-xs font-bold inline-flex items-center gap-1.5"
                    >
                      <FolderOpen className="w-4 h-4" />
                      {t("factory.openFolder")}
                    </button>
                  </div>
                </div>
              )}

              {episode.seo_metadata && Object.keys(episode.seo_metadata).length > 0 && (
                <div className="p-4 rounded-xl bg-hero border border-warm-border space-y-2">
                  <div className="text-xs font-bold uppercase tracking-wider text-periwinkle">
                    {t("factory.seoMetadata")}
                  </div>
                  <pre className="text-xs text-ink whitespace-pre-wrap font-sans">
                    {String(episode.seo_metadata.description || "")}
                  </pre>
                </div>
              )}

              <div>
                <div className="text-xs font-bold text-ink-muted mb-2">{t("factory.stageRunHistory")}</div>
                <div className="space-y-2">
                  {runs.length === 0 ? (
                    <div className="text-xs text-ink-muted">{t("factory.noStageRuns")}</div>
                  ) : (
                    runs.map((r) => (
                      <div
                        key={r.id}
                        className="p-3 rounded-xl bg-hero border border-warm-border flex items-center justify-between text-xs"
                      >
                        <div>
                          <span className="font-bold text-ink uppercase">{r.stage_name}</span>
                          <span className="text-ink-muted ml-2">#{r.attempt} · {r.status}</span>
                        </div>
                        <div className="text-ink-muted font-mono">
                          {r.duration_ms}ms · {r.trace_id}
                        </div>
                      </div>
                    ))
                  )}
                </div>
              </div>
            </>
          )}
        </div>

        {/* Footer Actions */}
        <div className="px-6 py-4 border-t border-warm-border flex flex-wrap items-center justify-between gap-2 bg-hero/50">
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={busyAction}
              onClick={handleDelete}
              className="min-h-[40px] px-3 rounded-xl bg-coral-bg border border-coral-border text-coral-text text-xs font-bold inline-flex items-center gap-1"
            >
              <Trash2 className="w-4 h-4" />
              {t("factory.delete")}
            </button>
            {["queued", "running"].includes(episode.status) && (
              <button
                type="button"
                disabled={busyAction}
                onClick={() => handleRunAction(() => cancelEpisode(episode.id))}
                className="min-h-[40px] px-3 rounded-xl border border-warm-border text-xs font-bold text-ink"
              >
                {t("factory.cancel")}
              </button>
            )}
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={saving}
              onClick={handleSave}
              className="min-h-[40px] px-4 rounded-xl bg-card border border-warm-border text-ink text-xs font-bold inline-flex items-center gap-1.5"
            >
              <Save className="w-4 h-4" />
              {saving ? "..." : t("factory.save")}
            </button>
            {episode.status === "failed" ? (
              <button
                type="button"
                disabled={busyAction}
                onClick={() => handleRunAction(() => retryEpisode(episode.id))}
                className="min-h-[40px] px-4 rounded-xl bg-sunny hover:bg-sunny-hover text-ink text-xs font-bold inline-flex items-center gap-1.5"
              >
                <RotateCcw className="w-4 h-4" />
                {t("factory.retry")}
              </button>
            ) : (
              <button
                type="button"
                disabled={busyAction}
                onClick={() => handleRunAction(() => enqueueEpisode(episode.id))}
                className="min-h-[40px] px-4 rounded-xl bg-sunny hover:bg-sunny-hover text-ink text-xs font-bold inline-flex items-center gap-1.5"
              >
                <Play className="w-4 h-4" />
                {t("factory.enqueue")}
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
