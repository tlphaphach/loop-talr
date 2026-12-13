import { useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Download,
  Loader2,
  RefreshCw,
  Settings2,
  Sparkles,
  Volume2,
  AlertTriangle,
  XCircle,
} from "lucide-react";
import {
  ApiError,
  cancelJob,
  getIntroAudioUrl,
  getNarratorAudioUrl,
  getProject,
  getTTSEngines,
  setPreference,
  startNarratorSynthesis,
  startTTSModelDownload,
  subscribeJobEvents,
  synthesizeNarratorSample,
} from "../api/client";
import { AudioPlayer } from "../components/AudioPlayer";
import { useI18n } from "../i18n/I18nContext";
import type {
  JobEvent,
  NarratorSampleResponse,
  Project,
  ProjectUpdatePayload,
  TTSEngineInfo,
} from "../types";

interface Props {
  project: Project;
  onUpdateProject: (payload: ProjectUpdatePayload) => Promise<void>;
  onProjectSynced: (project: Project) => void;
  onError: (err: ApiError | string | null) => void;
  onPrevStep: () => void;
  onNextStep: () => void;
}

function formatDuration(sec: number | null | undefined): string {
  if (!sec || sec <= 0) return "0:00";
  const whole = Math.round(sec);
  const mins = Math.floor(whole / 60);
  const rem = whole % 60;
  return `${mins}:${String(rem).padStart(2, "0")}`;
}

function buildDefaultOptions(engine: TTSEngineInfo | undefined, existing: Record<string, unknown> | undefined): Record<string, unknown> {
  const result: Record<string, unknown> = {};
  if (engine) {
    for (const opt of engine.options) {
      result[opt.key] = opt.default;
    }
  }
  if (existing) {
    for (const [k, v] of Object.entries(existing)) {
      if (v !== undefined) {
        result[k] = v;
      }
    }
  }
  return result;
}

