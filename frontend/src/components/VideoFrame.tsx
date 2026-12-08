import type { ExportPreset } from "../types";

interface Props {
  src: string;
  aspectPreset?: ExportPreset;
  loop?: boolean;
  muted?: boolean;
  autoPlay?: boolean;
  controls?: boolean;
  className?: string;
}

/**
 * Strictly bounded video container (NFR-3).
 * Never allows video content to overflow or render outside its frame.
 */
export function VideoFrame({
  src,
  aspectPreset = "keep_original",
  loop = false,
  muted = false,
  autoPlay = false,
  controls = true,
  className = "",
}: Props) {
  const isVertical = aspectPreset === "tiktok_9_16";
  const frameClass = isVertical
    ? "aspect-[9/16] max-h-[440px] w-auto max-w-full mx-auto"
    : "aspect-video max-h-[440px] w-full";

  return (
    <div
      className={`relative overflow-hidden rounded-2xl bg-logo-dark border border-warm-border flex items-center justify-center ${frameClass} ${className}`}
    >
      <video
        key={src}
        src={src}
        loop={loop}
        muted={muted}
        autoPlay={autoPlay}
        controls={controls}
        playsInline
        className="w-full h-full object-contain block"
      />
    </div>
  );
}
