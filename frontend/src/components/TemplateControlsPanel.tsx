import { useEffect, useState } from "react";
import { BookmarkPlus, Check, Sparkles, Trash2 } from "lucide-react";
import { getPreferences, setPreference } from "../api/client";
import { useI18n } from "../i18n/I18nContext";
import type { ChannelPreset, SubscribeStyle, VideoTemplateConfig } from "../types";

export const DEFAULT_VIDEO_TEMPLATE: VideoTemplateConfig = {
  enabled: false,
  channel_name: "",
  bg_fill_mode: "blur",
  blur_strength: 28,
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
  config: VideoTemplateConfig;
  onChange: (next: VideoTemplateConfig) => void;
}

const COLOR_SWATCHES = ["#FFFFFF", "#FFD820", "#38BDF8", "#FB7185", "#4ADE80"];

export function TemplateControlsPanel({ config, onChange }: Props) {
  const { t } = useI18n();
  const [presets, setPresets] = useState<ChannelPreset[]>([]);
  const [savedToast, setSavedToast] = useState(false);

  useEffect(() => {
    let cancelled = false;
    getPreferences()
      .then((prefs) => {
        if (!cancelled && Array.isArray(prefs.channel_presets)) {
          setPresets(prefs.channel_presets as ChannelPreset[]);
        }
      })
      .catch(() => {
        // ignore preference load failure
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const update = (patch: Partial<VideoTemplateConfig>) => {
    onChange({ ...config, ...patch });
  };

  const handleSavePreset = async () => {
    const name = config.channel_name.trim();
    if (!name) return;
    const nextItem: ChannelPreset = {
      id: `ch_${Date.now()}`,
      channel_name: name,
      bg_fill_mode: config.bg_fill_mode,
      channel_position: config.channel_position,
      channel_font_size: config.channel_font_size,
      channel_text_color: config.channel_text_color,
      channel_stroke_color: config.channel_stroke_color,
      subscribe_style: config.subscribe_style,
    };
    const filtered = presets.filter((p) => p.channel_name.toLowerCase() !== name.toLowerCase());
    const updated = [nextItem, ...filtered].slice(0, 12);
    setPresets(updated);
    try {
      await setPreference("channel_presets", updated);
      setSavedToast(true);
      window.setTimeout(() => setSavedToast(false), 1800);
    } catch {
      // ignore save failure
    }
  };

  const handleApplyPreset = (preset: ChannelPreset) => {
    update({
      enabled: true,
      channel_name: preset.channel_name,
      bg_fill_mode: preset.bg_fill_mode,
      channel_position: preset.channel_position,
      channel_font_size: preset.channel_font_size,
      channel_text_color: preset.channel_text_color,
      channel_stroke_color: preset.channel_stroke_color,
      subscribe_style: preset.subscribe_style,
    });
  };

  const handleDeletePreset = async (presetId: string) => {
    const updated = presets.filter((p) => p.id !== presetId);
    setPresets(updated);
    try {
      await setPreference("channel_presets", updated);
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
          {/* Channel Name + Save Preset */}
          <div className="space-y-2">
            <label className="block text-sm font-bold text-ink">
              {t("background.channelNameLabel")}
            </label>
            <div className="flex items-center gap-2">
              <input
                type="text"
                value={config.channel_name}
                onChange={(e) => update({ channel_name: e.target.value })}
                placeholder={t("background.channelNamePlaceholder")}
                className="flex-1 min-h-[42px] px-3.5 rounded-xl bg-canvas border border-warm-border text-sm font-medium text-ink placeholder:text-ink-muted"
              />
              <button
                type="button"
                disabled={!config.channel_name.trim()}
                onClick={handleSavePreset}
                className="min-h-[42px] px-3.5 rounded-xl bg-hero border border-hero-border text-xs font-bold text-ink hover:bg-sunny/40 disabled:opacity-45 inline-flex items-center gap-1.5 shrink-0"
              >
                {savedToast ? <Check className="w-3.5 h-3.5 text-sage" /> : <BookmarkPlus className="w-3.5 h-3.5" />}
                <span>{savedToast ? t("background.presetSaved") : t("background.savePreset")}</span>
              </button>
            </div>

            {presets.length > 0 && (
              <div className="space-y-1.5 pt-1">
                <span className="text-xs font-bold text-ink-muted">{t("background.savedPresets")}:</span>
                <div className="flex flex-wrap gap-1.5">
                  {presets.map((p) => (
                    <div
                      key={p.id}
                      className="inline-flex items-center rounded-full bg-hero border border-hero-border pl-3 pr-1.5 py-1 text-xs font-bold text-ink gap-1.5"
                    >
                      <button
                        type="button"
                        onClick={() => handleApplyPreset(p)}
                        className="hover:underline truncate max-w-[160px]"
                      >
                        {p.channel_name}
                      </button>
                      <button
                        type="button"
                        onClick={() => handleDeletePreset(p.id)}
                        aria-label="Delete preset"
                        className="p-0.5 rounded-full text-ink-muted hover:text-coral-text"
                      >
                        <Trash2 className="w-3 h-3" />
                      </button>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>

          {/* Background Fill Mode */}
          <div className="space-y-2">
            <span className="block text-sm font-bold text-ink">{t("background.bgFillTitle")}</span>
            <div className="grid grid-cols-2 gap-2">
              {(["blur", "black"] as const).map((mode) => (
                <button
                  key={mode}
                  type="button"
                  onClick={() => update({ bg_fill_mode: mode })}
                  className={`min-h-[40px] px-3 rounded-xl border text-xs font-bold transition-colors ${
                    config.bg_fill_mode === mode
                      ? "bg-hero border-sunny text-ink shadow-sm"
                      : "bg-canvas border-warm-border text-ink-muted hover:text-ink"
                  }`}
                >
                  {mode === "blur" ? t("background.bgFillBlur") : t("background.bgFillBlack")}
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
          </div>

          {/* Channel Text Styling */}
          <div className="space-y-2.5 pt-2 border-t border-warm-border/50">
            <span className="block text-sm font-bold text-ink">{t("background.channelStyleTitle")}</span>
            <div className="grid grid-cols-2 gap-2.5">
              <div>
                <label className="block text-xs font-bold text-ink-muted mb-1">{t("background.position")}</label>
                <select
                  value={config.channel_position}
                  onChange={(e) =>
                    update({ channel_position: e.target.value as VideoTemplateConfig["channel_position"] })
                  }
                  className="w-full min-h-[38px] px-2.5 rounded-xl bg-canvas border border-warm-border text-xs font-bold text-ink"
                >
                  <option value="top_left">{t("background.posTopLeft")}</option>
                  <option value="top_right">{t("background.posTopRight")}</option>
                  <option value="bottom_left">{t("background.posBottomLeft")}</option>
                </select>
              </div>
              <div>
                <label className="block text-xs font-bold text-ink-muted mb-1">
                  {t("background.fontSize")}: {config.channel_font_size}px
                </label>
                <input
                  type="range"
                  min={24}
                  max={84}
                  step={2}
                  value={config.channel_font_size}
                  onChange={(e) => update({ channel_font_size: Number(e.target.value) })}
                  className="w-full accent-sunny cursor-pointer mt-2"
                />
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-1.5">
                <span className="text-xs font-bold text-ink-muted">{t("background.textColor")}:</span>
                {COLOR_SWATCHES.map((hex) => (
                  <button
                    key={hex}
                    type="button"
                    onClick={() => update({ channel_text_color: hex })}
                    className={`w-5 h-5 rounded-full border ${
                      config.channel_text_color.toUpperCase() === hex
                        ? "ring-2 ring-ink border-white"
                        : "border-warm-border"
                    }`}
                    style={{ backgroundColor: hex }}
                    aria-label={hex}
                  />
                ))}
                <input
                  type="color"
                  value={config.channel_text_color}
                  onChange={(e) => update({ channel_text_color: e.target.value })}
                  className="w-6 h-6 rounded cursor-pointer border-0 bg-transparent p-0"
                />
              </div>

              <label className="inline-flex items-center gap-1.5 text-xs font-bold text-ink cursor-pointer">
                <input
                  type="checkbox"
                  checked={config.channel_shadow}
                  onChange={(e) => update({ channel_shadow: e.target.checked })}
                  className="accent-sunny"
                />
                <span>{t("background.shadowToggle")}</span>
              </label>
            </div>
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
