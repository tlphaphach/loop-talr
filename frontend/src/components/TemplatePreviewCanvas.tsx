import { useEffect, useState } from "react";
import { Bell, Play } from "lucide-react";
import { useI18n } from "../i18n/I18nContext";
import type { VideoTemplateConfig } from "../types";

interface Props {
  videoSrc: string;
  thumbnailSrc?: string | null;
  config: VideoTemplateConfig;
}

export function TemplatePreviewCanvas({ videoSrc, thumbnailSrc, config }: Props) {
  const { t } = useI18n();
  const [tab, setTab] = useState<"main" | "thumb">("main");
  const [subActive, setSubActive] = useState(false);

  useEffect(() => {
    if (!thumbnailSrc && tab === "thumb") {
      setTab("main");
    }
  }, [thumbnailSrc, tab]);

  useEffect(() => {
    if (config.subscribe_style !== "state_toggle") {
      setSubActive(false);
      return;
    }
    const timer = window.setInterval(() => {
      setSubActive((prev) => !prev);
    }, 1600);
    return () => window.clearInterval(timer);
  }, [config.subscribe_style]);

  const channelPosClass =
    config.channel_position === "top_right"
      ? "top-3 right-3 text-right"
      : config.channel_position === "bottom_left"
      ? "bottom-3 left-3 text-left"
      : "top-3 left-3 text-left";

  // Scale 1920px font size to ~640px preview container (~1/3)
  const previewFontPx = Math.max(12, Math.round(config.channel_font_size * 0.36));

  return (
    <div className="space-y-2.5">
      {thumbnailSrc && (
        <div className="inline-flex items-center rounded-xl bg-hero border border-warm-border p-1 gap-1">
          <button
            type="button"
            onClick={() => setTab("main")}
            className={`px-3 py-1.5 rounded-lg text-xs font-bold transition-colors ${
              tab === "main" ? "bg-sunny text-ink shadow-sm" : "text-ink-muted hover:text-ink"
            }`}
          >
            {t("background.previewTabMain")}
          </button>
          <button
            type="button"
            onClick={() => setTab("thumb")}
            className={`px-3 py-1.5 rounded-lg text-xs font-bold transition-colors ${
              tab === "thumb" ? "bg-sunny text-ink shadow-sm" : "text-ink-muted hover:text-ink"
            }`}
          >
            {t("background.previewTabThumb")}
          </button>
        </div>
      )}

      <div className="relative aspect-video max-h-[440px] w-full overflow-hidden rounded-2xl bg-black border border-warm-border">
        {tab === "thumb" && thumbnailSrc ? (
          <img
            src={thumbnailSrc}
            alt="Thumbnail Preview"
            className={`w-full h-full ${
              config.thumbnail_fit_mode === "cover" ? "object-cover" : "object-contain"
            }`}
          />
        ) : (
          <>
            {config.bg_fill_mode === "blur" && (
              <video
                key={`bg-${videoSrc}`}
                src={videoSrc}
                loop
                muted
                autoPlay
                playsInline
                aria-hidden="true"
                className="absolute inset-0 w-full h-full object-cover scale-110 pointer-events-none"
                style={{
                  filter: `blur(${Math.max(6, Math.round(config.blur_strength * 0.6))}px) brightness(0.88)`,
                }}
              />
            )}

            <video
              key={`fg-${videoSrc}`}
              src={videoSrc}
              loop
              muted
              autoPlay
              controls
              playsInline
              className="relative z-10 w-full h-full object-contain block"
            />

            {config.enabled && config.channel_name.trim() && (
              <div
                className={`absolute z-20 max-w-[52%] pointer-events-none font-bold leading-tight break-words ${channelPosClass}`}
                style={{
                  fontSize: `${previewFontPx}px`,
                  color: config.channel_text_color || "#FFFFFF",
                  WebkitTextStroke:
                    config.channel_stroke_width > 0
                      ? `${Math.max(1, Math.round(config.channel_stroke_width * 0.35))}px ${
                          config.channel_stroke_color || "#000000"
                        }`
                      : undefined,
                  textShadow: config.channel_shadow ? "0 2px 6px rgba(0,0,0,0.85)" : undefined,
                }}
              >
                {config.channel_name}
              </div>
            )}

            {config.enabled && config.subscribe_style !== "none" && (
              <div
                className={`absolute z-20 bottom-3 right-3 pointer-events-none select-none transition-transform duration-300 ${
                  config.subscribe_style === "bounce"
                    ? "animate-bounce"
                    : config.subscribe_style === "pulse"
                    ? "animate-pulse"
                    : ""
                }`}
                style={{ transform: `scale(${config.subscribe_scale})` }}
              >
                <div
                  className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full border text-xs font-bold text-white shadow-lg transition-colors duration-300 ${
                    subActive
                      ? "bg-neutral-800/95 border-white/40"
                      : "bg-red-600/95 border-white/70"
                  }`}
                >
                  {subActive ? (
                    <>
                      <Bell className="w-3.5 h-3.5" />
                      <span>Subscribed</span>
                    </>
                  ) : (
                    <>
                      <Play className="w-3.5 h-3.5 fill-white" />
                      <span>Subscribe</span>
                    </>
                  )}
                </div>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}
