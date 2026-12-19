import { useCallback, useEffect, useState } from "react";
import {
  ApiError,
  getQueueState,
  listChannels,
  listEpisodes,
  pauseQueue,
  resumeQueue,
} from "./api/client";
import { BatchIntakeModal } from "./components/BatchIntakeModal";
import { EpisodeInspectorDrawer } from "./components/EpisodeInspectorDrawer";
import { ErrorBanner } from "./components/ErrorBanner";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { TopNavBar, type FactoryTab } from "./components/TopNavBar";
import { I18nProvider, useI18n } from "./i18n/I18nContext";
import { ChannelStudio } from "./pages/ChannelStudio";
import { FactoryAnalytics } from "./pages/FactoryAnalytics";
import { FactoryBoard } from "./pages/FactoryBoard";
import type { Channel, Episode, QueueState } from "./types";

function FactoryShell() {
  const { t } = useI18n();
  const [activeTab, setActiveTab] = useState<FactoryTab>("board");
  const [channels, setChannels] = useState<Channel[]>([]);
  const [selectedChannelId, setSelectedChannelId] = useState<string>("");
  const [episodes, setEpisodes] = useState<Episode[]>([]);
  const [queueState, setQueueState] = useState<QueueState | null>(null);
  const [search, setSearch] = useState("");
  const [inspectedEpisode, setInspectedEpisode] = useState<Episode | null>(null);
  const [intakeOpen, setIntakeOpen] = useState(false);
  const [intakeMode, setIntakeMode] = useState<"single" | "csv" | "series">("single");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<ApiError | string | null>(null);

  const refreshAll = useCallback(async () => {
    try {
      const [chs, eps, qs] = await Promise.all([
        listChannels(),
        listEpisodes(selectedChannelId ? { channel_id: selectedChannelId } : undefined),
        getQueueState(),
      ]);
      setChannels(chs);
      setEpisodes(eps);
      setQueueState(qs);
      setInspectedEpisode((prev) => (prev ? eps.find((e) => e.id === prev.id) || prev : null));
    } catch (err) {
      setError(err instanceof ApiError ? err : String(err));
    } finally {
      setLoading(false);
    }
  }, [selectedChannelId]);

  useEffect(() => {
    refreshAll();
  }, [refreshAll]);

  useEffect(() => {
    const es = new EventSource("/api/queue/events");
    es.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data) as { event?: string; state?: QueueState };
        if (msg.state) {
          setQueueState(msg.state);
        }
        if (msg.event && msg.event !== "snapshot") {
          listEpisodes(selectedChannelId ? { channel_id: selectedChannelId } : undefined)
            .then(setEpisodes)
            .catch(() => {});
        }
      } catch {
        // ignore keepalive parse errors
      }
    };
    return () => es.close();
  }, [selectedChannelId]);

  const handleToggleQueuePause = async () => {
    if (!queueState) return;
    try {
      const next = queueState.paused ? await resumeQueue() : await pauseQueue();
      setQueueState(next);
    } catch (err) {
      setError(err instanceof ApiError ? err : String(err));
    }
  };

  return (
    <div className="min-h-screen flex flex-col bg-canvas text-ink">
      <TopNavBar
        activeTab={activeTab}
        onSelectTab={setActiveTab}
        channels={channels}
        selectedChannelId={selectedChannelId}
        onSelectChannel={setSelectedChannelId}
        queueState={queueState}
        onToggleQueuePause={handleToggleQueuePause}
      />

      <main className="flex-1 max-w-[1440px] w-full mx-auto px-4 sm:px-6 py-6 space-y-5">
        {error && <ErrorBanner error={error} onDismiss={() => setError(null)} />}

        {loading ? (
          <div className="bg-card border border-warm-border rounded-2xl p-12 text-center text-ink-muted font-bold">
            {t("factory.loadingFactory")}
          </div>
        ) : activeTab === "board" ? (
          <FactoryBoard
            episodes={episodes}
            search={search}
            onSearchChange={setSearch}
            onOpenEpisode={setInspectedEpisode}
            onOpenIntake={(mode) => {
              setIntakeMode(mode);
              setIntakeOpen(true);
            }}
            onRefresh={refreshAll}
          />
        ) : activeTab === "channels" ? (
          <ChannelStudio channels={channels} onChannelsChanged={refreshAll} />
        ) : (
          <FactoryAnalytics />
        )}
      </main>

      <EpisodeInspectorDrawer
        episode={inspectedEpisode}
        onClose={() => setInspectedEpisode(null)}
        onUpdated={(updated) => {
          setInspectedEpisode(updated);
          setEpisodes((prev) => prev.map((e) => (e.id === updated.id ? updated : e)));
        }}
        onDeleted={(epId) => {
          setEpisodes((prev) => prev.filter((e) => e.id !== epId));
        }}
      />

      <BatchIntakeModal
        open={intakeOpen}
        channels={channels}
        defaultChannelId={selectedChannelId}
        initialMode={intakeMode}
        onClose={() => setIntakeOpen(false)}
        onCreated={refreshAll}
      />
    </div>
  );
}

export default function App() {
  return (
    <I18nProvider>
      <ErrorBoundary>
        <FactoryShell />
      </ErrorBoundary>
    </I18nProvider>
  );
}
