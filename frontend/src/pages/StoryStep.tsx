import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowRight,
  BookOpen,
  ChevronDown,
  ChevronUp,
  ClipboardPaste,
  ListOrdered,
  Loader2,
  Mic,
  RotateCcw,
  Sparkles,
  Square,
  XCircle,
} from "lucide-react";
import {
  ApiError,
  generateStoryStream,
  getStoryMemory,
  transcribeStoryAudio,
} from "../api/client";
import { useI18n } from "../i18n/I18nContext";
import type {
  Project,
  ProjectUpdatePayload,
  StoryLength,
  StoryOutlineBeat,
  StorySource,
} from "../types";

const SOFT_WARN_WORDS = 5000;
const PRESET_WORDS: Record<StoryLength, number> = {
  short: 1000,
  medium: 2500,
  long: 4500,
};

interface Props {
  project: Project;
  onUpdateProject: (payload: ProjectUpdatePayload) => Promise<void>;
  onProjectSynced: (project: Project) => void;
  onError: (err: ApiError | string | null) => void;
  onNextStep: () => Promise<void>;
}

function countWords(text: string): number {
  const trimmed = text.trim();
  if (!trimmed) return 0;
  return trimmed.split(/\s+/).length;
}

function formatTimer(seconds: number): string {
  const mins = Math.floor(seconds / 60)
    .toString()
    .padStart(2, "0");
  const secs = (seconds % 60).toString().padStart(2, "0");
  return `${mins}:${secs}`;
}

