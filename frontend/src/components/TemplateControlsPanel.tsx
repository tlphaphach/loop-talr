import { useEffect, useRef, useState } from "react";
import {
  BookmarkPlus,
  Check,
  Copy,
  Film,
  FlipHorizontal2,
  Image as ImageIcon,
  Loader2,
  Sparkles,
  Trash2,
  Type,
  X,
} from "lucide-react";
import {
  applyBrandPreset,
  deleteBrandPreset,
  deleteStickerAsset,
  getPreferences,
  saveBrandPreset,
  uploadStickerAsset,
} from "../api/client";
import { useI18n } from "../i18n/I18nContext";
import type {
  ChannelPreset,
  FontFamily,
  StickerItem,
  StickerShape,
  SubscribeStyle,
  VideoTemplateConfig,
} from "../types";

export const DEFAULT_VIDEO_TEMPLATE: VideoTemplateConfig = {
  enabled: false,
  channel_name: "",
  bg_fill_mode: "blur",
  bg_solid_color: "#FDE4EA",
  blur_strength: 28,
  stickers: [],
  channel_position: "top_left",
  channel_font_size: 48,
  channel_text_color: "#FFFFFF",
  channel_stroke_color: "#000000",
  channel_stroke_width: 4,
  channel_shadow: true,
  channel_margin_x: 48,
  channel_margin_y: 40,
  subscribe_style: "state_toggle",
  subscribe_scale: 1.0,
  subscribe_margin_x: 48,
  subscribe_margin_y: 44,
  thumbnail_intro_enabled: true,
  thumbnail_intro_sec: 2.0,
  thumbnail_fit_mode: "cover",
  bgm_volume: 15,
  bgm_start_mode: "from_start",
};

interface Props {
  projectId: string;
  config: VideoTemplateConfig;
  selectedStickerId: string | null;
  onSelectSticker: (id: string | null) => void;
  onChange: (next: VideoTemplateConfig) => void;
  onDeleteSticker?: (sticker: StickerItem) => void;
  onError?: (msg: string) => void;
}

const BG_SWATCHES = ["#FDE4EA", "#FFF6E5", "#E8F4FD", "#EAF7EE", "#141428"];
const TEXT_SWATCHES = ["#5C1624", "#FFFFFF", "#101028", "#FFD820", "#E11D48"];
const STICKER_SWATCHES = ["#C9A6AC", "#FFD820", "#FFFFFF", "#101028", "#F472B6"];

const FONT_OPTIONS: Array<{ id: FontFamily; label: string }> = [
  { id: "baloo2", label: "Baloo 2 (Rounded)" },
  { id: "be_vietnam_pro", label: "Be Vietnam Pro" },
  { id: "nunito", label: "Nunito Black" },
  { id: "patrick_hand", label: "Patrick Hand" },
  { id: "playfair", label: "Playfair Display" },
];

