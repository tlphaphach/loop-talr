import { BarChart3, Layers, Tv } from "lucide-react";
import { useI18n } from "../i18n/I18nContext";
import type { Channel, QueueState } from "../types";
import { HealthPill } from "./HealthPill";
import { QueueStatusBar } from "./QueueStatusBar";

export type FactoryTab = "board" | "channels" | "analytics";

interface Props {
  activeTab: FactoryTab;
  onSelectTab: (tab: FactoryTab) => void;
  channels: Channel[];
  selectedChannelId: string;
  onSelectChannel: (channelId: string) => void;
  queueState: QueueState | null;
  onToggleQueuePause: () => void;
}

export function TopNavBar({
  activeTab,
  onSelectTab,
  channels,
  selectedChannelId,
  onSelectChannel,
  queueState,
  onToggleQueuePause,
}: Props) {
  const { lang, setLang, t } = useI18n();

  const navItems: Array<{ id: FactoryTab; label: string; icon: typeof Layers }> = [
    { id: "board", label: t("factory.navBoard"), icon: Layers },
    { id: "channels", label: t("factory.navChannels"), icon: Tv },
    { id: "analytics", label: t("factory.navAnalytics"), icon: BarChart3 },
  ];

  return (
    <header className="sticky top-0 z-30 w-full bg-card border-b border-warm-border">
      <div className="max-w-[1440px] mx-auto px-4 sm:px-6 py-3 flex flex-wrap lg:flex-nowrap items-center justify-between gap-2.5">
        {/* Left: Brand + Nav Tabs */}
        <div className="flex items-center gap-3 shrink-0">
          <button
            type="button"
            onClick={() => onSelectTab("board")}
            className="flex items-center gap-2.5 rounded-xl p-0.5 group text-left shrink-0"
          >
            <div className="w-10 h-10 rounded-xl bg-logo-dark overflow-hidden flex items-center justify-center shadow-sm shrink-0 transition-transform duration-200 group-hover:scale-105">
              <img src="/logo.png" alt="LoopTalr" className="w-full h-full object-cover" />
            </div>
            <div>
              <span className="text-xl leading-tight font-bold tracking-tight text-ink block whitespace-nowrap">
                LoopTalr
              </span>
              <span className="text-[11px] font-bold uppercase tracking-wider text-periwinkle block whitespace-nowrap">
                Factory v2.0
              </span>
            </div>
          </button>

          <nav className="flex items-center gap-1 bg-hero p-1 rounded-xl border border-warm-border shrink-0">
            {navItems.map((item) => {
              const Icon = item.icon;
              const active = activeTab === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => onSelectTab(item.id)}
                  className={`min-h-[38px] px-3 rounded-lg text-sm font-bold inline-flex items-center gap-1.5 whitespace-nowrap transition-colors ${
                    active
                      ? "bg-sunny text-ink shadow-sm"
                      : "text-ink-muted hover:text-ink hover:bg-card/60"
                  }`}
                >
                  <Icon className="w-4 h-4 shrink-0" />
                  <span className="hidden sm:inline">{item.label}</span>
                </button>
              );
            })}
          </nav>
        </div>

        {/* Right: Channel Filter, Queue Status, Language, Health */}
        <div className="flex items-center gap-2 flex-wrap lg:flex-nowrap shrink-0">
          <select
            aria-label={t("factory.allChannels")}
            value={selectedChannelId}
            onChange={(e) => onSelectChannel(e.target.value)}
            className="min-h-[40px] max-w-[165px] px-3 rounded-xl bg-hero border border-warm-border text-sm font-bold text-ink truncate focus:outline-none focus:ring-2 focus:ring-sunny"
          >
            <option value="">{t("factory.allChannels")}</option>
            {channels.map((ch) => (
              <option key={ch.id} value={ch.id}>
                {ch.name}
              </option>
            ))}
          </select>

          <QueueStatusBar queueState={queueState} onTogglePause={onToggleQueuePause} />

          <div
            role="group"
            aria-label="Language toggle"
            className="inline-flex items-center rounded-full bg-card border border-warm-border p-1"
          >
            <button
              type="button"
              onClick={() => setLang("vi")}
              className={`min-h-[32px] px-2.5 rounded-full text-xs font-bold transition-colors ${
                lang === "vi" ? "bg-sunny text-ink" : "text-ink-muted hover:text-ink"
              }`}
            >
              VI
            </button>
            <button
              type="button"
              onClick={() => setLang("en")}
              className={`min-h-[32px] px-2.5 rounded-full text-xs font-bold transition-colors ${
                lang === "en" ? "bg-sunny text-ink" : "text-ink-muted hover:text-ink"
              }`}
            >
              EN
            </button>
          </div>

          <HealthPill />
        </div>
      </div>
    </header>
  );
}
