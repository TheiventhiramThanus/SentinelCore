import { createFileRoute, Link } from "@tanstack/react-router";
import { Users, UserCheck, UserX, Siren, ArrowRight, CheckCircle2, WifiOff } from "lucide-react";
import { AppShell } from "@/components/sc/app-shell";
import { CameraFeed } from "@/components/sc/camera-feed";
import { useSystem } from "@/components/sc/system-context";
import { Panel, Ring, Dot, Pill, type Tone } from "@/components/sc/ui-bits";
import { Button } from "@/components/ui/button";
import { pageHead } from "@/lib/seo";

export const Route = createFileRoute("/")({
  head: () => pageHead("Dashboard", "Live overview of your SentinelCore home security system."),
  component: Dashboard,
});

const fallbackHealth: { name: string; state: string; tone: Tone }[] = [
  { name: "Camera connection", state: "Not connected", tone: "neutral" },
  { name: "Local AI recognition engine", state: "Not connected", tone: "neutral" },
  { name: "SQLite database", state: "Not connected", tone: "neutral" },
  { name: "Evidence storage", state: "Not connected", tone: "neutral" },
  { name: "Firebase connection", state: "Waiting for backend", tone: "neutral" },
  { name: "n8n automation", state: "Waiting for backend", tone: "neutral" },
  { name: "Telegram notification service", state: "Waiting for backend", tone: "neutral" },
];

function Dashboard() {
  const { backendOnline, overview } = useSystem();

  const stats = [
    {
      label: "Registered Members",
      value: backendOnline ? (overview?.stats.registeredMembers ?? 0) : 0,
      sub: backendOnline
        ? `${overview?.stats.enrolledMembers ?? 0} fully enrolled in SQLite`
        : "Connect local backend to load",
      icon: Users,
      t: "text-primary bg-accent",
    },
    {
      label: "Known Face Detections",
      value: backendOnline ? (overview?.stats.knownToday ?? 0) : 0,
      sub: backendOnline ? "Today, since 00:00" : "No live detections",
      icon: UserCheck,
      t: "text-success bg-success/10",
    },
    {
      label: "Unknown Face Detections",
      value: backendOnline ? (overview?.stats.unknownToday ?? 0) : 0,
      sub: backendOnline ? "Confirmed local intrusions today" : "No live intrusions",
      icon: UserX,
      t: "text-destructive bg-destructive/10",
    },
    {
      label: "Today's Security Alerts",
      value: backendOnline ? (overview?.stats.alertsToday ?? 0) : 0,
      sub: backendOnline
        ? `${overview?.stats.pendingQueueCount ?? 0} in offline sync queue`
        : "Backend not connected",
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
      : [];

  const perf = overview?.performance;
  const healthRows = backendOnline && overview ? overview.health : fallbackHealth;

  return (
    <AppShell title="Dashboard">
      <div className="mb-4 flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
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
            <Pill t="neutral">
              <WifiOff className="size-3.5" />
              Backend Not Connected
            </Pill>
            <span>
              Start the local Flask service (<code>python run_backend.py</code>) or configure{" "}
              <code>VITE_SENTINEL_API_URL</code> to view live security data.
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
              {backendOnline
                ? "No security events recorded in local SQLite yet. Start webcam monitoring to detect faces."
                : "No live alerts available. Connect the local SentinelCore backend to stream real-time events."}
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
          action={
            <Pill t={backendOnline ? "success" : "neutral"}>
              {backendOnline ? "Live Host" : "Offline"}
            </Pill>
          }
        >
          <div className="grid grid-cols-2 gap-6 sm:grid-cols-4">
            <Ring
              value={backendOnline && perf ? perf.cpuPct : 0}
              label="CPU Usage"
              sub={backendOnline && perf ? perf.cpuSub : "Unavailable"}
            />
            <Ring
              value={backendOnline && perf ? perf.memoryPct : 0}
              label="Memory"
              sub={backendOnline && perf ? perf.memorySub : "Unavailable"}
              t="success"
            />
            <Ring
              value={backendOnline && perf ? perf.storagePct : 0}
              label="Local Storage"
              sub={backendOnline && perf ? perf.storageSub : "Unavailable"}
              t="warning"
            />
            <Ring
              value={backendOnline && perf ? perf.networkPct : 0}
              label="Network"
              sub={backendOnline && perf ? perf.networkSub : "Unavailable"}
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
