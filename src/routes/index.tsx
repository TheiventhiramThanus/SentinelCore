import { createFileRoute, Link } from "@tanstack/react-router";
import { Users, UserCheck, UserX, Siren, ArrowRight, CheckCircle2 } from "lucide-react";
import { AppShell } from "@/components/sc/app-shell";
import { CameraFeed } from "@/components/sc/camera-feed";
import { useSystem } from "@/components/sc/system-context";
import { Panel, Ring, Dot, DemoBadge, Pill, type Tone } from "@/components/sc/ui-bits";
import { Button } from "@/components/ui/button";
import { members } from "@/lib/demo-data";
import { pageHead } from "@/lib/seo";

export const Route = createFileRoute("/")({
  head: () => pageHead("Dashboard", "Live overview of your SentinelCore home security system."),
  component: Dashboard,
});

const demoAlerts: { id: string; text: string; time: string; t: Tone }[] = [
  { id: "a1", text: "Unknown face detected — Front Door", time: "09:12:44", t: "danger" },
  { id: "a2", text: "Alarm activated (local siren)", time: "09:12:46", t: "danger" },
  { id: "a3", text: "Evidence captured · IMG-0001", time: "09:12:47", t: "info" },
  { id: "a4", text: "Telegram alert queued (offline)", time: "09:12:48", t: "warning" },
  { id: "a5", text: "Firebase sync completed · 4 events", time: "09:15:02", t: "success" },
  { id: "a6", text: "Priya Sharma recognised", time: "09:05:10", t: "success" },
  { id: "a7", text: "Uncertain recognition — review", time: "08:51:33", t: "warning" },
];

const fallbackHealth: { name: string; state: string; tone: Tone }[] = [
  { name: "Camera connection", state: "Not connected", tone: "neutral" },
  { name: "Local AI recognition engine", state: "Not connected", tone: "neutral" },
  { name: "SQLite database", state: "Not connected", tone: "neutral" },
  { name: "Evidence storage", state: "Not connected", tone: "neutral" },
  { name: "Firebase connection", state: "Not configured", tone: "warning" },
  { name: "n8n automation", state: "Not configured", tone: "warning" },
  { name: "Telegram notification service", state: "Not configured", tone: "warning" },
];