export function StoryStep({
  project,
  onUpdateProject,
  onProjectSynced,
  onError,
  onNextStep,
}: Props) {
  const { t, lang } = useI18n();

  const [storySource, setStorySource] = useState<StorySource>(project.story_source);
  const [promptText, setPromptText] = useState(project.prompt_text);
  const [storyText, setStoryText] = useState(project.story_text);
  const initialTarget = project.target_words || 2500;
  const [length, setLength] = useState<StoryLength>(
    initialTarget === 1000 ? "short" : initialTarget === 4500 ? "long" : "medium",
  );
  const [targetWords, setTargetWords] = useState<number>(initialTarget);

  const [isGenerating, setIsGenerating] = useState(false);
  const [wasCancelled, setWasCancelled] = useState(false);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [statusProgress, setStatusProgress] = useState<number | null>(null);
  const [outlineBeats, setOutlineBeats] = useState<StoryOutlineBeat[]>([]);
  const [narrativeBridge, setNarrativeBridge] = useState<string>("");
  const [checkpointIndices, setCheckpointIndices] = useState<number[]>([]);
  const [activeBeat, setActiveBeat] = useState<number | null>(null);
  const [outlineOpen, setOutlineOpen] = useState(true);

  const [isRecording, setIsRecording] = useState(false);
  const [recordSeconds, setRecordSeconds] = useState(0);
  const [isTranscribing, setIsTranscribing] = useState(false);

  const abortRef = useRef<AbortController | null>(null);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const mediaStreamRef = useRef<MediaStream | null>(null);
  const audioChunksRef = useRef<Blob[]>([]);
  const promptTimerRef = useRef<number | null>(null);
  const storyTimerRef = useRef<number | null>(null);
  const targetWordsTimerRef = useRef<number | null>(null);
  const promptTextRef = useRef(promptText);
  promptTextRef.current = promptText;
  const storyTextRef = useRef(storyText);
  storyTextRef.current = storyText;
  const preGenStoryRef = useRef(storyText);
  const userCancelledRef = useRef(false);

  // Sync local state and persisted harness outline/checkpoints when switching projects
  useEffect(() => {
    setStorySource(project.story_source);
    setPromptText(project.prompt_text);
    setStoryText(project.story_text);
    const syncedTarget = project.target_words || 2500;
    setTargetWords(syncedTarget);
    setLength(syncedTarget === 1000 ? "short" : syncedTarget === 4500 ? "long" : "medium");
    setWasCancelled(false);
    setOutlineBeats([]);
    setNarrativeBridge("");
    setCheckpointIndices([]);
    let cancelled = false;
    void getStoryMemory(project.id)
      .then((mem) => {
        if (cancelled) return;
        if (mem.outline?.length) setOutlineBeats(mem.outline);
        if (mem.narrative_bridge) setNarrativeBridge(mem.narrative_bridge);
        if (mem.checkpoints?.length) {
          setCheckpointIndices(mem.checkpoints.map((cp) => cp.scene_index));
        }
      })
      .catch(() => {
        // Non-blocking: new projects may not have harness memory yet
      });
    return () => {
      cancelled = true;
    };
  }, [project.id]);

  // Cleanup timers and active streams on unmount
  useEffect(() => {
    return () => {
      if (promptTimerRef.current) window.clearTimeout(promptTimerRef.current);
      if (storyTimerRef.current) window.clearTimeout(storyTimerRef.current);
      if (targetWordsTimerRef.current) window.clearTimeout(targetWordsTimerRef.current);
      abortRef.current?.abort();
      if (mediaRecorderRef.current && mediaRecorderRef.current.state !== "inactive") {
        mediaRecorderRef.current.stop();
      }
      mediaStreamRef.current?.getTracks().forEach((tr) => tr.stop());
    };
  }, []);

  // Recording elapsed timer
  useEffect(() => {
    if (!isRecording) {
      setRecordSeconds(0);
      return;
    }
    const id = window.setInterval(() => {
      setRecordSeconds((prev) => prev + 1);
    }, 1000);
    return () => window.clearInterval(id);
  }, [isRecording]);

  const wordCount = useMemo(() => countWords(storyText), [storyText]);
  const clampedTargetWords = Math.max(300, Math.min(100000, Math.round(targetWords || 2500)));
  const wordPct = Math.min(100, Math.round((wordCount / clampedTargetWords) * 100));
  const showLongNotice = wordCount > SOFT_WARN_WORDS || clampedTargetWords > SOFT_WARN_WORDS;
  const totalTokens = (project.prompt_tokens || 0) + (project.completion_tokens || 0);

  const schedulePromptSave = useCallback(
    (nextPrompt: string) => {
      if (promptTimerRef.current) window.clearTimeout(promptTimerRef.current);
      promptTimerRef.current = window.setTimeout(() => {
        if (nextPrompt !== project.prompt_text) {
          void onUpdateProject({ prompt_text: nextPrompt });
        }
      }, 800);
    },
    [onUpdateProject, project.prompt_text],
  );

  const scheduleStorySave = useCallback(
    (nextStory: string) => {
      if (storyTimerRef.current) window.clearTimeout(storyTimerRef.current);
      storyTimerRef.current = window.setTimeout(() => {
        if (nextStory !== project.story_text) {
          void onUpdateProject({
            story_text: nextStory,
            status: project.status === "draft" && nextStory.trim() ? "in_progress" : project.status,
          });
        }
      }, 800);
    },
    [onUpdateProject, project.story_text, project.status],
  );

  const clampTargetWords = (val: number) => Math.max(300, Math.min(100000, Math.round(val || 2500)));

  const scheduleTargetWordsSave = useCallback(
    (nextTarget: number) => {
      if (targetWordsTimerRef.current) window.clearTimeout(targetWordsTimerRef.current);
      const clamped = clampTargetWords(nextTarget);
      targetWordsTimerRef.current = window.setTimeout(() => {
        if (clamped !== project.target_words) {
          void onUpdateProject({ target_words: clamped });
        }
      }, 500);
    },
    [onUpdateProject, project.target_words],
  );

  const flushTargetWordsSave = useCallback(
    async (val: number) => {
      if (targetWordsTimerRef.current) window.clearTimeout(targetWordsTimerRef.current);
      const clamped = clampTargetWords(val);
      if (clamped !== project.target_words) {
        await onUpdateProject({ target_words: clamped });
      }
    },
    [onUpdateProject, project.target_words],
  );

  const handleSwitchSource = async (nextSource: StorySource) => {
    if (nextSource === storySource) return;
    setStorySource(nextSource);
    await onUpdateProject({ story_source: nextSource });
  };

  const handlePromptChange = (val: string) => {
    setPromptText(val);
    schedulePromptSave(val);
  };

  const handleStoryChange = (val: string) => {
    setStoryText(val);
    scheduleStorySave(val);
  };

  const handleToggleRecording = async () => {
    onError(null);
    if (isRecording) {
      mediaRecorderRef.current?.stop();
      setIsRecording(false);
      return;
    }

    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      onError(t("story.micDenied"));
      return;
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      mediaStreamRef.current = stream;
      audioChunksRef.current = [];

      const mimeType = MediaRecorder.isTypeSupported("audio/webm;codecs=opus")
        ? "audio/webm;codecs=opus"
        : MediaRecorder.isTypeSupported("audio/webm")
          ? "audio/webm"
          : "";

      const recorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream);
      mediaRecorderRef.current = recorder;

      recorder.ondataavailable = (ev) => {
        if (ev.data && ev.data.size > 0) {
          audioChunksRef.current.push(ev.data);
        }
      };

      recorder.onstop = async () => {
        stream.getTracks().forEach((tr) => tr.stop());
        mediaStreamRef.current = null;
        const resolvedMime = recorder.mimeType || "audio/webm";
        const blob = new Blob(audioChunksRef.current, { type: resolvedMime });
        audioChunksRef.current = [];
        if (blob.size === 0) return;

        const lowerMime = resolvedMime.toLowerCase();
        const ext =
          lowerMime.includes("mp4") || lowerMime.includes("aac")
            ? ".m4a"
            : lowerMime.includes("ogg")
              ? ".ogg"
              : lowerMime.includes("wav")
                ? ".wav"
                : ".webm";

        setIsTranscribing(true);
        try {
          const result = await transcribeStoryAudio(
            project.id,
            blob,
            `voice_prompt${ext}`,
            "vi",
          );
          const transcript = result.text.trim();
          if (transcript) {
            const currentPrompt = promptTextRef.current.trim();
            const combined = currentPrompt ? `${currentPrompt} ${transcript}` : transcript;
            setPromptText(combined);
            await onUpdateProject({ prompt_text: combined });
          }
        } catch (err) {
          onError(err instanceof ApiError ? err : String(err));
        } finally {
          setIsTranscribing(false);
        }
      };

      recorder.start();
      setIsRecording(true);
    } catch {
      onError(t("story.micDenied"));
    }
  };

  const handleCancelGenerate = async () => {
    if (!isGenerating) return;
    userCancelledRef.current = true;
    abortRef.current?.abort();
    const partial = storyTextRef.current;
    if (partial.trim()) {
      await onUpdateProject({
        story_text: partial,
        status: project.status === "draft" ? "in_progress" : project.status,
      });
    } else if (preGenStoryRef.current) {
      setStoryText(preGenStoryRef.current);
    }
    setIsGenerating(false);
    setWasCancelled(true);
    setStatusMessage(null);
    setStatusProgress(null);
    setActiveBeat(null);
  };

  const handleGenerate = async (resumeFromScene?: number) => {
    if (isGenerating) {
      await handleCancelGenerate();
      return;
    }

    const trimmedPrompt = promptText.trim();
    if (!trimmedPrompt) return;

    if (promptTimerRef.current) window.clearTimeout(promptTimerRef.current);
    if (storyTimerRef.current) window.clearTimeout(storyTimerRef.current);
    if (targetWordsTimerRef.current) window.clearTimeout(targetWordsTimerRef.current);

    onError(null);
    setWasCancelled(false);
    userCancelledRef.current = false;
    preGenStoryRef.current = storyText;
    await flushTargetWordsSave(targetWords);
    setIsGenerating(true);
    setStatusMessage(t("story.generating"));
    setStatusProgress(5);
    setStoryText("");
    if (!resumeFromScene) {
      setOutlineBeats([]);
      setNarrativeBridge("");
      setCheckpointIndices([]);
    }
    setActiveBeat(null);
    setOutlineOpen(true);

    const controller = new AbortController();
    abortRef.current = controller;

    try {
      await generateStoryStream(
        project.id,
        {
          prompt: trimmedPrompt,
          length,
          target_words: clampedTargetWords,
          ...(resumeFromScene ? { resume_from_scene: resumeFromScene } : {}),
        },
        {
          onStatus: (ev) => {
            setStatusMessage(lang === "vi" ? ev.message_vi : ev.message_en);
            setStatusProgress(typeof ev.progress === "number" ? ev.progress : null);
            setActiveBeat(typeof ev.active_beat === "number" ? ev.active_beat : null);
          },
          onOutline: (ev) => {
            setOutlineBeats(ev.beats);
            if (ev.narrative_bridge) {
              setNarrativeBridge(ev.narrative_bridge);
            }
          },
          onSceneReplace: (ev) => {
            setStoryText(ev.full_text);
          },
          onChunk: (ev) => {
            setStoryText((prev) => prev + ev.text);
          },
          onDone: (ev) => {
            if (ev.project) {
              setStoryText(ev.project.story_text);
              setPromptText(ev.project.prompt_text);
              onProjectSynced(ev.project);
              void getStoryMemory(ev.project.id)
                .then((mem) => {
                  if (mem.outline?.length) setOutlineBeats(mem.outline);
                  if (mem.narrative_bridge) setNarrativeBridge(mem.narrative_bridge);
                  setCheckpointIndices(mem.checkpoints.map((cp) => cp.scene_index));
                })
                .catch(() => {});
            }
          },
          onError: (apiErr) => {
            onError(apiErr);
          },
        },
        controller.signal,
      );
    } catch (err) {
      if ((err as Error).name !== "AbortError") {
        onError(err instanceof ApiError ? err : String(err));
      }
    } finally {
      abortRef.current = null;
      setIsGenerating(false);
      setStatusMessage(null);
      setStatusProgress(null);
      setActiveBeat(null);
    }
  };

  const handleNextNarrator = async () => {
    if (isGenerating) return;
    if (promptTimerRef.current) window.clearTimeout(promptTimerRef.current);
    if (storyTimerRef.current) window.clearTimeout(storyTimerRef.current);
    if (targetWordsTimerRef.current) window.clearTimeout(targetWordsTimerRef.current);

    const pending: ProjectUpdatePayload = {};
    if (promptText !== project.prompt_text) pending.prompt_text = promptText;
    if (storyText !== project.story_text) pending.story_text = storyText;
    if (clampedTargetWords !== project.target_words) pending.target_words = clampedTargetWords;
    if (Object.keys(pending).length > 0) {
      await onUpdateProject(pending);
    }
    await onNextStep();
  };

  const progressBarColor = wordPct >= 85 ? "bg-sunny-hover" : "bg-periwinkle";

  return (
    <div className="space-y-6">
      {/* Segmented Pill Switch */}
      <div className="flex justify-center">
        <div
          role="tablist"
          aria-label="Story input mode"
          className="inline-flex flex-wrap items-center p-1.5 rounded-full bg-card border border-warm-border shadow-soft gap-1"
        >
          <button
            type="button"
            role="tab"
            aria-selected={storySource === "ai"}
            onClick={() => handleSwitchSource("ai")}
            className={`min-h-[48px] px-6 py-2.5 rounded-full text-base font-bold inline-flex items-center gap-2 transition-all ${
              storySource === "ai"
                ? "bg-sunny text-ink shadow-sm"
                : "text-ink-muted hover:text-ink"
            }`}
          >
            <Sparkles className="w-5 h-5" />
            <span>{t("story.tabAi")}</span>
          </button>

          <button
            type="button"
            role="tab"
            aria-selected={storySource === "paste"}
            onClick={() => handleSwitchSource("paste")}
            className={`min-h-[48px] px-6 py-2.5 rounded-full text-base font-bold inline-flex items-center gap-2 transition-all ${
              storySource === "paste"
                ? "bg-sunny text-ink shadow-sm"
                : "text-ink-muted hover:text-ink"
            }`}
          >
            <ClipboardPaste className="w-5 h-5" />
            <span>{t("story.tabPaste")}</span>
          </button>
        </div>
      </div>

      {/* 12-Column Responsive Workspace (Paste mode expands editor to full width) */}
      <div className={storySource === "paste" ? "max-w-4xl mx-auto" : "grid grid-cols-12 gap-6 items-start"}>
        {/* Left Column (5 cols): Prompt & Voice Card (hidden in Paste mode) */}
        {storySource === "ai" && (
        <section className="col-span-12 lg:col-span-5 bg-card border border-warm-border rounded-2xl p-6 shadow-soft flex flex-col gap-5">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-xl font-bold text-ink">{t("story.promptTitle")}</h2>
            <span className="px-3 py-1 rounded-full bg-periwinkle-bg text-periwinkle-text text-xs font-bold">
              {t("story.localLlmBadge")}
            </span>
          </div>

          <div className="flex flex-col gap-2">
            <label htmlFor="story-prompt" className="text-sm sm:text-base font-bold text-ink">
              {t("story.promptLabel")}
            </label>
            <textarea
              id="story-prompt"
              rows={4}
              value={promptText}
              onChange={(e) => handlePromptChange(e.target.value)}
              placeholder={t("story.promptPlaceholder")}
              className="w-full rounded-xl bg-canvas border border-warm-border p-4 text-base text-ink placeholder:text-ink-muted focus:outline-none focus:ring-2 focus:ring-periwinkle resize-y"
            />
          </div>

          {/* Offline Voice Input (faster-whisper) — soft secondary periwinkle */}
          <button
            type="button"
            disabled={isTranscribing || isGenerating}
            onClick={handleToggleRecording}
            className={`w-full min-h-[46px] px-5 py-2.5 rounded-xl font-bold text-sm sm:text-base inline-flex items-center justify-center gap-2 transition-all ${
              isRecording
                ? "bg-coral text-white hover:opacity-95 shadow-soft"
                : "bg-periwinkle-bg text-periwinkle-text border border-periwinkle/30 hover:bg-periwinkle/15"
            } disabled:opacity-50 disabled:cursor-not-allowed`}
          >
            {isTranscribing ? (
              <>
                <Loader2 className="w-4 h-4 animate-spin" />
                <span>{t("story.transcribing")}</span>
              </>
            ) : isRecording ? (
              <>
                <span className="w-2.5 h-2.5 rounded-full bg-white animate-pulse" />
                <Square className="w-4 h-4 fill-current" />
                <span>
                  {t("story.stopRecording")} ({formatTimer(recordSeconds)})
                </span>
              </>
            ) : (
              <>
                <Mic className="w-4 h-4" />
                <span>{t("story.voiceInput")}</span>
              </>
            )}
          </button>

          {/* Target Story Length Chips */}
          <div className="flex flex-col gap-2">
            <span className="text-sm sm:text-base font-bold text-ink">{t("story.targetLength")}</span>
            <div className="grid grid-cols-3 gap-2">
              {(["short", "medium", "long"] as const).map((opt) => {
                const active = length === opt;
                const labelKey =
                  opt === "short"
                    ? "story.lengthShort"
                    : opt === "medium"
                      ? "story.lengthMedium"
                      : "story.lengthLong";
                return (
                  <button
                    key={opt}
                    type="button"
                    onClick={() => {
                      const nextWords = PRESET_WORDS[opt];
                      setLength(opt);
                      setTargetWords(nextWords);
                      void flushTargetWordsSave(nextWords);
                    }}
                    className={`min-h-[44px] px-2.5 py-2 rounded-xl text-xs sm:text-sm font-bold border transition-all text-center ${
                      active && targetWords === PRESET_WORDS[opt]
                        ? "bg-sunny border-sunny-hover text-ink shadow-sm"
                        : "bg-canvas border-warm-border text-ink-muted hover:text-ink hover:bg-hero"
                    }`}
                  >
                    {t(labelKey)}
                  </button>
                );
              })}
            </div>
            <div className="flex flex-col gap-1.5 pt-1">
              <label htmlFor="target-words-input" className="text-xs sm:text-sm font-semibold text-ink-secondary">
                {t("story.customWordsLabel")}
              </label>
              <div className="flex items-center gap-2">
                <input
                  id="target-words-input"
                  type="number"
                  min={300}
                  max={100000}
                  step={500}
                  value={targetWords}
                  onChange={(e) => {
                    const parsed = Number(e.target.value);
                    const nextVal = Number.isFinite(parsed) ? parsed : 2500;
                    setTargetWords(nextVal);
                    setLength(nextVal === 1000 ? "short" : nextVal === 4500 ? "long" : "medium");
                    scheduleTargetWordsSave(nextVal);
                  }}
                  onBlur={() => void flushTargetWordsSave(targetWords)}
                  className="w-32 min-h-[44px] rounded-xl bg-canvas border border-warm-border px-3.5 py-2 text-base font-bold text-ink focus:outline-none focus:ring-2 focus:ring-periwinkle"
                />
                <span className="text-sm font-semibold text-ink-muted">{t("story.targetWordsUnit")}</span>
              </div>
              <p className="text-xs text-ink-muted">{t("story.customWordsHint")}</p>
            </div>
          </div>

          {/* Primary Generate / Live Progress + Cancel */}
          <div className="space-y-2.5 pt-1">
            {isGenerating ? (
              <div className="rounded-xl bg-hero border border-hero-border p-3.5 space-y-2.5">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2 min-w-0">
                    <Loader2 className="w-4 h-4 animate-spin text-periwinkle-text shrink-0" />
                    <span className="text-sm font-bold text-ink truncate">
                      {statusMessage || t("story.generating")}
                    </span>
                  </div>
                  {statusProgress !== null && (
                    <span className="text-xs font-bold text-ink-muted shrink-0">
                      {Math.round(statusProgress)}%
                    </span>
                  )}
                </div>
                {statusProgress !== null && (
                  <div className="w-full h-2 rounded-full bg-card border border-warm-border overflow-hidden">
                    <div
                      className="h-full bg-periwinkle transition-all duration-300"
                      style={{ width: `${Math.max(4, Math.min(100, statusProgress))}%` }}
                    />
                  </div>
                )}
                <button
                  type="button"
                  onClick={() => void handleCancelGenerate()}
                  className="w-full min-h-[44px] px-4 rounded-xl bg-coral-bg border border-coral text-coral-text font-bold text-sm inline-flex items-center justify-center gap-2 hover:opacity-90 transition-opacity"
                >
                  <XCircle className="w-4 h-4" />
                  <span>{t("story.cancelBtn")}</span>
                </button>
              </div>
            ) : (
              <button
                type="button"
                disabled={!promptText.trim()}
                onClick={() => void handleGenerate()}
                className="w-full min-h-[50px] px-6 py-3 rounded-xl font-bold text-base sm:text-lg inline-flex items-center justify-center gap-2.5 transition-all shadow-soft bg-sunny hover:bg-sunny-hover text-ink disabled:opacity-45 disabled:cursor-not-allowed"
              >
                <Sparkles className="w-5 h-5" />
                <span>{t("story.generateBtn")}</span>
              </button>
            )}
            <p className="text-xs text-ink-muted text-center">{t("story.ollamaHint")}</p>
          </div>
        </section>
        )}

        {/* Right Column (7 cols, or full width in Paste mode): Story Editor Card */}
        <section
          className={`${
            storySource === "paste" ? "w-full" : "col-span-12 lg:col-span-7"
          } bg-card border border-warm-border rounded-2xl p-6 shadow-soft flex flex-col gap-4`}
        >
          {wasCancelled && (
            <div className="rounded-xl bg-hero border border-sunny-hover px-4 py-2.5 text-sm font-semibold text-ink flex items-center justify-between gap-2">
              <span>{t("story.cancelledNotice")}</span>
            </div>
          )}
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2.5">
              <BookOpen className="w-5 h-5 text-periwinkle" />
              <h2 className="text-xl font-bold text-ink">{t("story.editorTitle")}</h2>
            </div>
            <div className="flex items-center gap-2">
              {totalTokens > 0 && (
                <span className="px-3 py-1 rounded-full bg-periwinkle-bg text-periwinkle-text text-xs font-bold">
                  {totalTokens.toLocaleString()} {t("story.tokensUsed")}
                </span>
              )}
              <span className="text-sm text-ink-muted">{t("story.readingMode")}</span>
            </div>
          </div>

          {outlineBeats.length > 0 && (
            <div className="rounded-xl bg-hero border border-hero-border overflow-hidden">
              <button
                type="button"
                onClick={() => setOutlineOpen((prev) => !prev)}
                className="w-full px-4 py-2.5 flex items-center justify-between gap-2 text-left hover:bg-canvas/50 transition-colors"
              >
                <div className="flex items-center gap-2">
                  <ListOrdered className="w-4 h-4 text-periwinkle shrink-0" />
                  <span className="text-sm font-bold text-ink">{t("story.outlineTitle")}</span>
                  <span className="px-2 py-0.5 rounded-full bg-card border border-warm-border text-xs font-bold text-ink-secondary">
                    {outlineBeats.length} {t("story.outlineScenes")}
                  </span>
                </div>
                <span className="inline-flex items-center gap-1 text-xs font-bold text-ink-muted">
                  {outlineOpen ? (
                    <>
                      <span>{t("story.outlineHide")}</span>
                      <ChevronUp className="w-4 h-4" />
                    </>
                  ) : (
                    <>
                      <span>{t("story.outlineShow")}</span>
                      <ChevronDown className="w-4 h-4" />
                    </>
                  )}
                </span>
              </button>

              {outlineOpen && (
                <div className="px-4 pb-3 pt-1.5 space-y-2 border-t border-hero-border">
                  {narrativeBridge && (
                    <div className="rounded-lg bg-periwinkle-bg/70 border border-periwinkle/30 px-3 py-2 text-xs text-ink-secondary">
                      <span className="font-bold text-periwinkle-text">{t("story.narrativeBridgeLabel")}: </span>
                      <span>{narrativeBridge}</span>
                    </div>
                  )}
                  <ol className="space-y-1.5">
                    {outlineBeats.map((beat) => {
                      const isActive = isGenerating && activeBeat === beat.index;
                      const isDone =
                        !isGenerating || (activeBeat !== null && beat.index < activeBeat);
                      const hasCheckpoint = !isGenerating && checkpointIndices.includes(beat.index);
                      return (
                        <li
                          key={beat.index}
                          className={`flex items-start gap-2.5 rounded-lg px-2.5 py-1.5 text-sm transition-colors ${
                            isActive
                              ? "bg-sunny/35 text-ink font-semibold"
                              : isDone
                                ? "text-ink-secondary"
                                : "text-ink-muted"
                          }`}
                        >
                          <span className="font-bold text-xs mt-0.5 shrink-0 w-5 text-periwinkle">
                            {beat.index}.
                          </span>
                          <span className="flex-1 leading-snug">{beat.summary}</span>
                          {isActive && (
                            <span className="px-2 py-0.5 rounded-full bg-sunny text-ink text-[11px] font-bold shrink-0">
                              {t("story.outlineWriting")}
                            </span>
                          )}
                          {!isActive && isDone && !hasCheckpoint && (
                            <span className="px-2 py-0.5 rounded-full bg-card border border-warm-border text-ink-muted text-[11px] font-semibold shrink-0">
                              {t("story.outlineDone")}
                            </span>
                          )}
                          {hasCheckpoint && (
                            <button
                              type="button"
                              onClick={() => void handleGenerate(beat.index)}
                              className="px-2.5 py-0.5 rounded-full bg-card hover:bg-sunny/40 border border-warm-border text-ink text-[11px] font-bold inline-flex items-center gap-1 shrink-0 transition-colors"
                              title={t("story.retryFromHere")}
                            >
                              <RotateCcw className="w-3 h-3" />
                              <span>{t("story.retryFromHere")}</span>
                            </button>
                          )}
                        </li>
                      );
                    })}
                  </ol>
                </div>
              )}
            </div>
          )}

          <textarea
            aria-label={t("story.editorTitle")}
            rows={13}
            value={storyText}
            onChange={(e) => handleStoryChange(e.target.value)}
            placeholder={t("story.editorPlaceholder")}
            className="w-full rounded-xl bg-canvas border border-warm-border p-5 text-lg text-ink leading-relaxed placeholder:text-ink-muted focus:outline-none focus:ring-2 focus:ring-periwinkle resize-y"
          />

          {showLongNotice && (
            <div
              role="status"
              className="rounded-xl bg-hero border border-sunny-hover px-4 py-3 text-sm font-semibold text-ink-secondary"
            >
              {t("story.longStoryNotice")}
            </div>
          )}

          {/* Bottom Bar: Word Counter + Progress + Next: Narrator */}
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pt-3 border-t border-warm-border">
            <div className="flex flex-col gap-1.5 min-w-[240px]">
              <div className="flex items-center justify-between text-sm font-bold">
                <span className="text-ink">
                  {wordCount.toLocaleString()} / {clampedTargetWords.toLocaleString()} {t("dashboard.wordsUnit")}
                </span>
                <span className="text-ink-muted">{wordPct}%</span>
              </div>
              <div className="w-full h-3 rounded-full bg-hero overflow-hidden border border-warm-border">
                <div
                  className={`h-full rounded-full transition-all duration-300 ${progressBarColor}`}
                  style={{ width: `${wordPct}%` }}
                />
              </div>
            </div>

            <button
              type="button"
              disabled={isGenerating}
              onClick={handleNextNarrator}
              className="min-h-[48px] px-7 py-3 rounded-xl bg-sunny hover:bg-sunny-hover text-ink font-bold text-base inline-flex items-center justify-center gap-2 transition-all shadow-soft shrink-0 disabled:opacity-45 disabled:cursor-not-allowed"
            >
              <span>{t("story.nextNarrator")}</span>
              <ArrowRight className="w-4 h-4" />
            </button>
          </div>
        </section>
      </div>
    </div>
  );
}
