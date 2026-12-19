import { Copy, Eye, Pause, Play, Plus, Save, Trash2, Upload, X } from "lucide-react";
import { useEffect, useState } from "react";
import {
  cloneChannel,
  createChannel,
  deleteChannel,
  deleteChannelAsset,
  getTTSEngines,
  listChannelAssets,
  pauseChannel,
  resumeChannel,
  updateChannel,
  uploadChannelAsset,
} from "../api/client";
import { AudioPlayer } from "../components/AudioPlayer";
import { TemplateControlsPanel } from "../components/TemplateControlsPanel";
import { TemplatePreviewCanvas } from "../components/TemplatePreviewCanvas";
import { useI18n } from "../i18n/I18nContext";
import type {
  AssetRotationMode,
  Channel,
  ChannelAsset,
  ChannelAssetType,
  ExportPreset,
  GatePolicy,
  StickerItem,
  TTSEngineInfo,
  VideoTemplateConfig,
} from "../types";

interface Props {
  channels: Channel[];
  onChannelsChanged: () => void;
}

const DEFAULT_TEMPLATE: VideoTemplateConfig = {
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

export function ChannelStudio({ channels, onChannelsChanged }: Props) {
  const { t } = useI18n();
  const [selectedId, setSelectedId] = useState<string>(channels[0]?.id || "ch_default");
  const [tab, setTab] = useState<"story" | "voice" | "visual" | "assets">("story");
  const [assets, setAssets] = useState<ChannelAsset[]>([]);
  const [previewAsset, setPreviewAsset] = useState<ChannelAsset | null>(null);
  const [saving, setSaving] = useState(false);
  const [selectedStickerId, setSelectedStickerId] = useState<string | null>(null);

  const active = channels.find((c) => c.id === selectedId) || channels[0];

  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [gatePolicy, setGatePolicy] = useState<GatePolicy>("review_after_story");
  const [exportPreset, setExportPreset] = useState<ExportPreset>("youtube_16_9");
  const [rotationMode, setRotationMode] = useState<AssetRotationMode>("round_robin");
  const [deliveryDir, setDeliveryDir] = useState("");
  const [scheduleCron, setScheduleCron] = useState("");

  // Story Profile
  const [genreMode, setGenreMode] = useState("general");
  const [targetWords, setTargetWords] = useState(2500);
  const [promptTemplate, setPromptTemplate] = useState("");
  const [introTemplate, setIntroTemplate] = useState("");

  // Voice Profile
  const [ttsEngine, setTtsEngine] = useState("vieneu");
  const [ttsVoice, setTtsVoice] = useState("Hải Đăng");
  const [ttsSpeed, setTtsSpeed] = useState(1.0);
  const [ttsEngines, setTtsEngines] = useState<TTSEngineInfo[]>([]);

  useEffect(() => {
    getTTSEngines()
      .then((res) => setTtsEngines(res.engines.filter((e) => e.status !== "coming_soon")))
      .catch(() => {});
  }, []);

  // Visual Template
  const [template, setTemplate] = useState<VideoTemplateConfig>(DEFAULT_TEMPLATE);

  useEffect(() => {
    if (!active) return;
    setSelectedId(active.id);
    setName(active.name);
    setDescription(active.description || "");
    setGatePolicy(active.gate_policy || "review_after_story");
    setExportPreset(active.export_preset || "youtube_16_9");
    setRotationMode(active.asset_rotation_mode || "round_robin");
    setDeliveryDir(active.delivery_dir || "");
    setScheduleCron(active.schedule_cron || "");

    setGenreMode(active.story_profile?.genre_mode || "general");
    setTargetWords(Number(active.story_profile?.target_words || 2500));
    setPromptTemplate(active.story_profile?.prompt_template || "");
    setIntroTemplate(active.story_profile?.intro_template || "");

    setTtsEngine(active.voice_profile?.tts_engine || "vieneu");
    setTtsVoice(active.voice_profile?.tts_voice || "Hải Đăng");
    setTtsSpeed(Number(active.voice_profile?.tts_speed || 1.0));

    setTemplate({ ...DEFAULT_TEMPLATE, ...(active.video_template || {}) });
    listChannelAssets(active.id).then(setAssets).catch(() => setAssets([]));
  }, [active]);

  const handleSave = async () => {
    if (!active) return;
    setSaving(true);
    try {
      await updateChannel(active.id, {
        name,
        description,
        gate_policy: gatePolicy,
        export_preset: exportPreset,
        asset_rotation_mode: rotationMode,
        delivery_dir: deliveryDir,
        schedule_cron: scheduleCron,
        story_profile: {
          genre_mode: genreMode,
          narrative_pov: "third_person",
          tone: "warm_storytelling",
          target_words: targetWords,
          prompt_template: promptTemplate,
          intro_template: introTemplate,
        },
        voice_profile: {
          tts_engine: ttsEngine,
          tts_voice: ttsVoice,
          tts_speed: ttsSpeed,
          tts_options: {},
        },
        video_template: template,
      });
      onChannelsChanged();
    } finally {
      setSaving(false);
    }
  };

  const handleCreateChannel = async () => {
    const ch = await createChannel({ name: `Channel ${channels.length + 1}` });
    setSelectedId(ch.id);
    onChannelsChanged();
  };

  const handleUploadAsset = async (assetType: ChannelAssetType, file: File) => {
    if (!active) return;
    await uploadChannelAsset(active.id, assetType, file);
    const updated = await listChannelAssets(active.id);
    setAssets(updated);
    onChannelsChanged();
  };

  const handleUpdateSticker = (id: string, patch: Partial<StickerItem>) => {
    setTemplate((prev) => ({
      ...prev,
      stickers: prev.stickers.map((s) => (s.id === id ? { ...s, ...patch } : s)),
    }));
  };

  const handleDeleteSticker = (sticker: StickerItem) => {
    setTemplate((prev) => ({
      ...prev,
      stickers: prev.stickers.filter((s) => s.id !== sticker.id),
    }));
  };

  if (!active) return null;

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
      {/* Left: Channel List */}
      <div className="lg:col-span-3 bg-card rounded-2xl border border-warm-border p-4 space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-base font-bold text-ink">{t("factory.channelsTitle")}</h2>
          <button
            type="button"
            onClick={handleCreateChannel}
            className="min-h-[36px] px-3 rounded-xl bg-sunny hover:bg-sunny-hover text-ink text-xs font-bold inline-flex items-center gap-1"
          >
            <Plus className="w-4 h-4" />
            {t("factory.newChannelBtn")}
          </button>
        </div>

        <div className="space-y-2">
          {channels.map((ch) => (
            <button
              key={ch.id}
              type="button"
              onClick={() => setSelectedId(ch.id)}
              className={`w-full text-left p-3 rounded-xl border transition-colors ${
                ch.id === active.id
                  ? "bg-sunny/20 border-sunny text-ink"
                  : "bg-hero border-warm-border text-ink-muted hover:text-ink"
              }`}
            >
              <div className="font-bold text-sm text-ink flex items-center justify-between">
                <span className="truncate">{ch.name}</span>
                {ch.is_paused && (
                  <span className="text-[10px] px-1.5 py-0.5 rounded bg-coral-bg text-coral-text">
                    {t("factory.pausedBadge")}
                  </span>
                )}
              </div>
              <div className="text-[11px] text-ink-muted mt-0.5">
                {ch.gate_policy === "full_auto"
                  ? t("factory.gateFullAuto")
                  : ch.gate_policy === "review_before_render"
                    ? t("factory.gateBeforeRender")
                    : ch.gate_policy === "review_before_publish"
                      ? t("factory.gateBeforePublish")
                      : t("factory.gateAfterStory")}{" "}
                · {ch.export_preset}
              </div>
            </button>
          ))}
        </div>
      </div>

      {/* Right: Channel Config */}
      <div className="lg:col-span-9 bg-card rounded-2xl border border-warm-border p-6 space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-3 pb-4 border-b border-warm-border">
          <div>
            <h1 className="text-xl font-bold text-ink">{active.name}</h1>
            <p className="text-xs text-ink-muted">{active.description || active.slug}</p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() =>
                (active.is_paused ? resumeChannel(active.id) : pauseChannel(active.id)).then(onChannelsChanged)
              }
              className="min-h-[38px] px-3 rounded-xl bg-hero border border-warm-border text-xs font-bold text-ink inline-flex items-center gap-1"
            >
              {active.is_paused ? <Play className="w-3.5 h-3.5" /> : <Pause className="w-3.5 h-3.5" />}
              {active.is_paused ? t("factory.resumeChannel") : t("factory.pauseChannel")}
            </button>
            <button
              type="button"
              onClick={() => cloneChannel(active.id).then(onChannelsChanged)}
              className="min-h-[38px] px-3 rounded-xl bg-hero border border-warm-border text-xs font-bold text-ink inline-flex items-center gap-1"
            >
              <Copy className="w-3.5 h-3.5" />
              {t("factory.cloneChannel")}
            </button>
            {active.id !== "ch_default" && (
              <button
                type="button"
                onClick={() => deleteChannel(active.id).then(onChannelsChanged)}
                className="min-h-[38px] px-3 rounded-xl bg-coral-bg border border-coral-border text-coral-text text-xs font-bold inline-flex items-center gap-1"
              >
                <Trash2 className="w-3.5 h-3.5" />
                {t("factory.delete")}
              </button>
            )}
            <button
              type="button"
              disabled={saving}
              onClick={handleSave}
              className="min-h-[38px] px-4 rounded-xl bg-sunny hover:bg-sunny-hover text-ink text-xs font-bold inline-flex items-center gap-1.5"
            >
              <Save className="w-4 h-4" />
              {saving ? "..." : t("factory.save")}
            </button>
          </div>
        </div>

        {/* Sub-tabs */}
        <div className="flex flex-wrap gap-2">
          {(["story", "voice", "visual", "assets"] as const).map((k) => (
            <button
              key={k}
              type="button"
              onClick={() => setTab(k)}
              className={`px-4 py-2 rounded-xl text-xs font-bold ${
                tab === k ? "bg-sunny text-ink" : "bg-hero text-ink-muted hover:text-ink"
              }`}
            >
              {k === "story"
                ? t("factory.tabStoryProfile")
                : k === "voice"
                  ? t("factory.tabVoiceAutomation")
                  : k === "visual"
                    ? t("factory.tabVisualTemplate")
                    : t("factory.assetLibrary")}
            </button>
          ))}
        </div>

        {tab === "story" && (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className="block text-xs font-bold text-ink-muted mb-1">{t("factory.channelName")}</label>
              <input
                value={name}
                onChange={(e) => setName(e.target.value)}
                className="w-full min-h-[40px] px-3 rounded-xl bg-hero border border-warm-border text-sm font-bold text-ink"
              />
            </div>
            <div>
              <label className="block text-xs font-bold text-ink-muted mb-1">{t("factory.defaultTargetWords")}</label>
              <input
                type="number"
                min={300}
                max={100000}
                value={targetWords}
                onChange={(e) => setTargetWords(Number(e.target.value) || 2500)}
                className="w-full min-h-[40px] px-3 rounded-xl bg-hero border border-warm-border text-sm text-ink"
              />
            </div>
            <div className="sm:col-span-2">
              <label className="block text-xs font-bold text-ink-muted mb-1">{t("factory.description")}</label>
              <input
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                className="w-full min-h-[40px] px-3 rounded-xl bg-hero border border-warm-border text-sm text-ink"
              />
            </div>
            <div className="sm:col-span-2">
              <label className="block text-xs font-bold text-ink-muted mb-1">{t("factory.promptPrefix")}</label>
              <textarea
                rows={3}
                value={promptTemplate}
                onChange={(e) => setPromptTemplate(e.target.value)}
                placeholder={t("factory.promptPrefixPlaceholder")}
                className="w-full p-3 rounded-xl bg-hero border border-warm-border text-sm text-ink"
              />
            </div>
            <div className="sm:col-span-2">
              <label className="block text-xs font-bold text-ink-muted mb-1">{t("factory.introTemplate")}</label>
              <textarea
                rows={2}
                value={introTemplate}
                onChange={(e) => setIntroTemplate(e.target.value)}
                placeholder={t("factory.introTemplatePlaceholder")}
                className="w-full p-3 rounded-xl bg-hero border border-warm-border text-sm text-ink"
              />
            </div>
          </div>
        )}

        {tab === "voice" && (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className="block text-xs font-bold text-ink-muted mb-1">{t("factory.gatePolicy")}</label>
              <select
                value={gatePolicy}
                onChange={(e) => setGatePolicy(e.target.value as GatePolicy)}
                className="w-full min-h-[40px] px-3 rounded-xl bg-hero border border-warm-border text-sm font-bold text-ink"
              >
                <option value="full_auto">{t("factory.gateFullAuto")}</option>
                <option value="review_after_story">{t("factory.gateAfterStory")}</option>
                <option value="review_before_render">{t("factory.gateBeforeRender")}</option>
                <option value="review_before_publish">{t("factory.gateBeforePublish")}</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-bold text-ink-muted mb-1">{t("factory.exportPreset")}</label>
              <select
                value={exportPreset}
                onChange={(e) => setExportPreset(e.target.value as ExportPreset)}
                className="w-full min-h-[40px] px-3 rounded-xl bg-hero border border-warm-border text-sm font-bold text-ink"
              >
                <option value="youtube_16_9">{t("factory.presetYoutube")}</option>
                <option value="tiktok_9_16">{t("factory.presetTiktok")}</option>
                <option value="keep_original">{t("factory.presetOriginal")}</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-bold text-ink-muted mb-1">{t("factory.ttsEngine")}</label>
              <select
                value={ttsEngine}
                onChange={(e) => {
                  const nextId = e.target.value;
                  setTtsEngine(nextId);
                  const found = ttsEngines.find((eng) => eng.id === nextId);
                  if (found && found.voices.length > 0 && !found.voices.some((v) => v.id === ttsVoice)) {
                    setTtsVoice(found.voices[0].id);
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
                    <option value="vieneu">VieNeu-TTS (48kHz Offline)</option>
                    <option value="piper">Piper TTS (Fast Offline)</option>
                  </>
                )}
              </select>
            </div>
            <div>
              <label className="block text-xs font-bold text-ink-muted mb-1">{t("factory.defaultVoice")}</label>
              <select
                value={ttsVoice}
                onChange={(e) => setTtsVoice(e.target.value)}
                className="w-full min-h-[40px] px-3 rounded-xl bg-hero border border-warm-border text-sm font-bold text-ink"
              >
                {(() => {
                  const voices = ttsEngines.find((e) => e.id === ttsEngine)?.voices || [];
                  if (voices.length === 0) {
                    return <option value={ttsVoice || "Hải Đăng"}>{ttsVoice || "Hải Đăng"}</option>;
                  }
                  return voices.map((v) => (
                    <option key={v.id} value={v.id}>
                      {v.label}
                    </option>
                  ));
                })()}
              </select>
            </div>
            <div className="sm:col-span-2 space-y-1.5">
              <div className="flex items-center justify-between">
                <label className="text-xs font-bold text-ink-muted">{t("factory.readingSpeed")}</label>
                <span className="px-2.5 py-0.5 rounded-full bg-sunny text-ink text-xs font-bold">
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
              <div className="flex justify-between text-xs text-ink-muted font-medium">
                <span>0.5x</span>
                <span>1.0x</span>
                <span>2.0x</span>
              </div>
            </div>
            <div>
              <label className="block text-xs font-bold text-ink-muted mb-1">{t("factory.assetRotationMode")}</label>
              <select
                value={rotationMode}
                onChange={(e) => setRotationMode(e.target.value as AssetRotationMode)}
                className="w-full min-h-[40px] px-3 rounded-xl bg-hero border border-warm-border text-sm font-bold text-ink"
              >
                <option value="round_robin">{t("factory.rotationRoundRobin")}</option>
                <option value="random">{t("factory.rotationRandom")}</option>
                <option value="fixed">{t("factory.rotationFixed")}</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-bold text-ink-muted mb-1">{t("factory.deliveryDirLabel")}</label>
              <input
                value={deliveryDir}
                onChange={(e) => setDeliveryDir(e.target.value)}
                placeholder={t("factory.deliveryDirPlaceholder")}
                className="w-full min-h-[40px] px-3 rounded-xl bg-hero border border-warm-border text-sm text-ink"
              />
            </div>
          </div>
        )}

        {tab === "visual" && (
          <div className="space-y-4">
            <div className="flex items-center gap-3">
              <label className="inline-flex items-center gap-2 text-sm font-bold text-ink cursor-pointer">
                <input
                  type="checkbox"
                  checked={template.enabled}
                  onChange={(e) => setTemplate((prev) => ({ ...prev, enabled: e.target.checked }))}
                  className="w-4 h-4 accent-sunny"
                />
                {t("factory.enableTemplate")}
              </label>
            </div>
            <div className="grid grid-cols-1 xl:grid-cols-2 gap-5 items-start">
              <TemplatePreviewCanvas
                projectId={active.id}
                videoSrc="/brand-assets/default-bg.mp4"
                config={template}
                selectedStickerId={selectedStickerId}
                onSelectSticker={setSelectedStickerId}
                onUpdateSticker={handleUpdateSticker}
                onDeleteSticker={handleDeleteSticker}
              />
              <TemplateControlsPanel
                projectId={active.id}
                config={template}
                selectedStickerId={selectedStickerId}
                onSelectSticker={setSelectedStickerId}
                onChange={(next) => setTemplate(next)}
                onDeleteSticker={handleDeleteSticker}
              />
            </div>
          </div>
        )}

        {tab === "assets" && (
          <div className="space-y-4">
            <div className="flex flex-wrap gap-3">
              {(
                [
                  { type: "bg_video", label: t("factory.uploadBgVideo"), accept: ".mp4,.mov,.mkv,.webm" },
                  { type: "bgm", label: t("factory.uploadBgm"), accept: ".mp3,.wav,.m4a,.aac,.ogg,.flac" },
                  { type: "thumbnail_template", label: t("factory.uploadThumb"), accept: ".png,.jpg,.jpeg,.webp" },
                ] as const
              ).map((btn) => (
                <label
                  key={btn.type}
                  className="min-h-[40px] px-4 rounded-xl bg-hero border border-warm-border text-xs font-bold text-ink inline-flex items-center gap-2 cursor-pointer hover:bg-sunny/20"
                >
                  <Upload className="w-4 h-4 text-periwinkle" />
                  {btn.label}
                  <input
                    type="file"
                    accept={btn.accept}
                    className="hidden"
                    onChange={(e) => {
                      const f = e.target.files?.[0];
                      if (f) handleUploadAsset(btn.type, f);
                      e.target.value = "";
                    }}
                  />
                </label>
              ))}
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
              {assets.length === 0 ? (
                <div className="text-sm text-ink-muted">{t("factory.noAssets")}</div>
              ) : (
                assets.map((ast) => {
                  const ext = ast.filename.toLowerCase().slice(ast.filename.lastIndexOf("."));
                  const isVideo = ast.asset_type === "bg_video" || [".mp4", ".webm", ".mov", ".mkv"].includes(ext);
                  const isAudio = ast.asset_type === "bgm";
                  return (
                    <div
                      key={ast.id}
                      className="p-3 rounded-2xl bg-hero border border-warm-border flex flex-col gap-3"
                    >
                      {/* Inline Preview */}
                      {isAudio ? (
                        <div className="pt-1">
                          <AudioPlayer src={ast.file_url} compact />
                        </div>
                      ) : isVideo ? (
                        <button
                          type="button"
                          onClick={() => setPreviewAsset(ast)}
                          title={t("factory.preview")}
                          className="relative group block w-full overflow-hidden rounded-xl bg-logo-dark border border-warm-border"
                        >
                          <video
                            src={ast.file_url}
                            muted
                            loop
                            autoPlay
                            playsInline
                            className="w-full h-36 object-cover"
                          />
                          <span className="absolute inset-0 bg-ink/0 group-hover:bg-ink/30 transition-colors flex items-center justify-center">
                            <Eye className="w-6 h-6 text-white opacity-0 group-hover:opacity-100 transition-opacity" />
                          </span>
                        </button>
                      ) : (
                        <button
                          type="button"
                          onClick={() => setPreviewAsset(ast)}
                          title={t("factory.preview")}
                          className="relative group block w-full overflow-hidden rounded-xl bg-card border border-warm-border"
                        >
                          <img
                            src={ast.file_url}
                            alt={ast.filename}
                            className="w-full h-36 object-contain p-1"
                          />
                          <span className="absolute inset-0 bg-ink/0 group-hover:bg-ink/25 transition-colors flex items-center justify-center">
                            <Eye className="w-6 h-6 text-white opacity-0 group-hover:opacity-100 transition-opacity" />
                          </span>
                        </button>
                      )}

                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <div className="text-[11px] font-bold uppercase text-periwinkle">
                            {t(`factory.assetType_${ast.asset_type}`)}
                          </div>
                          <div className="text-sm font-bold text-ink truncate" title={ast.filename}>
                            {ast.filename}
                          </div>
                          <div className="text-[11px] text-ink-muted">
                            {t("factory.usedTimes").replace("{count}", String(ast.use_count))}
                          </div>
                        </div>
                        <div className="flex items-center gap-1 shrink-0">
                          {!isAudio && (
                            <button
                              type="button"
                              onClick={() => setPreviewAsset(ast)}
                              title={t("factory.preview")}
                              className="p-2 rounded-lg text-ink-muted hover:text-ink hover:bg-card"
                            >
                              <Eye className="w-4 h-4" />
                            </button>
                          )}
                          <button
                            type="button"
                            onClick={() =>
                              deleteChannelAsset(active.id, ast.id).then(() =>
                                listChannelAssets(active.id).then(setAssets),
                              )
                            }
                            title={t("factory.delete")}
                            className="p-2 rounded-lg text-coral-text hover:bg-coral-bg"
                          >
                            <Trash2 className="w-4 h-4" />
                          </button>
                        </div>
                      </div>
                    </div>
                  );
                })
              )}
            </div>
          </div>
        )}
      </div>

      {/* Asset Preview Lightbox Modal */}
      {previewAsset && (
        <div
          className="fixed inset-0 z-50 bg-ink/60 backdrop-blur-xs flex items-center justify-center p-4"
          onClick={() => setPreviewAsset(null)}
        >
          <div
            className="bg-card border border-warm-border rounded-2xl shadow-2xl w-full max-w-3xl overflow-hidden"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="px-5 py-3.5 border-b border-warm-border flex items-center justify-between gap-3">
              <div className="min-w-0">
                <div className="text-[11px] font-bold uppercase text-periwinkle">
                  {t(`factory.assetType_${previewAsset.asset_type}`)}
                </div>
                <div className="text-sm font-bold text-ink truncate">{previewAsset.filename}</div>
              </div>
              <button
                type="button"
                onClick={() => setPreviewAsset(null)}
                className="p-2 rounded-xl hover:bg-hero"
              >
                <X className="w-5 h-5 text-ink-muted" />
              </button>
            </div>
            <div className="p-5 bg-hero/50 flex items-center justify-center">
              {previewAsset.asset_type === "bg_video" ||
              [".mp4", ".webm", ".mov", ".mkv"].includes(
                previewAsset.filename.toLowerCase().slice(previewAsset.filename.lastIndexOf(".")),
              ) ? (
                <video
                  src={previewAsset.file_url}
                  controls
                  autoPlay
                  loop
                  className="max-h-[70vh] w-full rounded-xl bg-logo-dark"
                />
              ) : (
                <img
                  src={previewAsset.file_url}
                  alt={previewAsset.filename}
                  className="max-h-[70vh] max-w-full object-contain rounded-xl"
                />
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
