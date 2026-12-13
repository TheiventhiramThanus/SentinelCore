import { createFileRoute } from "@tanstack/react-router";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Bell,
  RefreshCw,
  Clock,
  AlertTriangle,
  CheckCircle2,
  CloudUpload,
  Send,
  RotateCcw,
} from "lucide-react";
import { toast } from "sonner";
import { AppShell } from "@/components/sc/app-shell";
import { useSystem } from "@/components/sc/system-context";
import { PageHeader, SyncPill, Dot, Pill, EmptyState } from "@/components/sc/ui-bits";
import { Button } from "@/components/ui/button";
import { initialNotifications, type NotificationItem } from "@/lib/demo-data";
import { eventsService, notificationsService } from "@/lib/api/services";
import { pageHead } from "@/lib/seo";

export const Route = createFileRoute("/notifications")({
  head: () =>
    pageHead("Notifications", "Telegram alert delivery and Firebase cloud synchronisation queue."),
  component: NotificationsPage,
});

type FilterTab = "all" | "pending" | "failed" | "delivered";

function NotificationsPage() {
  const { backendOnline, refreshSystem, overview } = useSystem();
  const [items, setItems] = useState<NotificationItem[]>(initialNotifications);
  const [filter, setFilter] = useState<FilterTab>("all");
  const [busyId, setBusyId] = useState<string | null>(null);
  const [syncingAll, setSyncingAll] = useState(false);

  const loadNotifications = useCallback(async () => {
    if (!backendOnline) {
      setItems(initialNotifications);
      return;
    }
    try {
      const list = await notificationsService.list();
      setItems(list);
    } catch {
      // Keep existing view on transient glitch
    }
  }, [backendOnline]);

  useEffect(() => {
    void loadNotifications();
  }, [loadNotifications, overview?.stats.pendingQueueCount, overview?.stats.alertsToday]);

  const counts = useMemo(() => {
    const pending = items.filter(
      (n) => n.firebase === "pending" || n.telegram === "pending",
    ).length;
    const failed = items.filter((n) => n.firebase === "failed" || n.telegram === "failed").length;
    const delivered = items.filter(
      (n) => n.firebase === "synced" && n.telegram === "synced",
    ).length;
    return { total: items.length, pending, failed, delivered };
  }, [items]);

  const filtered = useMemo(() => {
    return items.filter((n) => {
      if (filter === "pending") return n.firebase === "pending" || n.telegram === "pending";
      if (filter === "failed") return n.firebase === "failed" || n.telegram === "failed";
      if (filter === "delivered") return n.firebase === "synced" && n.telegram === "synced";
      return true;
    });
  }, [items, filter]);

  async function retryItem(id: string) {
    setBusyId(id);
    try {
      await notificationsService.retry(id);
      await loadNotifications();
      await refreshSystem();
      toast.success(`Retry cycle executed for ${id}`);
    } catch {
      toast.error(
        `Local Flask service unreachable — ${id} remains queued in offline SQLite storage.`,
      );
    } finally {
      setBusyId(null);
    }
  }

  async function syncQueue() {
    setSyncingAll(true);
    try {
      const res = await notificationsService.syncOfflineQueue();
      await loadNotifications();
      await refreshSystem();
      toast.success(`Offline queue check finished (${res.synced} channel deliveries completed)`);
    } catch {
      toast.error("Cannot reach local Flask service to flush offline queue.");
    } finally {
      setSyncingAll(false);
    }
  }

  const tabs: { key: FilterTab; label: string; count: number }[] = [
    { key: "all", label: "All", count: counts.total },
    { key: "pending", label: "Pending Offline", count: counts.pending },
    { key: "failed", label: "Failed", count: counts.failed },
    { key: "delivered", label: "Delivered", count: counts.delivered },
  ];

  return (
    <AppShell title="Notifications">
      <PageHeader
        title="Notifications & Offline Sync Queue"
        description="Independent Firebase Cloud Firestore synchronisation and n8n / Telegram alert delivery with duplicate prevention."
        actions={
          <>
            <Pill t={backendOnline ? "success" : "neutral"}>
              {backendOnline ? "Live SQLite Queue" : "Backend Offline"}
            </Pill>
            {backendOnline && (
              <Button
                variant="outline"
                onClick={() => {
                  void eventsService
                    .triggerTestEvent("unknown")
                    .then(async (res) => {
                      await loadNotifications();
                      await refreshSystem();
                      toast.success(
                        `Event ${res.event.id} saved to SQLite & synced to Firebase (${res.event.firebase})`,
                      );
                    })
                    .catch(() => toast.error("Failed to trigger test event"));
                }}
              >
                Trigger Test Intrusion
              </Button>
            )}
            <Button variant="outline" disabled={syncingAll} onClick={() => void syncQueue()}>
              <RefreshCw className={`size-4 ${syncingAll ? "animate-spin" : ""}`} />
              Sync Offline Queue
            </Button>
          </>
        }
      />

      <div className="mb-5 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <div className="flex items-start justify-between rounded-xl border bg-card p-4 shadow-xs">
          <div>
            <p className="text-xs text-muted-foreground">Total Notifications</p>
            <p className="mt-1.5 text-2xl font-bold tabular-nums">{counts.total}</p>
          </div>
          <span className="grid size-9 place-items-center rounded-lg bg-accent text-primary">
            <Bell className="size-4" />
          </span>
        </div>

        <div className="flex items-start justify-between rounded-xl border bg-card p-4 shadow-xs">
          <div>
            <p className="text-xs text-muted-foreground">Pending Offline Ops</p>
            <p className="mt-1.5 text-2xl font-bold tabular-nums">{counts.pending}</p>
          </div>
          <span className="grid size-9 place-items-center rounded-lg bg-warning/15 text-warning-foreground">
            <Clock className="size-4" />
          </span>
        </div>

        <div className="flex items-start justify-between rounded-xl border bg-card p-4 shadow-xs">
          <div>
            <p className="text-xs text-muted-foreground">Failed Deliveries</p>
            <p className="mt-1.5 text-2xl font-bold tabular-nums">{counts.failed}</p>
          </div>
          <span className="grid size-9 place-items-center rounded-lg bg-destructive/10 text-destructive">
            <AlertTriangle className="size-4" />
          </span>
        </div>

        <div className="flex items-start justify-between rounded-xl border bg-card p-4 shadow-xs">
          <div>
            <p className="text-xs text-muted-foreground">Fully Delivered</p>
            <p className="mt-1.5 text-2xl font-bold tabular-nums">{counts.delivered}</p>
          </div>
          <span className="grid size-9 place-items-center rounded-lg bg-success/10 text-success">
            <CheckCircle2 className="size-4" />
          </span>
        </div>
      </div>

      <div className="mb-4 flex flex-wrap items-center gap-2">
        {tabs.map((tab) => (
          <Button
            key={tab.key}
            size="sm"
            variant={filter === tab.key ? "default" : "outline"}
            onClick={() => setFilter(tab.key)}
          >
            {tab.label} ({tab.count})
          </Button>
        ))}
      </div>

      {filtered.length === 0 ? (
        <EmptyState
          title="No notifications in this view"
          text="All items for this filter have been cleared or synced."
        />
      ) : (
        <div className="space-y-3">
          {filtered.map((item) => {
            const needsRetry = item.firebase !== "synced" || item.telegram !== "synced";
            return (
              <div
                key={item.id}
                className="flex flex-col justify-between gap-3 rounded-xl border bg-card p-4 shadow-xs sm:flex-row sm:items-center"
              >
                <div className="min-w-0 space-y-1">
                  <div className="flex items-center gap-2">
                    <Dot t={item.level === "alert" ? "danger" : "info"} />
                    <span className="font-mono text-xs text-muted-foreground">{item.eventId}</span>
                    <span className="font-mono text-xs text-muted-foreground tabular-nums">
                      · Original Detection: {item.time}
                    </span>
                  </div>
                  <p className="text-sm font-medium text-foreground">{item.message}</p>
                  {item.errorReason && (
                    <p className="text-xs text-muted-foreground">{item.errorReason}</p>
                  )}
                </div>

                <div className="flex flex-wrap items-center gap-3">
                  <div className="flex items-center gap-1.5 text-xs">
                    <CloudUpload className="size-3.5 text-muted-foreground" />
                    <span className="text-muted-foreground">Firebase:</span>
                    <SyncPill s={item.firebase} />
                  </div>

                  <div className="flex items-center gap-1.5 text-xs">
                    <Send className="size-3.5 text-muted-foreground" />
                    <span className="text-muted-foreground">Telegram:</span>
                    <SyncPill s={item.telegram} />
                  </div>

                  {needsRetry && (
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={busyId === item.id}
                      onClick={() => void retryItem(item.id)}
                    >
                      <RotateCcw
                        className={`size-3.5 ${busyId === item.id ? "animate-spin" : ""}`}
                      />
                      Retry
                    </Button>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </AppShell>
  );
}