export function TemplateControlsPanel({
  projectId,
  config,
  selectedStickerId,
  onSelectSticker,
  onChange,
  onDeleteSticker: onDeleteStickerProp,
  onError,
}: Props) {
  const { t } = useI18n();
  const [presets, setPresets] = useState<ChannelPreset[]>([]);
  const [presetName, setPresetName] = useState("");
  const [savedToast, setSavedToast] = useState(false);
  const [uploadingKind, setUploadingKind] = useState<"image" | "gif" | null>(null);
  const imgInputRef = useRef<HTMLInputElement | null>(null);
  const gifInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    let cancelled = false;
    getPreferences()
      .then((prefs) => {
        if (!cancelled && Array.isArray(prefs.channel_presets)) {
          setPresets(prefs.channel_presets as ChannelPreset[]);
        }
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, []);

  const stickers = config.stickers || [];
  const selectedSticker = stickers.find((s) => s.id === selectedStickerId) || null;
  const atLimit = stickers.length >= 8;

  const update = (patch: Partial<VideoTemplateConfig>) => {
    onChange({ ...config, ...patch });
  };

  const updateSticker = (id: string, patch: Partial<StickerItem>) => {
    const next = stickers.map((s) => (s.id === id ? { ...s, ...patch } : s));
    update({ stickers: next });
  };

  const handleAddTextSticker = () => {
    if (atLimit) return;
    const count = stickers.length;
    const item: StickerItem = {
      id: `stk_${Date.now()}`,
      kind: "text",
      x_pct: 17,
      y_pct: Math.min(82, 14 + count * 14),
      width_pct: 20,
      opacity: 1,
      rotation: 0,
      mirror: false,
      text: t("background.stickerDefaultText"),
      font_size: 38,
      font_family: "baloo2",
      text_color: "#5C1624",
      shape: "pill",
      sticker_color: "#C9A6AC",
    };
    update({ enabled: true, stickers: [...stickers, item] });
    onSelectSticker(item.id);
  };

  const handleUploadAssetSticker = async (file: File | undefined, expectKind: "image" | "gif") => {
    if (!file || atLimit) return;
    setUploadingKind(expectKind);
    try {
      const res = await uploadStickerAsset(projectId, file);
      const count = stickers.length;
      const item: StickerItem = {
        id: `stk_${Date.now()}`,
        kind: res.kind,
        x_pct: count % 2 === 0 ? 17 : 83,
        y_pct: Math.min(80, 32 + Math.floor(count / 2) * 22),
        width_pct: 20,
        opacity: 1,
        rotation: 0,
        mirror: false,
        asset_filename: res.asset_filename,
        text: "",
        font_size: 38,
        font_family: "baloo2",
        text_color: "#5C1624",
        shape: "none",
        sticker_color: "#C9A6AC",
      };
      update({ enabled: true, stickers: [...stickers, item] });
      onSelectSticker(item.id);
    } catch (err) {
      onError?.(err instanceof Error ? err.message : String(err));
    } finally {
      setUploadingKind(null);
      if (imgInputRef.current) imgInputRef.current.value = "";
      if (gifInputRef.current) gifInputRef.current.value = "";
    }
  };

  const handleDuplicateSticker = (st: StickerItem) => {
    if (atLimit) return;
    const copy: StickerItem = {
      ...st,
      id: `stk_${Date.now()}`,
      x_pct: Math.min(95, Number((st.x_pct + 3).toFixed(1))),
      y_pct: Math.min(95, Number((st.y_pct + 3).toFixed(1))),
    };
    update({ stickers: [...stickers, copy] });
    onSelectSticker(copy.id);
  };

  const handleDeleteSticker = async (st: StickerItem) => {
    if (onDeleteStickerProp) {
      onDeleteStickerProp(st);
      return;
    }
    const remaining = stickers.filter((s) => s.id !== st.id);
    update({ stickers: remaining });
    if (selectedStickerId === st.id) {
      onSelectSticker(remaining[0]?.id ?? null);
    }
    if (st.asset_filename) {
      const stillReferenced = remaining.some((s) => s.asset_filename === st.asset_filename);
      if (!stillReferenced) {
        try {
          await deleteStickerAsset(projectId, st.asset_filename);
        } catch {
          // ignore cleanup errors
        }
      }
    }
  };

  const handleSavePreset = async () => {
    const name = presetName.trim() || stickers.find((s) => s.kind === "text")?.text.trim() || "Brand";
    try {
      const res = await saveBrandPreset(projectId, name, config);
      setPresets(res.presets);
      setPresetName("");
      setSavedToast(true);
      window.setTimeout(() => setSavedToast(false), 1800);
    } catch (err) {
      onError?.(err instanceof Error ? err.message : String(err));
    }
  };

  const handleApplyPreset = async (presetId: string) => {
    try {
      const tpl = await applyBrandPreset(projectId, presetId);
      onChange(tpl);
      onSelectSticker(tpl.stickers?.[0]?.id ?? null);
    } catch (err) {
      onError?.(err instanceof Error ? err.message : String(err));
    }
  };

  const handleDeletePreset = async (presetId: string) => {
    try {
      const res = await deleteBrandPreset(presetId);
      setPresets(res.presets);
    } catch {
      // ignore
    }
  };

  return (
    <section className="bg-card border border-warm-border rounded-2xl p-6 shadow-soft space-y-4">
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-start gap-2.5">
          <div className="w-9 h-9 rounded-xl bg-sunny flex items-center justify-center shrink-0 mt-0.5">
            <Sparkles className="w-4 h-4 text-ink" />
          </div>
          <div>
            <h2 className="text-lg font-bold text-ink">{t("background.templateToggleTitle")}</h2>
            <p className="text-xs text-ink-muted">{t("background.templateToggleDesc")}</p>
          </div>
        </div>
        <button
          type="button"
          role="switch"
          aria-checked={config.enabled}
          onClick={() => update({ enabled: !config.enabled })}
          className={`relative inline-flex h-7 w-12 shrink-0 items-center rounded-full transition-colors ${
            config.enabled ? "bg-sunny" : "bg-warm-border"
          }`}
        >
          <span
            className={`inline-block h-5 w-5 transform rounded-full bg-white shadow transition-transform ${
              config.enabled ? "translate-x-6" : "translate-x-1"
            }`}
          />
        </button>
      </div>

      {config.enabled && (
        <div className="space-y-4 pt-2 border-t border-warm-border/70">
          {/* Background Fill Mode */}
          <div className="space-y-2">
            <span className="block text-sm font-bold text-ink">{t("background.bgFillTitle")}</span>
            <div className="grid grid-cols-3 gap-2">
              {(
                [
                  { id: "blur", label: t("background.bgFillBlur") },
                  { id: "black", label: t("background.bgFillBlack") },
                  { id: "solid", label: t("background.bgFillSolid") },
                ] as const
              ).map((mode) => (
                <button
                  key={mode.id}
                  type="button"
                  onClick={() => update({ bg_fill_mode: mode.id })}
                  className={`min-h-[38px] px-2.5 rounded-xl border text-xs font-bold transition-colors ${
                    config.bg_fill_mode === mode.id
                      ? "bg-hero border-sunny text-ink shadow-sm"
                      : "bg-canvas border-warm-border text-ink-muted hover:text-ink"
                  }`}
                >
                  {mode.label}
                </button>
              ))}
            </div>
            {config.bg_fill_mode === "blur" && (
              <div className="flex items-center gap-3 pt-1">
                <span className="text-xs font-bold text-ink-muted whitespace-nowrap">
                  {t("background.blurStrength")}: {config.blur_strength}
                </span>
                <input
                  type="range"
                  min={8}
                  max={56}
                  step={2}
                  value={config.blur_strength}
                  onChange={(e) => update({ blur_strength: Number(e.target.value) })}
                  className="flex-1 accent-sunny cursor-pointer"
                />
              </div>
            )}
            {config.bg_fill_mode === "solid" && (
              <div className="flex flex-wrap items-center gap-2 pt-1">
                <span className="text-xs font-bold text-ink-muted">{t("background.bgSolidColor")}:</span>
                {BG_SWATCHES.map((hex) => (
                  <button
                    key={hex}
                    type="button"
                    onClick={() => update({ bg_solid_color: hex })}
                    className={`w-6 h-6 rounded-full border ${
                      (config.bg_solid_color || "").toUpperCase() === hex
                        ? "ring-2 ring-ink border-white"
                        : "border-warm-border"
                    }`}
                    style={{ backgroundColor: hex }}
                    aria-label={hex}
                  />
                ))}
                <input
                  type="color"
                  value={config.bg_solid_color || "#FDE4EA"}
                  onChange={(e) => update({ bg_solid_color: e.target.value })}
                  className="w-7 h-7 rounded cursor-pointer border-0 bg-transparent p-0"
                />
              </div>
            )}
          </div>

          {/* Unified Sticker Manager (Text, Image, GIF) */}
          <div className="space-y-3 pt-2 border-t border-warm-border/50">
            <div className="flex items-center justify-between gap-2">
              <div>
                <span className="block text-sm font-bold text-ink">
                  {t("background.stickersTitle")} ({stickers.length}/8)
                </span>
                <p className="text-[11px] text-ink-muted">{t("background.stickersHint")}</p>
              </div>
            </div>

            <div className="grid grid-cols-3 gap-2">
              <button
                type="button"
                disabled={atLimit}
                onClick={handleAddTextSticker}
                className="min-h-[38px] px-2.5 rounded-xl bg-hero border border-hero-border text-xs font-bold text-ink hover:bg-sunny/40 disabled:opacity-45 inline-flex items-center justify-center gap-1.5"
              >
                <Type className="w-3.5 h-3.5" />
                <span>{t("background.addTextSticker")}</span>
              </button>

              <button
                type="button"
                disabled={atLimit || uploadingKind !== null}
                onClick={() => imgInputRef.current?.click()}
                className="min-h-[38px] px-2.5 rounded-xl bg-hero border border-hero-border text-xs font-bold text-ink hover:bg-sunny/40 disabled:opacity-45 inline-flex items-center justify-center gap-1.5"
              >
                {uploadingKind === "image" ? (
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                ) : (
                  <ImageIcon className="w-3.5 h-3.5" />
                )}
                <span>{t("background.addImageSticker")}</span>
              </button>

              <button
                type="button"
                disabled={atLimit || uploadingKind !== null}
                onClick={() => gifInputRef.current?.click()}
                className="min-h-[38px] px-2.5 rounded-xl bg-hero border border-hero-border text-xs font-bold text-ink hover:bg-sunny/40 disabled:opacity-45 inline-flex items-center justify-center gap-1.5"
              >
                {uploadingKind === "gif" ? (
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                ) : (
                  <Film className="w-3.5 h-3.5" />
                )}
                <span>{t("background.addGifSticker")}</span>
              </button>

              <input
                ref={imgInputRef}
                type="file"
                accept=".png,.jpg,.jpeg,.webp,image/png,image/jpeg,image/webp"
                className="hidden"
                onChange={(e) => void handleUploadAssetSticker(e.target.files?.[0], "image")}
              />
              <input
                ref={gifInputRef}
                type="file"
                accept=".gif,.mp4,.webm,.mov,image/gif,video/*"
                className="hidden"
                onChange={(e) => void handleUploadAssetSticker(e.target.files?.[0], "gif")}
              />
            </div>

            {stickers.length === 0 ? (
              <p className="text-xs text-ink-muted bg-canvas border border-warm-border rounded-xl px-3 py-2.5">
                {t("background.stickerEmpty")}
              </p>
            ) : (
              <div className="flex flex-wrap gap-1.5">
                {stickers.map((st, idx) => {
                  const active = selectedStickerId === st.id;
                  const label =
                    st.kind === "text"
                      ? (st.text || t("background.stickerDefaultText")).slice(0, 18)
                      : `${st.kind.toUpperCase()} #${idx + 1}`;
                  return (
                    <div
                      key={st.id}
                      className={`inline-flex items-center rounded-xl border text-xs font-bold transition-colors ${
                        active
                          ? "bg-sunny border-ink/20 text-ink shadow-sm"
                          : "bg-canvas border-warm-border text-ink-muted hover:text-ink"
                      }`}
                    >
                      <button
                        type="button"
                        onClick={() => onSelectSticker(st.id)}
                        className="pl-2.5 pr-1.5 py-1.5"
                      >
                        {label}
                      </button>
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          void handleDeleteSticker(st);
                        }}
                        title={t("background.deleteSticker")}
                        aria-label={t("background.deleteSticker")}
                        className="pr-2 py-1.5 text-ink-muted hover:text-coral-text"
                      >
                        <X className="w-3 h-3" />
                      </button>
                    </div>
                  );
                })}
              </div>
            )}

            {/* Selected Sticker Inspector */}
            {selectedSticker && (
              <div className="rounded-2xl bg-canvas border border-warm-border p-3.5 space-y-3">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-bold text-ink uppercase tracking-wide">
                    {t("background.stickerInspector")} · {selectedSticker.kind}
                  </span>
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      disabled={atLimit}
                      onClick={() => handleDuplicateSticker(selectedSticker)}
                      className="px-2.5 py-1 rounded-lg bg-card border border-warm-border text-xs font-bold text-ink hover:bg-hero disabled:opacity-40 inline-flex items-center gap-1"
                    >
                      <Copy className="w-3 h-3" />
                      <span>{t("background.duplicateSticker")}</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleDeleteSticker(selectedSticker)}
                      className="px-2.5 py-1 rounded-lg bg-coral-bg text-xs font-bold text-coral-text hover:opacity-90 inline-flex items-center gap-1"
                    >
                      <Trash2 className="w-3 h-3" />
                      <span>{t("background.deleteSticker")}</span>
                    </button>
                  </div>
                </div>

                {selectedSticker.kind === "text" && (
                  <div className="space-y-2.5">
                    <div>
                      <label className="block text-xs font-bold text-ink-muted mb-1">
                        {t("background.stickerTextLabel")}
                      </label>
                      <textarea
                        rows={2}
                        value={selectedSticker.text}
                        onChange={(e) => updateSticker(selectedSticker.id, { text: e.target.value })}
                        className="w-full px-3 py-2 rounded-xl bg-card border border-warm-border text-xs font-medium text-ink"
                      />
                    </div>

                    <div className="grid grid-cols-2 gap-2">
                      <div>
                        <label className="block text-xs font-bold text-ink-muted mb-1">
                          {t("background.stickerFont")}
                        </label>
                        <select
                          value={selectedSticker.font_family}
                          onChange={(e) =>
                            updateSticker(selectedSticker.id, {
                              font_family: e.target.value as FontFamily,
                            })
                          }
                          className="w-full min-h-[34px] px-2 rounded-xl bg-card border border-warm-border text-xs font-bold text-ink"
                        >
                          {FONT_OPTIONS.map((f) => (
                            <option key={f.id} value={f.id}>
                              {f.label}
                            </option>
                          ))}
                        </select>
                      </div>
                      <div>
                        <label className="block text-xs font-bold text-ink-muted mb-1">
                          {t("background.fontSize")}: {selectedSticker.font_size}px
                        </label>
                        <input
                          type="range"
                          min={18}
                          max={96}
                          step={2}
                          value={selectedSticker.font_size}
                          onChange={(e) =>
                            updateSticker(selectedSticker.id, { font_size: Number(e.target.value) })
                          }
                          className="w-full accent-sunny cursor-pointer mt-2"
                        />
                      </div>
                    </div>

                    <div className="space-y-1">
                      <span className="block text-xs font-bold text-ink-muted">
                        {t("background.stickerShape")}
                      </span>
                      <div className="grid grid-cols-4 gap-1.5">
                        {(
                          [
                            { id: "none", label: t("background.shapeNone") },
                            { id: "pill", label: t("background.shapePill") },
                            { id: "rounded_rect", label: t("background.shapeRounded") },
                            { id: "circle", label: t("background.shapeCircle") },
                          ] as Array<{ id: StickerShape; label: string }>
                        ).map((sh) => (
                          <button
                            key={sh.id}
                            type="button"
                            onClick={() => updateSticker(selectedSticker.id, { shape: sh.id })}
                            className={`py-1.5 px-1.5 rounded-lg border text-[11px] font-bold ${
                              selectedSticker.shape === sh.id
                                ? "bg-hero border-sunny text-ink"
                                : "bg-card border-warm-border text-ink-muted"
                            }`}
                          >
                            {sh.label}
                          </button>
                        ))}
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-1">
                        <span className="text-xs font-bold text-ink-muted mr-1">
                          {t("background.textColor")}:
                        </span>
                        {TEXT_SWATCHES.map((hex) => (
                          <button
                            key={hex}
                            type="button"
                            onClick={() => updateSticker(selectedSticker.id, { text_color: hex })}
                            className="w-4 h-4 rounded-full border border-warm-border"
                            style={{ backgroundColor: hex }}
                          />
                        ))}
                        <input
                          type="color"
                          value={selectedSticker.text_color}
                          onChange={(e) =>
                            updateSticker(selectedSticker.id, { text_color: e.target.value })
                          }
                          className="w-5 h-5 rounded cursor-pointer border-0 bg-transparent p-0"
                        />
                      </div>

                      {selectedSticker.shape !== "none" && (
                        <div className="flex items-center gap-1">
                          <span className="text-xs font-bold text-ink-muted mr-1">
                            {t("background.stickerColor")}:
                          </span>
                          {STICKER_SWATCHES.map((hex) => (
                            <button
                              key={hex}
                              type="button"
                              onClick={() =>
                                updateSticker(selectedSticker.id, { sticker_color: hex })
                              }
                              className="w-4 h-4 rounded-full border border-warm-border"
                              style={{ backgroundColor: hex }}
                            />
                          ))}
                          <input
                            type="color"
                            value={selectedSticker.sticker_color}
                            onChange={(e) =>
                              updateSticker(selectedSticker.id, { sticker_color: e.target.value })
                            }
                            className="w-5 h-5 rounded cursor-pointer border-0 bg-transparent p-0"
                          />
                        </div>
                      )}
                    </div>
                  </div>
                )}

                {/* Common Properties: Size (default 20% = 1/5 canvas), Opacity, Rotation, Mirror */}
                <div className="grid grid-cols-2 gap-3 pt-1">
                  <div>
                    <div className="flex justify-between text-[11px] font-bold text-ink-muted">
                      <span>{t("background.stickerSize")}</span>
                      <span>{Math.round(selectedSticker.width_pct)}%</span>
                    </div>
                    <input
                      type="range"
                      min={5}
                      max={60}
                      step={1}
                      value={selectedSticker.width_pct}
                      onChange={(e) =>
                        updateSticker(selectedSticker.id, { width_pct: Number(e.target.value) })
                      }
                      className="w-full accent-sunny cursor-pointer"
                    />
                  </div>
                  <div>
                    <div className="flex justify-between text-[11px] font-bold text-ink-muted">
                      <span>{t("background.stickerOpacity")}</span>
                      <span>{Math.round(selectedSticker.opacity * 100)}%</span>
                    </div>
                    <input
                      type="range"
                      min={10}
                      max={100}
                      step={5}
                      value={Math.round(selectedSticker.opacity * 100)}
                      onChange={(e) =>
                        updateSticker(selectedSticker.id, {
                          opacity: Number(e.target.value) / 100,
                        })
                      }
                      className="w-full accent-sunny cursor-pointer"
                    />
                  </div>
                  <div>
                    <div className="flex justify-between text-[11px] font-bold text-ink-muted">
                      <span>{t("background.stickerRotation")}</span>
                      <span>{Math.round(selectedSticker.rotation)}°</span>
                    </div>
                    <input
                      type="range"
                      min={-180}
                      max={180}
                      step={5}
                      value={selectedSticker.rotation}
                      onChange={(e) =>
                        updateSticker(selectedSticker.id, { rotation: Number(e.target.value) })
                      }
                      className="w-full accent-sunny cursor-pointer"
                    />
                  </div>
                  <div className="flex items-end">
                    <button
                      type="button"
                      onClick={() =>
                        updateSticker(selectedSticker.id, { mirror: !selectedSticker.mirror })
                      }
                      className={`w-full min-h-[34px] px-2.5 rounded-xl border text-xs font-bold inline-flex items-center justify-center gap-1.5 ${
                        selectedSticker.mirror
                          ? "bg-hero border-sunny text-ink"
                          : "bg-card border-warm-border text-ink-muted"
                      }`}
                    >
                      <FlipHorizontal2 className="w-3.5 h-3.5" />
                      <span>{t("background.stickerMirror")}</span>
                    </button>
                  </div>
                </div>
              </div>
            )}
          </div>

          {/* Saved Brand Presets (with sticker assets) */}
          <div className="space-y-2 pt-2 border-t border-warm-border/50">
            <span className="block text-sm font-bold text-ink">{t("background.brandPresets")}</span>
            <div className="flex items-center gap-2">
              <input
                type="text"
                value={presetName}
                onChange={(e) => setPresetName(e.target.value)}
                placeholder={t("background.brandPresetPlaceholder")}
                className="flex-1 min-h-[38px] px-3 rounded-xl bg-canvas border border-warm-border text-xs font-medium text-ink"
              />
              <button
                type="button"
                onClick={handleSavePreset}
                className="min-h-[38px] px-3 rounded-xl bg-hero border border-hero-border text-xs font-bold text-ink hover:bg-sunny/40 inline-flex items-center gap-1.5 shrink-0"
              >
                {savedToast ? (
                  <Check className="w-3.5 h-3.5 text-sage" />
                ) : (
                  <BookmarkPlus className="w-3.5 h-3.5" />
                )}
                <span>{savedToast ? t("background.presetSaved") : t("background.saveBrandPreset")}</span>
              </button>
            </div>
            {presets.length > 0 && (
              <div className="flex flex-wrap gap-1.5 pt-1">
                {presets.map((p) => (
                  <div
                    key={p.id}
                    className="inline-flex items-center rounded-full bg-hero border border-hero-border pl-3 pr-1.5 py-1 text-xs font-bold text-ink gap-1.5"
                  >
                    <button
                      type="button"
                      onClick={() => void handleApplyPreset(p.id)}
                      className="hover:underline truncate max-w-[160px]"
                    >
                      {p.name || p.channel_name}
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleDeletePreset(p.id)}
                      aria-label="Delete preset"
                      className="p-0.5 rounded-full text-ink-muted hover:text-coral-text"
                    >
                      <Trash2 className="w-3 h-3" />
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Subscribe Button Styling (English Only) */}
          <div className="space-y-2 pt-2 border-t border-warm-border/50">
            <span className="block text-sm font-bold text-ink">{t("background.subscribeTitle")}</span>
            <div className="grid grid-cols-2 gap-2">
              {(
                [
                  { id: "state_toggle", label: t("background.subToggle") },
                  { id: "bounce", label: t("background.subBounce") },
                  { id: "pulse", label: t("background.subPulse") },
                  { id: "none", label: t("background.subNone") },
                ] as Array<{ id: SubscribeStyle; label: string }>
              ).map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => update({ subscribe_style: opt.id })}
                  className={`min-h-[38px] px-2.5 rounded-xl border text-xs font-bold transition-colors ${
                    config.subscribe_style === opt.id
                      ? "bg-hero border-sunny text-ink shadow-sm"
                      : "bg-canvas border-warm-border text-ink-muted hover:text-ink"
                  }`}
                >
                  {opt.label}
                </button>
              ))}
            </div>
            {config.subscribe_style !== "none" && (
              <div className="flex items-center gap-3 pt-1">
                <span className="text-xs font-bold text-ink-muted whitespace-nowrap">
                  {t("background.subScale")}: {config.subscribe_scale.toFixed(1)}x
                </span>
                <input
                  type="range"
                  min={0.6}
                  max={1.5}
                  step={0.1}
                  value={config.subscribe_scale}
                  onChange={(e) => update({ subscribe_scale: parseFloat(e.target.value) })}
                  className="flex-1 accent-sunny cursor-pointer"
                />
              </div>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
