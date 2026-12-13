import { useEffect, useRef, useState } from "react";
import { Bell, Play, X } from "lucide-react";
import { getStickerAssetUrl } from "../api/client";
import { useI18n } from "../i18n/I18nContext";
import type { FontFamily, StickerItem, VideoTemplateConfig } from "../types";

interface Props {
  projectId: string;
  videoSrc: string;
  thumbnailSrc?: string | null;
  config: VideoTemplateConfig;
  selectedStickerId?: string | null;
  onSelectSticker?: (id: string | null) => void;
  onUpdateSticker?: (id: string, patch: Partial<StickerItem>) => void;
  onDeleteSticker?: (sticker: StickerItem) => void;
}

const FONT_CSS_MAP: Record<FontFamily, string> = {
  baloo2: '"LoopTalrBaloo2", "Be Vietnam Pro", sans-serif',
  be_vietnam_pro: '"LoopTalrBeVietnamPro", "Be Vietnam Pro", sans-serif',
  nunito: '"LoopTalrNunito", "Be Vietnam Pro", sans-serif',
  patrick_hand: '"LoopTalrPatrickHand", "Be Vietnam Pro", cursive, sans-serif',
  playfair: '"LoopTalrPlayfair", Georgia, serif',
};

const VIDEO_EXTS = new Set([".mp4", ".webm", ".mov"]);

function isVideoAsset(filename: string | null | undefined): boolean {
  if (!filename) return false;
  const dot = filename.lastIndexOf(".");
  if (dot < 0) return false;
  return VIDEO_EXTS.has(filename.slice(dot).toLowerCase());
}