export function NarratorStep({
  project,
  onUpdateProject,
  onProjectSynced,
  onError,
  onPrevStep,
  onNextStep,
}: Props) {
  const { lang, t } = useI18n();
  const [engines, setEngines] = useState<TTSEngineInfo[]>([]);
  const [loadingCatalog, setLoadingCatalog] = useState(true);
  const [rememberedFromSession, setRememberedFromSession] = useState(false);

  const [selectedEngine, setSelectedEngine] = useState<string>(project.tts_engine || "vieneu");
  const [selectedVoice, setSelectedVoice] = useState<string>(project.tts_voice || "Hải Đăng");
  const [speed, setSpeed] = useState<number>(project.tts_speed || 1.0);
  const [options, setOptions] = useState<Record<string, unknown>>(project.tts_options || { natural_pause: true });
  const [introText, setIntroText] = useState<string>(project.intro_text || "");

  const [downloadingModel, setDownloadingModel] = useState(false);
  const [sampling, setSampling] = useState(false);
  const [sampleResult, setSampleResult] = useState<NarratorSampleResponse | null>(null);
  const [sampleAudioSrc, setSampleAudioSrc] = useState<string | null>(null);

  const [generating, setGenerating] = useState(false);
  const [activeJobId, setActiveJobId] = useState<string | null>(null);
  const [cancelling, setCancelling] = useState(false);
  const [jobEvent, setJobEvent] = useState<JobEvent | null>(null);
  const [showTech, setShowTech] = useState(false);

  const initializedRef = useRef(false);
  const unsubRef = useRef<(() => void) | null>(null);

  const stopSampleAudio = () => {
    setSampleAudioSrc(null);
  };

  // Load TTS engines and remembered defaults on mount / project switch
  useEffect(() => {
    let cancelled = false;
    initializedRef.current = false;

    async function load() {
      setLoadingCatalog(true);
      try {
        const res = await getTTSEngines();
        if (cancelled) return;
        setEngines(res.engines);

        const def = res.default_tts_config;
        const hasProjectConfig = Boolean(project.tts_engine);
        const targetEngineId = project.tts_engine || def?.engine || "vieneu";
        const engineObj = res.engines.find((e) => e.id === targetEngineId) || res.engines[0];
        const resolvedEngineId = engineObj?.id || "vieneu";

        const rawVoice = project.tts_voice || def?.voice;
        const validVoice = engineObj?.voices.some((v) => v.id === rawVoice)
          ? rawVoice!
          : engineObj?.voices[0]?.id || "Hải Đăng";

        const resolvedSpeed = project.tts_engine
          ? project.tts_speed || 1.0
          : def?.speed || project.tts_speed || 1.0;

        const baseOpts = project.tts_engine ? project.tts_options : def?.options || project.tts_options;
        const resolvedOpts = buildDefaultOptions(engineObj, baseOpts);

        setSelectedEngine(resolvedEngineId);
        setSelectedVoice(validVoice);
        setSpeed(resolvedSpeed);
        setOptions(resolvedOpts);
        setRememberedFromSession(Boolean(def) || hasProjectConfig);
        initializedRef.current = true;
      } catch (err) {
        if (!cancelled) {
          onError(err instanceof ApiError ? err : String(err));
        }
      } finally {
        if (!cancelled) setLoadingCatalog(false);
      }
    }

    load();
    setIntroText(project.intro_text || "");
    return () => {
      cancelled = true;
    };
  }, [project.id]);

  // Cleanup SSE subscription & sample audio on unmount
  useEffect(() => {
    return () => {
      unsubRef.current?.();
      stopSampleAudio();
    };
  }, []);

  const currentEngine = useMemo(
    () => engines.find((e) => e.id === selectedEngine) || engines[0],
    [engines, selectedEngine],
  );

  // Auto-save TTS settings (debounced 400ms) to both project & global default_tts_config
  useEffect(() => {
    if (!initializedRef.current || !selectedEngine) return;
    const timer = window.setTimeout(async () => {
      try {
        await onUpdateProject({
          tts_engine: selectedEngine,
          tts_voice: selectedVoice,
          tts_speed: speed,
          tts_options: options,
        });
        await setPreference("default_tts_config", {
          engine: selectedEngine,
          voice: selectedVoice,
          speed,
          options,
        });
      } catch {
        // Error banner handled by parent if needed
      }
    }, 400);
    return () => window.clearTimeout(timer);
  }, [selectedEngine, selectedVoice, speed, options]);

  const handleSelectEngine = (eng: TTSEngineInfo) => {
    if (eng.status === "coming_soon") return;
    stopSampleAudio();
    setSelectedEngine(eng.id);
    const nextVoice = eng.voices[0]?.id || "";
    setSelectedVoice(nextVoice);
    setOptions(buildDefaultOptions(eng, options));
    setSampleResult(null);
    setSampleAudioSrc(null);
  };

  const ensureEngineDownloaded = async (forceReplace: boolean): Promise<boolean> => {
    if (!currentEngine || currentEngine.status !== "ready") return false;
    onError(null);
    setDownloadingModel(true);
    setJobEvent(null);
    unsubRef.current?.();

    try {
      const job = await startTTSModelDownload(selectedEngine, {
        voice: selectedVoice,
        force_replace: forceReplace,
      });
      setActiveJobId(job.job_id);
      setCancelling(false);

      return await new Promise<boolean>((resolve) => {
        unsubRef.current = subscribeJobEvents(job.job_id, {
          onEvent: async (ev) => {
            setJobEvent(ev);
            if (ev.status === "completed") {
              setDownloadingModel(false);
              setActiveJobId(null);
              setCancelling(false);
              try {
                const res = await getTTSEngines();
                setEngines(res.engines);
              } catch {
                // ignore refresh error
              }
              resolve(true);
            } else if (ev.status === "cancelled") {
              setDownloadingModel(false);
              setActiveJobId(null);
              setCancelling(false);
              resolve(false);
            } else if (ev.status === "failed") {
              setDownloadingModel(false);
              setActiveJobId(null);
              setCancelling(false);
              if (ev.error) {
                onError(new ApiError(ev.error, 500));
              }
              resolve(false);
            }
          },
          onError: () => {
            setDownloadingModel(false);
            setActiveJobId(null);
            setCancelling(false);
            resolve(false);
          },
        });
      });
    } catch (err) {
      setDownloadingModel(false);
      onError(err instanceof ApiError ? err : String(err));
      return false;
    }
  };

  const handleHearSample = async () => {
    if (!currentEngine || currentEngine.status !== "ready") return;
    stopSampleAudio();
    onError(null);
    if (!currentEngine.model_cached) {
      const ok = await ensureEngineDownloaded(false);
      if (!ok) return;
    }
    setSampling(true);
    try {
      const res = await synthesizeNarratorSample(project.id, {
        engine: selectedEngine,
        voice: selectedVoice,
        speed,
        options,
      });
      setSampleResult(res);
      setSampleAudioSrc(`${res.audio_url}&t=${Date.now()}`);
    } catch (err) {
      onError(err instanceof ApiError ? err : String(err));
    } finally {
      setSampling(false);
    }
  };

  const introWordCount = introText.trim() ? introText.trim().split(/\s+/).length : 0;
  const introTooLong = introWordCount > 100;

  const handleGenerateNarration = async () => {
    if (!currentEngine || currentEngine.status !== "ready") return;
    if (!project.story_text.trim() || introTooLong) return;
    stopSampleAudio();
    onError(null);
    setGenerating(true);
    setJobEvent(null);
    unsubRef.current?.();

    try {
      const job = await startNarratorSynthesis(project.id, {
        engine: selectedEngine,
        voice: selectedVoice,
        speed,
        options,
        intro_text: introText.trim(),
      });
      setActiveJobId(job.job_id);
      setCancelling(false);

      unsubRef.current = subscribeJobEvents(job.job_id, {
        onEvent: async (ev) => {
          setJobEvent(ev);
          if (ev.status === "completed") {
            setGenerating(false);
            setActiveJobId(null);
            setCancelling(false);
            try {
              const [fresh, enginesRes] = await Promise.all([
                getProject(project.id),
                getTTSEngines(),
              ]);
              onProjectSynced(fresh);
              setEngines(enginesRes.engines);
            } catch {
              // ignore refresh error
            }
          } else if (ev.status === "cancelled") {
            setGenerating(false);
            setActiveJobId(null);
            setCancelling(false);
          } else if (ev.status === "failed") {
            setGenerating(false);
            setActiveJobId(null);
            setCancelling(false);
            if (ev.error) {
              onError(new ApiError(ev.error, 500));
            }
          }
        },
        onError: () => {
          setGenerating(false);
          setActiveJobId(null);
          setCancelling(false);
        },
      });
    } catch (err) {
      setGenerating(false);
      setActiveJobId(null);
      setCancelling(false);
      onError(err instanceof ApiError ? err : String(err));
    }
  };

  const handleCancelActiveJob = async () => {
    if (!activeJobId || cancelling) return;
    setCancelling(true);
    try {
      await cancelJob(activeJobId);
    } catch {
      // SSE or completion will resolve state
    }
  };

  const hasStory = project.story_text.trim().length > 0;
  const isEngineReady = currentEngine?.status === "ready";
  const narrationUrl = project.audio_path
    ? `${getNarratorAudioUrl(project.id, "narration")}&t=${encodeURIComponent(project.updated_at)}`
    : null;
  const introAudioUrl = project.intro_audio_path
    ? `${getIntroAudioUrl(project.id)}?t=${encodeURIComponent(project.updated_at)}`
    : null;

  return (
    <div className="space-y-6">
      {/* Remembered Settings Banner */}
      {rememberedFromSession && (
        <div className="rounded-2xl bg-periwinkle-bg border border-periwinkle-text/20 px-5 py-3.5 flex items-center gap-3 text-periwinkle-text">
          <Sparkles className="w-5 h-5 shrink-0" />
          <p className="text-sm sm:text-base font-bold">{t("narrator.rememberedBanner")}</p>
        </div>
      )}

      {/* Empty Story Warning */}
      {!hasStory && (
        <div className="rounded-2xl bg-amber-50 border border-amber-300 px-5 py-4 flex flex-wrap items-center justify-between gap-3 text-amber-900">
          <div className="flex items-center gap-3">
            <AlertTriangle className="w-5 h-5 shrink-0 text-amber-600" />
            <p className="text-sm sm:text-base font-medium">{t("narrator.emptyStoryWarning")}</p>
          </div>
          <button
            type="button"
            onClick={onPrevStep}
            className="min-h-[44px] px-4 rounded-xl bg-white border border-amber-300 text-ink font-bold text-sm hover:bg-hero"
          >
            {t("narrator.backToStory")}
          </button>
        </div>
      )}

      {/* TTS Engine Selection */}
      <section className="space-y-3">
        <div>
          <h2 className="text-2xl font-bold text-ink">{t("narrator.engineTitle")}</h2>
          <p className="text-sm sm:text-base text-ink-muted">{t("narrator.engineSubtitle")}</p>
        </div>

        {loadingCatalog ? (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            {[1, 2, 3, 4].map((n) => (
              <div key={n} className="h-32 rounded-2xl bg-card border border-warm-border animate-pulse" />
            ))}
          </div>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            {engines.map((eng) => {
              const isSelected = eng.id === selectedEngine;
              const isComingSoon = eng.status === "coming_soon";
              const statusLabel = isComingSoon
                ? t("narrator.statusComingSoon")
                : eng.model_cached
                  ? t("narrator.statusReady")
                  : t("narrator.statusDownloadOnDemand");

              const badgeStyle =
                eng.status === "ready" && eng.model_cached
                  ? "bg-sage-bg text-sage-text border border-sage-border"
                  : eng.status === "ready"
                    ? "bg-hero text-ink border border-sunny-hover"
                    : "bg-canvas border border-warm-border text-ink-muted";

              return (
                <button
                  key={eng.id}
                  type="button"
                  disabled={isComingSoon}
                  onClick={() => handleSelectEngine(eng)}
                  className={`text-left rounded-2xl p-5 border transition-all flex flex-col justify-between min-h-[132px] ${
                    isSelected
                      ? "bg-hero border-2 border-sunny shadow-soft"
                      : isComingSoon
                        ? "bg-card/60 border-warm-border opacity-60 cursor-not-allowed"
                        : "bg-card border-warm-border hover:border-sunny/70 hover:bg-hero/40 shadow-soft"
                  }`}
                >
                  <div className="space-y-2.5">
                    <span className={`inline-flex px-2.5 py-0.5 rounded-full text-xs font-bold ${badgeStyle}`}>
                      {statusLabel}
                    </span>
                    <div className="text-lg font-bold text-ink leading-snug">{eng.name}</div>
                  </div>
                  <p className="text-sm text-ink-muted mt-3">
                    {lang === "vi" ? eng.tagline_vi : eng.tagline_en}
                  </p>
                </button>
              );
            })}
          </div>
        )}
      </section>

      {/* Voice & Properties Card */}
      {currentEngine && (
        <section className="bg-card border border-warm-border rounded-2xl p-6 shadow-soft space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <Settings2 className="w-5 h-5 text-ink" />
              <h3 className="text-xl font-bold text-ink">{t("narrator.voiceAndProps")}</h3>
            </div>
            {currentEngine.supports_on_demand_download && (
              <button
                type="button"
                disabled={downloadingModel || sampling || generating}
                onClick={() => ensureEngineDownloaded(Boolean(currentEngine.model_cached))}
                className="min-h-[40px] px-3.5 rounded-xl bg-canvas border border-warm-border hover:bg-hero text-ink text-xs sm:text-sm font-bold inline-flex items-center gap-2 disabled:opacity-45 disabled:cursor-not-allowed transition-colors"
              >
                {downloadingModel ? (
                  <Loader2 className="w-4 h-4 animate-spin" />
                ) : currentEngine.model_cached ? (
                  <RefreshCw className="w-4 h-4" />
                ) : (
                  <Download className="w-4 h-4" />
                )}
                <span>
                  {downloadingModel
                    ? t("narrator.downloadingModel")
                    : currentEngine.model_cached
                      ? t("narrator.replaceModel")
                      : t("narrator.downloadModelNow")}
                </span>
              </button>
            )}
          </div>

          <div className="grid grid-cols-1 md:grid-cols-12 gap-6 items-center">
            {/* Voice Selector */}
            <div className="md:col-span-5 space-y-2">
              <label htmlFor="narrator-voice-select" className="block text-sm font-bold text-ink">
                {t("narrator.voiceLabel")}
              </label>
              <div className="relative">
                <select
                  id="narrator-voice-select"
                  value={selectedVoice}
                  onChange={(e) => {
                    stopSampleAudio();
                    setSelectedVoice(e.target.value);
                    setSampleResult(null);
                    setSampleAudioSrc(null);
                  }}
                  className="w-full min-h-[48px] appearance-none pl-4 pr-11 rounded-xl bg-canvas border border-warm-border text-base font-medium text-ink cursor-pointer focus:outline-none focus:ring-2 focus:ring-periwinkle"
                >
                  {currentEngine.voices.map((v) => (
                    <option key={v.id} value={v.id}>
                      {v.label}
                    </option>
                  ))}
                </select>
                <ChevronDown className="w-5 h-5 text-ink-muted pointer-events-none absolute right-3.5 top-1/2 -translate-y-1/2" />
              </div>
            </div>

            {/* Reading Speed Slider */}
            <div className="md:col-span-4 space-y-2">
              <div className="flex items-center justify-between">
                <label htmlFor="narrator-speed-slider" className="text-sm font-bold text-ink">
                  {t("narrator.speedLabel")}
                </label>
                <span className="px-2.5 py-0.5 rounded-full bg-sunny text-ink text-xs font-bold">
                  {speed.toFixed(1)}x
                </span>
              </div>
              <input
                id="narrator-speed-slider"
                type="range"
                min={0.5}
                max={2.0}
                step={0.1}
                value={speed}
                onChange={(e) => setSpeed(parseFloat(e.target.value))}
                className="w-full accent-sunny cursor-pointer"
              />
              <div className="flex justify-between text-xs text-ink-muted font-medium">
                <span>0.5x</span>
                <span>1.0x</span>
                <span>2.0x</span>
              </div>
            </div>

            {/* Dynamic Engine Options */}
            <div className="md:col-span-3 space-y-3">
              {currentEngine.options.map((opt) => {
                const val = options[opt.key] ?? opt.default;
                const label = lang === "vi" ? opt.label_vi : opt.label_en;

                if (opt.type === "boolean") {
                  const checked = Boolean(val);
                  return (
                    <label
                      key={opt.key}
                      className="flex items-center justify-between gap-3 cursor-pointer min-h-[48px]"
                    >
                      <span className="text-sm font-bold text-ink">{label}</span>
                      <button
                        type="button"
                        role="switch"
                        aria-checked={checked}
                        onClick={() => setOptions((prev) => ({ ...prev, [opt.key]: !checked }))}
                        className={`relative inline-flex h-7 w-12 shrink-0 items-center rounded-full transition-colors ${
                          checked ? "bg-sunny" : "bg-warm-border"
                        }`}
                      >
                        <span
                          className={`inline-block h-5 w-5 transform rounded-full bg-white shadow transition-transform ${
                            checked ? "translate-x-6" : "translate-x-1"
                          }`}
                        />
                      </button>
                    </label>
                  );
                }

                const numVal = typeof val === "number" ? val : Number(opt.default);
                return (
                  <div key={opt.key} className="space-y-1">
                    <div className="flex items-center justify-between text-xs font-bold text-ink">
                      <span>{label}</span>
                      <span>{numVal.toFixed(2)}</span>
                    </div>
                    <input
                      type="range"
                      min={opt.min_value ?? 0}
                      max={opt.max_value ?? 1}
                      step={opt.step ?? 0.05}
                      value={numVal}
                      onChange={(e) =>
                        setOptions((prev) => ({ ...prev, [opt.key]: parseFloat(e.target.value) }))
                      }
                      className="w-full accent-sunny cursor-pointer"
                    />
                  </div>
                );
              })}
            </div>
          </div>
        </section>
      )}

      {/* Optional Intro Voice-Over (Max 100 Words) */}
      <section className="bg-card border border-warm-border rounded-2xl p-6 shadow-soft space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-base font-bold text-ink">{t("narrator.introTitle")}</h3>
            <p className="text-xs text-ink-muted">{t("narrator.introHint")}</p>
          </div>
          <span
            className={`px-3 py-1 rounded-full text-xs font-bold ${
              introTooLong
                ? "bg-coral-bg text-coral-text border border-coral/40"
                : "bg-hero border border-hero-border text-ink"
            }`}
          >
            {introWordCount} / 100 {t("narrator.introWordsUnit")}
          </span>
        </div>

        <textarea
          rows={3}
          value={introText}
          onChange={(e) => setIntroText(e.target.value)}
          onBlur={() => {
            if (!introTooLong && introText.trim() !== (project.intro_text || "").trim()) {
              void onUpdateProject({ intro_text: introText.trim() });
            }
          }}
          placeholder={t("narrator.introPlaceholder")}
          className={`w-full rounded-xl bg-canvas border px-4 py-3 text-sm text-ink placeholder:text-ink-muted focus:outline-none focus:ring-2 ${
            introTooLong
              ? "border-coral focus:ring-coral/30"
              : "border-warm-border focus:ring-sunny/40"
          }`}
        />

        {introTooLong && (
          <p className="text-xs font-bold text-coral-text">{t("narrator.introLimitExceeded")}</p>
        )}
      </section>

      {/* Live SSE Synthesis & Download Progress */}
      {(downloadingModel || generating || (jobEvent && jobEvent.status === "running")) && (
        <section className="bg-card border border-warm-border rounded-2xl p-6 shadow-soft space-y-4">
          <div className="flex items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <Loader2 className="w-5 h-5 animate-spin text-periwinkle-text" />
              <div>
                <p className="font-bold text-ink">
                  {jobEvent
                    ? lang === "vi"
                      ? jobEvent.message_vi
                      : jobEvent.message_en
                    : downloadingModel
                      ? t("narrator.downloadingModel")
                      : t("narrator.generatingFull")}
                </p>
                {jobEvent?.trace_id && (
                  <p className="text-xs text-ink-muted">trace_id: {jobEvent.trace_id}</p>
                )}
              </div>
            </div>
            <div className="flex items-center gap-3">
              <span className="text-sm font-bold text-ink">
                {Math.round(jobEvent?.progress ?? 0)}%
              </span>
              {activeJobId && (
                <button
                  type="button"
                  disabled={cancelling}
                  onClick={handleCancelActiveJob}
                  className="min-h-[36px] px-3.5 rounded-xl bg-coral-bg border border-coral text-coral-text text-xs sm:text-sm font-bold inline-flex items-center gap-1.5 hover:opacity-90 disabled:opacity-50 transition-opacity"
                >
                  <XCircle className="w-4 h-4" />
                  <span>{cancelling ? t("narrator.cancelling") : t("narrator.cancelGeneration")}</span>
                </button>
              )}
            </div>
          </div>

          <div className="w-full h-3 rounded-full bg-hero overflow-hidden">
            <div
              className="h-full bg-sunny transition-all duration-300"
              style={{ width: `${Math.max(4, Math.min(100, jobEvent?.progress ?? 4))}%` }}
            />
          </div>

          {jobEvent?.technical && (
            <div>
              <button
                type="button"
                onClick={() => setShowTech((s) => !s)}
                className="text-xs font-bold text-ink-muted hover:text-ink inline-flex items-center gap-1"
              >
                <span>{t("narrator.underTheHood")}</span>
                {showTech ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
              </button>
              {showTech && (
                <pre className="mt-2 p-3 rounded-xl bg-canvas border border-warm-border text-xs text-ink overflow-x-auto">
                  {JSON.stringify(jobEvent.technical, null, 2)}
                </pre>
              )}
            </div>
          )}
        </section>
      )}

      {/* Generated Narration Audio Player */}
      {narrationUrl && !generating && (
        <div className="space-y-3">
          {introAudioUrl && (
            <section className="bg-hero border border-hero-border rounded-2xl p-4 flex flex-wrap items-center justify-between gap-4">
              <div className="flex items-center gap-3">
                <CheckCircle2 className="w-5 h-5 text-sage shrink-0" />
                <div>
                  <p className="font-bold text-ink text-sm">{t("narrator.introReady")}</p>
                  <p className="text-xs text-ink-muted font-medium">
                    {t("narrator.durationLabel")}: {formatDuration(project.intro_audio_duration_sec)}
                  </p>
                </div>
              </div>
              <AudioPlayer src={introAudioUrl} compact />
            </section>
          )}
          <section className="bg-sage-bg border border-sage-border rounded-2xl p-5 flex flex-wrap items-center justify-between gap-4">
            <div className="flex items-center gap-3">
              <CheckCircle2 className="w-6 h-6 text-sage shrink-0" />
              <div>
                <p className="font-bold text-ink">{t("narrator.narrationReady")}</p>
                <p className="text-sm text-sage-text font-medium">
                  {t("narrator.durationLabel")}: {formatDuration(project.audio_duration_sec)}
                </p>
              </div>
            </div>
            <AudioPlayer src={narrationUrl} />
          </section>
        </div>
      )}

      {/* Bottom Action Bar */}
      <div className="flex flex-wrap items-center justify-between gap-4 pt-2">
        <div className="flex flex-wrap items-center gap-3">
          <button
            type="button"
            disabled={downloadingModel || sampling || generating || !isEngineReady}
            onClick={handleHearSample}
            className="min-h-[48px] px-5 rounded-xl bg-periwinkle-bg text-periwinkle-text border border-periwinkle/30 hover:bg-periwinkle/15 font-bold inline-flex items-center gap-2 disabled:opacity-45 disabled:cursor-not-allowed transition-colors"
          >
            {sampling ? <Loader2 className="w-4 h-4 animate-spin" /> : <Volume2 className="w-4 h-4" />}
            <span>{sampling ? t("narrator.generatingSample") : t("narrator.hearSample")}</span>
          </button>

          {sampleResult && sampleAudioSrc && (
            <AudioPlayer src={sampleAudioSrc} autoPlay compact />
          )}
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <button
            type="button"
            onClick={onPrevStep}
            className="min-h-[48px] px-5 rounded-xl bg-card border border-warm-border text-ink font-bold inline-flex items-center gap-2 hover:bg-hero transition-colors"
          >
            <ArrowLeft className="w-4 h-4" />
            <span>{t("narrator.backToStory")}</span>
          </button>

          {project.audio_path && !generating ? (
            <>
              <button
                type="button"
                disabled={downloadingModel || !isEngineReady || !hasStory || introTooLong}
                onClick={handleGenerateNarration}
                className="min-h-[48px] px-5 rounded-xl bg-card border border-warm-border hover:bg-hero text-ink font-bold inline-flex items-center gap-2 disabled:opacity-45 disabled:cursor-not-allowed transition-colors"
              >
                <span>{t("narrator.confirmGenerate")}</span>
              </button>
              <button
                type="button"
                onClick={onNextStep}
                className="min-h-[48px] px-6 rounded-xl bg-sunny hover:bg-sunny-hover text-ink font-bold inline-flex items-center gap-2 transition-colors"
              >
                <span>{t("narrator.nextBackground")}</span>
                <ArrowRight className="w-4 h-4" />
              </button>
            </>
          ) : (
            <button
              type="button"
              disabled={downloadingModel || generating || !isEngineReady || !hasStory || introTooLong}
              onClick={handleGenerateNarration}
              className="min-h-[48px] px-6 rounded-xl bg-sunny hover:bg-sunny-hover text-ink font-bold inline-flex items-center gap-2 disabled:opacity-45 disabled:cursor-not-allowed transition-colors"
            >
              {generating ? <Loader2 className="w-4 h-4 animate-spin" /> : null}
              <span>{generating ? t("narrator.generatingFull") : t("narrator.confirmGenerate")}</span>
              {!generating && <ArrowRight className="w-4 h-4" />}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