function Dashboard() {
  const { backendOnline, overview } = useSystem();

  const stats = [
    {
      label: "Registered Members",
      value: backendOnline ? (overview?.stats.registeredMembers ?? 0) : members.length,
      sub: backendOnline
        ? `${overview?.stats.enrolledMembers ?? 0} fully enrolled in SQLite`
        : "4 fully enrolled",
      icon: Users,
      t: "text-primary bg-accent",
    },
    {
      label: "Known Face Detections",
      value: backendOnline ? (overview?.stats.knownToday ?? 0) : 128,
      sub: "Today, since 00:00",
      icon: UserCheck,
      t: "text-success bg-success/10",
    },
    {
      label: "Unknown Face Detections",
      value: backendOnline ? (overview?.stats.unknownToday ?? 0) : 3,
      sub: backendOnline ? "Confirmed local intrusions today" : "2 confirmed intrusions",
      icon: UserX,
      t: "text-destructive bg-destructive/10",
    },
    {
      label: "Today's Security Alerts",
      value: backendOnline ? (overview?.stats.alertsToday ?? 0) : 5,
      sub: backendOnline
        ? `${overview?.stats.pendingQueueCount ?? 0} in offline sync queue`
        : "1 awaiting review",
      icon: Siren,
      t: "text-warning bg-warning/15",
    },
  ];

  const liveAlerts =
    backendOnline && overview
      ? overview.stats.recentEvents.map((ev) => {
          const tone: Tone =
            ev.type === "unknown"
              ? "danger"
              : ev.type === "uncertain"
                ? "warning"
                : ev.type === "known"
                  ? "success"
                  : "neutral";
          const label =
            ev.type === "unknown"
              ? `Unknown face · Alarm & ${ev.evidenceId ?? "snapshot"} (FB:${ev.firebase} / TG:${ev.telegram})`
              : ev.type === "uncertain"
                ? `Uncertain match · ${ev.evidenceId ?? "review"}`
                : ev.type === "known"
                  ? `${ev.member ?? "Member"} recognised (${ev.confidence ?? 0}%)`
                  : "Monitoring event";
          return {
            id: ev.id,
            text: label,
            time: ev.time.slice(11),
            t: tone,
          };
        })
      : demoAlerts;

  const perf = overview?.performance;
  const healthRows = backendOnline && overview ? overview.health : fallbackHealth;

  return (
    <AppShell title="Dashboard">
      <div className="mb-4 flex items-center gap-2 text-sm text-muted-foreground">
        {backendOnline ? (
          <>
            <Pill t="success">
              <CheckCircle2 className="size-3.5" />
              Live Local Service
            </Pill>
            <span>
              Connected to local Python Flask + SQLite + OpenCV engine. Core protection runs
              independently of cloud connectivity.
            </span>
          </>
        ) : (
          <>
            <DemoBadge />
            <span>
              Figures below are sample values until the local Flask service (`python
              run_backend.py`) is started.
            </span>
          </>
        )}
      </div>

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {stats.map((s) => (
          <div
            key={s.label}
            className="flex items-start justify-between rounded-xl border bg-card p-5 shadow-xs"
          >
            <div>
              <p className="text-sm text-muted-foreground">{s.label}</p>
              <p className="mt-2 text-3xl font-bold tabular-nums">{s.value}</p>
              <p className="mt-1 text-xs text-muted-foreground">{s.sub}</p>
            </div>
            <span className={`grid size-11 place-items-center rounded-lg ${s.t}`}>
              <s.icon className="size-5" />
            </span>
          </div>
        ))}
      </div>

      <div className="mt-4 grid gap-4 xl:grid-cols-[minmax(0,7fr)_minmax(0,3fr)]">
        <CameraFeed />
        <Panel title="Recent Security Alerts" className="flex flex-col">
          {liveAlerts.length === 0 ? (
            <p className="flex-1 py-8 text-center text-xs text-muted-foreground">
              No security events recorded in local SQLite yet. Start webcam monitoring to detect
              faces.
            </p>
          ) : (
            <ul className="flex-1 space-y-3">
              {liveAlerts.map((a) => (
                <li
                  key={a.id}
                  className="grid grid-cols-[auto_minmax(0,1fr)_auto] items-center gap-3 text-sm"
                >
                  <Dot t={a.t} />
                  <span className="truncate" title={a.text}>
                    {a.text}
                  </span>
                  <span className="font-mono text-xs text-muted-foreground">{a.time}</span>
                </li>
              ))}
            </ul>
          )}
          <Button asChild variant="outline" className="mt-4 w-full">
            <Link to="/events">
              View All Events <ArrowRight />
            </Link>
          </Button>
        </Panel>
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <Panel
          title="System Performance"
          action={backendOnline ? <Pill t="success">Live Host</Pill> : <DemoBadge />}
        >
          <div className="grid grid-cols-2 gap-6 sm:grid-cols-4">
            <Ring
              value={backendOnline && perf ? perf.cpuPct : 34}
              label="CPU Usage"
              sub={backendOnline && perf ? perf.cpuSub : "4 cores"}
            />
            <Ring
              value={backendOnline && perf ? perf.memoryPct : 58}
              label="Memory"
              sub={backendOnline && perf ? perf.memorySub : "4.6 / 8 GB"}
              t="success"
            />
            <Ring
              value={backendOnline && perf ? perf.storagePct : 72}
              label="Local Storage"
              sub={backendOnline && perf ? perf.storageSub : "72 / 100 GB"}
              t="warning"
            />
            <Ring
              value={backendOnline && perf ? perf.networkPct : 96}
              label="Network"
              sub={backendOnline && perf ? perf.networkSub : "LAN stable"}
              t={backendOnline && perf && perf.networkPct < 50 ? "warning" : "success"}
            />
          </div>
        </Panel>

        <Panel title="System Health">
          <ul className="divide-y">
            {healthRows.map((h) => (
              <li key={h.name} className="flex items-center justify-between py-2.5 text-sm">
                <span>{h.name}</span>
                <span className="flex items-center gap-2 text-muted-foreground">
                  <Dot t={h.tone} />
                  {h.state}
                </span>
              </li>
            ))}
          </ul>
        </Panel>
      </div>
    </AppShell>
  );
}