export function TemplatePreviewCanvas({
  projectId,
  videoSrc,
  thumbnailSrc,
  config,
  selectedStickerId,
  onSelectSticker,
  onUpdateSticker,
  onDeleteSticker,
}: Props) {
  const { t } = useI18n();
  const [tab, setTab] = useState<"main" | "thumb">("main");
  const [subActive, setSubActive] = useState(false);
  const canvasRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!thumbnailSrc && tab === "thumb") {
      setTab("main");
    }
  }, [thumbnailSrc, tab]);

  useEffect(() => {
    if (!selectedStickerId || !onDeleteSticker) return;
    const onKeyDown = (ev: KeyboardEvent) => {
      if (ev.key !== "Delete" && ev.key !== "Backspace") return;
      const target = ev.target as HTMLElement | null;
      const tag = target?.tagName?.toUpperCase();
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || target?.isContentEditable) {
        return;
      }
      const match = (config.stickers || []).find((s) => s.id === selectedStickerId);
      if (match) {
        ev.preventDefault();
        onDeleteSticker(match);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [selectedStickerId, onDeleteSticker, config.stickers]);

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

  const startDragSticker = (
    e: React.PointerEvent,
    sticker: StickerItem,
    mode: "move" | "resize",
  ) => {
    if (!onUpdateSticker || !canvasRef.current) return;
    e.stopPropagation();
    e.preventDefault();
    onSelectSticker?.(sticker.id);

    const rect = canvasRef.current.getBoundingClientRect();
    const startX = e.clientX;
    const startY = e.clientY;
    const origXPct = sticker.x_pct;
    const origYPct = sticker.y_pct;
    const origWidthPct = sticker.width_pct;

    const onMove = (ev: PointerEvent) => {
      const dxPct = ((ev.clientX - startX) / Math.max(1, rect.width)) * 100;
      const dyPct = ((ev.clientY - startY) / Math.max(1, rect.height)) * 100;
      if (mode === "move") {
        const nx = Math.max(2, Math.min(98, Number((origXPct + dxPct).toFixed(1))));
        const ny = Math.max(2, Math.min(98, Number((origYPct + dyPct).toFixed(1))));
        onUpdateSticker(sticker.id, { x_pct: nx, y_pct: ny });
      } else {
        const nw = Math.max(5, Math.min(60, Number((origWidthPct + dxPct * 1.4).toFixed(1))));
        onUpdateSticker(sticker.id, { width_pct: nw });
      }
    };

    const onUp = () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
    };

    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
  };

  const bgStyle =
    config.bg_fill_mode === "solid"
      ? { backgroundColor: config.bg_solid_color || "#FDE4EA" }
      : { backgroundColor: "#000000" };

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

      <div
        ref={canvasRef}
        onClick={() => onSelectSticker?.(null)}
        style={tab === "main" ? bgStyle : { backgroundColor: "#000000" }}
        className="relative aspect-video max-h-[440px] w-full overflow-hidden rounded-2xl border border-warm-border select-none"
      >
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

            {/* Interactive Canvas Stickers */}
            {config.enabled &&
              (config.stickers || []).map((st) => {
                const isSelected = selectedStickerId === st.id;
                const previewFontPx = Math.max(10, Math.round(st.font_size * 0.36));
                const shapeClass =
                  st.shape === "pill"
                    ? "rounded-full px-3 py-1.5"
                    : st.shape === "rounded_rect"
                    ? "rounded-xl px-3 py-1.5"
                    : st.shape === "circle"
                    ? "rounded-full aspect-square flex items-center justify-center p-2"
                    : "px-1 py-0.5";

                return (
                  <div
                    key={st.id}
                    onPointerDown={(e) => startDragSticker(e, st, "move")}
                    onClick={(e) => {
                      e.stopPropagation();
                      onSelectSticker?.(st.id);
                    }}
                    style={{
                      left: `${st.x_pct}%`,
                      top: `${st.y_pct}%`,
                      width: `${st.width_pct}%`,
                      opacity: st.opacity,
                      transform: `translate(-50%, -50%) rotate(${st.rotation}deg)`,
                    }}
                    className={`absolute z-20 cursor-move transition-shadow ${
                      isSelected
                        ? "ring-2 ring-sunny ring-offset-1 ring-offset-transparent shadow-lg"
                        : "hover:ring-1 hover:ring-white/70"
                    }`}
                  >
                    <div
                      style={{ transform: st.mirror ? "scaleX(-1)" : undefined }}
                      className="w-full"
                    >
                      {st.kind === "text" ? (
                        <div
                          className={`w-full text-center font-bold leading-tight whitespace-pre-wrap break-words ${shapeClass}`}
                          style={{
                            fontFamily: FONT_CSS_MAP[st.font_family] || FONT_CSS_MAP.baloo2,
                            fontSize: `${previewFontPx}px`,
                            color: st.text_color || "#5C1624",
                            backgroundColor:
                              st.shape === "none" ? "transparent" : st.sticker_color || "#C9A6AC",
                          }}
                        >
                          {st.text || t("background.stickerDefaultText")}
                        </div>
                      ) : st.asset_filename ? (
                        st.kind === "gif" && isVideoAsset(st.asset_filename) ? (
                          <video
                            src={getStickerAssetUrl(projectId, st.asset_filename)}
                            autoPlay
                            loop
                            muted
                            playsInline
                            className="w-full h-auto block pointer-events-none rounded-lg"
                          />
                        ) : (
                          <img
                            src={getStickerAssetUrl(projectId, st.asset_filename)}
                            alt="Sticker"
                            draggable={false}
                            className="w-full h-auto block pointer-events-none"
                          />
                        )
                      ) : null}
                    </div>

                    {isSelected && onDeleteSticker && (
                      <button
                        type="button"
                        onPointerDown={(e) => e.stopPropagation()}
                        onClick={(e) => {
                          e.stopPropagation();
                          onDeleteSticker(st);
                        }}
                        title={t("background.deleteSticker")}
                        aria-label={t("background.deleteSticker")}
                        className="absolute -top-2.5 -right-2.5 z-30 w-5 h-5 rounded-full bg-coral text-white border border-white flex items-center justify-center shadow hover:scale-110 transition-transform"
                      >
                        <X className="w-3 h-3" />
                      </button>
                    )}

                    {isSelected && onUpdateSticker && (
                      <div
                        onPointerDown={(e) => startDragSticker(e, st, "resize")}
                        title="Resize"
                        className="absolute -bottom-1.5 -right-1.5 w-3.5 h-3.5 rounded-full bg-sunny border-2 border-ink cursor-nwse-resize shadow"
                      />
                    )}
                  </div>
                );
              })}

            {/* Bottom-Right English Subscribe Badge */}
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
