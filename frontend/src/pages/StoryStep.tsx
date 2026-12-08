import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowRight,
  BookOpen,
  ClipboardPaste,
  Loader2,
  Mic,
  Sparkles,
  Square,
} from "lucide-react";
import {
  ApiError,
  generateStoryStream,
  transcribeStoryAudio,
} from "../api/client";
import { useI18n } from "../i18n/I18nContext";
import type {
  Project,
  ProjectUpdatePayload,
  StoryLength,
  StorySource,
} from "../types";

const MAX_WORDS = 5000;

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
  const [length, setLength] = useState<StoryLength>("medium");

  const [isGenerating, setIsGenerating] = useState(false);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [statusProgress, setStatusProgress] = useState<number | null>(null);

  const [isRecording, setIsRecording] = useState(false);
  const [recordSeconds, setRecordSeconds] = useState(0);
  const [isTranscribing, setIsTranscribing] = useState(false);

  const abortRef = useRef<AbortController | null>(null);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const mediaStreamRef = useRef<MediaStream | null>(null);
  const audioChunksRef = useRef<Blob[]>([]);
  const promptTimerRef = useRef<number | null>(null);
  const storyTimerRef = useRef<number | null>(null);
  const promptTextRef = useRef(promptText);
  promptTextRef.current = promptText;

  // Sync local state when switching between projects
  useEffect(() => {
    setStorySource(project.story_source);
    setPromptText(project.prompt_text);
    setStoryText(project.story_text);
  }, [project.id]);

  // Cleanup timers and active streams on unmount
  useEffect(() => {
    return () => {
      if (promptTimerRef.current) window.clearTimeout(promptTimerRef.current);
      if (storyTimerRef.current) window.clearTimeout(storyTimerRef.current);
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
  const wordPct = Math.min(100, Math.round((wordCount / MAX_WORDS) * 100));
  const overLimit = wordCount > MAX_WORDS;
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
      if (countWords(nextStory) > MAX_WORDS) return;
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

  const handleGenerate = async () => {
    if (isGenerating) {
      abortRef.current?.abort();
      setIsGenerating(false);
      setStatusMessage(null);
      setStatusProgress(null);
      return;
    }

    const trimmedPrompt = promptText.trim();
    if (!trimmedPrompt) return;

    if (promptTimerRef.current) window.clearTimeout(promptTimerRef.current);
    if (storyTimerRef.current) window.clearTimeout(storyTimerRef.current);

    onError(null);
    setIsGenerating(true);
    setStatusMessage(t("story.generating"));
    setStatusProgress(5);
    setStoryText("");

    const controller = new AbortController();
    abortRef.current = controller;

    try {
      await generateStoryStream(
        project.id,
        { prompt: trimmedPrompt, length },
        {
          onStatus: (ev) => {
            setStatusMessage(lang === "vi" ? ev.message_vi : ev.message_en);
            setStatusProgress(typeof ev.progress === "number" ? ev.progress : null);
          },
          onChunk: (ev) => {
            setStoryText((prev) => prev + ev.text);
          },
          onDone: (ev) => {
            if (ev.project) {
              setStoryText(ev.project.story_text);
              setPromptText(ev.project.prompt_text);
              onProjectSynced(ev.project);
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
    }
  };

  const handleNextNarrator = async () => {
    if (isGenerating || overLimit) return;
    if (promptTimerRef.current) window.clearTimeout(promptTimerRef.current);
    if (storyTimerRef.current) window.clearTimeout(storyTimerRef.current);

    const pending: ProjectUpdatePayload = {};
    if (promptText !== project.prompt_text) pending.prompt_text = promptText;
    if (storyText !== project.story_text) pending.story_text = storyText;
    if (Object.keys(pending).length > 0) {
      await onUpdateProject(pending);
    }
    await onNextStep();
  };

  const progressBarColor = overLimit
    ? "bg-coral"
    : wordPct >= 85
      ? "bg-sunny-hover"
      : "bg-periwinkle";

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

      {/* 12-Column Responsive Workspace */}
      <div className="grid grid-cols-12 gap-6 items-start">
        {/* Left Column (5 cols): Prompt & Voice Card */}
        <section
          className={`col-span-12 lg:col-span-5 bg-card border border-warm-border rounded-2xl p-6 shadow-soft flex flex-col gap-5 transition-opacity ${
            storySource === "paste" ? "opacity-55 pointer-events-none select-none" : ""
          }`}
        >
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-xl font-bold text-ink">{t("story.promptTitle")}</h2>
            <span className="px-3 py-1 rounded-full bg-hero border border-hero-border text-ink-secondary text-xs font-bold">
              {t("story.localLlmBadge")}
            </span>
          </div>

          {storySource === "paste" && (
            <div className="rounded-xl bg-hero border border-hero-border px-4 py-3 text-sm text-ink-secondary font-medium">
              {t("story.pasteHint")}
            </div>
          )}

          <div className="flex flex-col gap-2">
            <label htmlFor="story-prompt" className="text-base font-bold text-ink">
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

          {/* Offline Voice Input (faster-whisper) */}
          <button
            type="button"
            disabled={isTranscribing || isGenerating}
            onClick={handleToggleRecording}
            className={`w-full min-h-[48px] px-5 py-3 rounded-xl font-bold text-base inline-flex items-center justify-center gap-2.5 transition-all shadow-soft ${
              isRecording
                ? "bg-coral text-white hover:opacity-95"
                : "bg-periwinkle text-white hover:opacity-95"
            } disabled:opacity-50 disabled:cursor-not-allowed`}
          >
            {isTranscribing ? (
              <>
                <Loader2 className="w-5 h-5 animate-spin" />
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
                <Mic className="w-5 h-5" />
                <span>{t("story.voiceInput")}</span>
              </>
            )}
          </button>

          {/* Target Story Length Chips */}
          <div className="flex flex-col gap-2">
            <span className="text-base font-bold text-ink">{t("story.targetLength")}</span>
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
                    onClick={() => setLength(opt)}
                    className={`min-h-[48px] px-2.5 py-2 rounded-xl text-sm font-bold border transition-all text-center ${
                      active
                        ? "bg-sunny border-sunny-hover text-ink shadow-sm"
                        : "bg-canvas border-warm-border text-ink-muted hover:text-ink hover:bg-hero"
                    }`}
                  >
                    {t(labelKey)}
                  </button>
                );
              })}
            </div>
          </div>

          {/* Primary Generate / Stop Button */}
          <div className="space-y-2 pt-1">
            <button
              type="button"
              disabled={!isGenerating && !promptText.trim()}
              onClick={handleGenerate}
              className={`w-full min-h-[52px] px-6 py-3.5 rounded-xl font-bold text-lg inline-flex items-center justify-center gap-2.5 transition-all shadow-soft ${
                isGenerating
                  ? "bg-coral-bg border border-coral text-coral-text hover:opacity-90"
                  : "bg-sunny hover:bg-sunny-hover text-ink"
              } disabled:opacity-45 disabled:cursor-not-allowed`}
            >
              {isGenerating ? (
                <>
                  <Loader2 className="w-5 h-5 animate-spin" />
                  <span>{statusMessage || t("story.stopBtn")}</span>
                </>
              ) : (
                <>
                  <Sparkles className="w-5 h-5" />
                  <span>{t("story.generateBtn")}</span>
                </>
              )}
            </button>
            {isGenerating && statusProgress !== null && (
              <div className="w-full h-2 rounded-full bg-hero overflow-hidden">
                <div
                  className="h-full bg-periwinkle transition-all duration-300"
                  style={{ width: `${Math.max(2, Math.min(100, statusProgress))}%` }}
                />
              </div>
            )}
            <p className="text-xs text-ink-muted text-center">{t("story.ollamaHint")}</p>
          </div>
        </section>

        {/* Right Column (7 cols): Story Editor Card */}
        <section className="col-span-12 lg:col-span-7 bg-card border border-warm-border rounded-2xl p-6 shadow-soft flex flex-col gap-4">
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

          <textarea
            aria-label={t("story.editorTitle")}
            rows={13}
            value={storyText}
            onChange={(e) => handleStoryChange(e.target.value)}
            placeholder={t("story.editorPlaceholder")}
            className="w-full rounded-xl bg-canvas border border-warm-border p-5 text-lg text-ink leading-relaxed placeholder:text-ink-muted focus:outline-none focus:ring-2 focus:ring-periwinkle resize-y"
          />

          {overLimit && (
            <div
              role="alert"
              className="rounded-xl bg-coral-bg border border-coral px-4 py-3 text-sm font-bold text-coral-text"
            >
              {t("story.wordLimitError")}
            </div>
          )}

          {/* Bottom Bar: Word Counter + Progress + Next: Narrator */}
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pt-3 border-t border-warm-border">
            <div className="flex flex-col gap-1.5 min-w-[240px]">
              <div className="flex items-center justify-between text-sm font-bold">
                <span className={overLimit ? "text-coral-text" : "text-ink"}>
                  {wordCount.toLocaleString()} / 5,000 {t("dashboard.wordsUnit")}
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
              disabled={isGenerating || overLimit}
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
