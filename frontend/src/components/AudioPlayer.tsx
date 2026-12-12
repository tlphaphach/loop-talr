import { useEffect, useRef, useState } from "react";
import { Pause, Play } from "lucide-react";

interface Props {
  src: string;
  autoPlay?: boolean;
  compact?: boolean;
  className?: string;
}

function formatTime(sec: number): string {
  if (!Number.isFinite(sec) || sec < 0) return "0:00";
  const whole = Math.floor(sec);
  const mins = Math.floor(whole / 60);
  const rem = whole % 60;
  return `${mins}:${String(rem).padStart(2, "0")}`;
}

/**
 * Warm Storybook Studio audio player replacing raw browser-default <audio> chrome.
 */
export function AudioPlayer({ src, autoPlay = false, compact = false, className = "" }: Props) {
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const [playing, setPlaying] = useState(false);
  const [currentTime, setCurrentTime] = useState(0);
  const [duration, setDuration] = useState(0);

  useEffect(() => {
    setPlaying(false);
    setCurrentTime(0);
    setDuration(0);
    const el = audioRef.current;
    if (el && autoPlay) {
      el.play().catch(() => {
        // Ignore autoplay policy rejections
      });
    }
  }, [src, autoPlay]);

  const togglePlay = () => {
    const el = audioRef.current;
    if (!el) return;
    if (el.paused) {
      el.play().catch(() => {});
    } else {
      el.pause();
    }
  };

  const handleSeek = (e: React.MouseEvent<HTMLDivElement>) => {
    const el = audioRef.current;
    if (!el || !duration) return;
    const rect = e.currentTarget.getBoundingClientRect();
    const ratio = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
    el.currentTime = ratio * duration;
    setCurrentTime(el.currentTime);
  };

  const pct = duration > 0 ? Math.min(100, Math.max(0, (currentTime / duration) * 100)) : 0;

  return (
    <div
      className={`flex items-center gap-3 rounded-xl bg-card border border-warm-border shadow-soft ${
        compact ? "px-3 py-1.5 min-w-[240px]" : "px-4 py-2.5 w-full sm:w-auto sm:min-w-[320px]"
      } ${className}`}
    >
      <audio
        ref={audioRef}
        src={src}
        preload="metadata"
        onPlay={() => setPlaying(true)}
        onPause={() => setPlaying(false)}
        onEnded={() => setPlaying(false)}
        onTimeUpdate={(e) => setCurrentTime(e.currentTarget.currentTime)}
        onLoadedMetadata={(e) => setDuration(e.currentTarget.duration || 0)}
        onDurationChange={(e) => setDuration(e.currentTarget.duration || 0)}
      />

      <button
        type="button"
        onClick={togglePlay}
        aria-label={playing ? "Pause audio" : "Play audio"}
        className={`${
          compact ? "w-8 h-8" : "w-10 h-10"
        } rounded-full bg-sunny hover:bg-sunny-hover text-ink flex items-center justify-center shrink-0 shadow-sm transition-colors`}
      >
        {playing ? (
          <Pause className={compact ? "w-3.5 h-3.5 fill-current" : "w-4 h-4 fill-current"} />
        ) : (
          <Play className={`${compact ? "w-3.5 h-3.5" : "w-4 h-4"} fill-current ml-0.5`} />
        )}
      </button>

      <div
        role="slider"
        tabIndex={0}
        aria-label="Audio progress"
        aria-valuemin={0}
        aria-valuemax={Math.round(duration)}
        aria-valuenow={Math.round(currentTime)}
        onClick={handleSeek}
        onKeyDown={(e) => {
          const el = audioRef.current;
          if (!el || !duration) return;
          if (e.key === "ArrowRight") {
            el.currentTime = Math.min(duration, el.currentTime + 5);
          } else if (e.key === "ArrowLeft") {
            el.currentTime = Math.max(0, el.currentTime - 5);
          }
        }}
        className="flex-1 h-2.5 rounded-full bg-hero border border-warm-border overflow-hidden cursor-pointer relative min-w-[90px]"
      >
        <div
          className="h-full bg-sunny-hover rounded-full transition-all duration-100"
          style={{ width: `${pct}%` }}
        />
      </div>

      <span className="text-xs font-bold text-ink-muted tabular-nums whitespace-nowrap shrink-0">
        {formatTime(currentTime)} / {formatTime(duration)}
      </span>
    </div>
  );
}
