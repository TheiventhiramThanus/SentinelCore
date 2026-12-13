import { createFileRoute } from "@tanstack/react-router";
import { useEffect, useState } from "react";
import {
  Chart as ChartJS,
  CategoryScale,
  LinearScale,
  PointElement,
  LineElement,
  BarElement,
  ArcElement,
  Title,
  Tooltip,
  Legend,
  Filler,
} from "chart.js";
import { Line, Bar, Doughnut } from "react-chartjs-2";
import { FlaskConical, Target, ShieldAlert, Timer, Activity, Send } from "lucide-react";
import { AppShell } from "@/components/sc/app-shell";
import { useSystem } from "@/components/sc/system-context";
import { PageHeader, Panel, Pill } from "@/components/sc/ui-bits";
import { Skeleton } from "@/components/ui/skeleton";
import { analyticsService } from "@/lib/api/services";
import type { AnalyticsSummary } from "@/lib/api/analytics";
import {
  dailyTrend as demoDaily,
  weeklyTrend as demoWeekly,
  hourlyAlerts as demoHourly,
  experimentalEvaluation as demoEval,
  notificationDeliveryStats as demoDelivery,
} from "@/lib/demo-data";
import { pageHead } from "@/lib/seo";

ChartJS.register(
  CategoryScale,
  LinearScale,
  PointElement,
  LineElement,
  BarElement,
  ArcElement,
  Title,
  Tooltip,
  Legend,
  Filler,
);

export const Route = createFileRoute("/analytics")({
  head: () =>
    pageHead(
      "Analytics",
      "Operational security statistics and experimental AI evaluation results.",
    ),
  component: AnalyticsPage,
});

const commonGrid = { color: "#E2E8F0" };
const commonTick = { color: "#64748B", font: { size: 11 } };

function AnalyticsPage() {
  const { backendOnline } = useSystem();
  const [mounted, setMounted] = useState(false);
  const [liveData, setLiveData] = useState<AnalyticsSummary | null>(null);

  useEffect(() => setMounted(true), []);

  useEffect(() => {
    if (!backendOnline) {
      setLiveData(null);
      return;
    }
    void analyticsService
      .summary()
      .then(setLiveData)
      .catch(() => undefined);
  }, [backendOnline]);

  const daily = liveData ? liveData.daily : demoDaily;
  const weekly = liveData ? liveData.weekly : demoWeekly;
  const hourly = liveData ? liveData.hourlyAlerts : demoHourly;
  const delivery = liveData?.delivery ?? demoDelivery;
  const evalMetrics = liveData?.evaluation ?? demoEval;
  const hasEvaluation = Boolean(liveData?.evaluation);

  const totalKnown = daily.reduce((acc, d) => acc + d.known, 0);
  const totalUnknown = daily.reduce((acc, d) => acc + d.unknown, 0);

  const dailyData = {
    labels: daily.map((d) => d.day),
    datasets: [
      {
        label: "Known Faces",
        data: daily.map((d) => d.known),
        borderColor: "#22C55E",
        backgroundColor: "rgba(34, 197, 94, 0.12)",
        fill: true,
        tension: 0.3,
        pointRadius: 3,
      },
      {
        label: "Unknown Faces",
        data: daily.map((d) => d.unknown),
        borderColor: "#EF4444",
        backgroundColor: "rgba(239, 68, 68, 0.1)",
        fill: true,
        tension: 0.3,
        pointRadius: 3,
      },
    ],
  };

  const weeklyData = {
    labels: weekly.map((w) => w.week),
    datasets: [
      {
        label: "Total Detections",
        data: weekly.map((w) => w.detections),
        backgroundColor: "#2563EB",
        borderRadius: 6,
      },
    ],
  };

  const distributionData = {
    labels: ["Registered Members", "Unknown Individuals"],
    datasets: [
      {
        data: totalKnown + totalUnknown > 0 ? [totalKnown, totalUnknown] : [1, 0],
        backgroundColor: ["#22C55E", "#EF4444"],
        borderColor: "#FFFFFF",
        borderWidth: 2,
      },
    ],
  };

  const hourlyData = {
    labels: hourly.map((h) => h.hour),
    datasets: [
      {
        label: "Security Alerts",
        data: hourly.map((h) => h.alerts),
        backgroundColor: "#F59E0B",
        borderRadius: 5,
      },
    ],
  };

  const deliveryData = {
    labels: ["Firebase Cloud Sync", "Telegram Bot Alerts"],
    datasets: [
      {
        label: "Delivered",
        data: [delivery.firebase.delivered, delivery.telegram.delivered],
        backgroundColor: "#22C55E",
        borderRadius: 5,
      },
      {
        label: "Queued Offline",
        data: [delivery.firebase.queued, delivery.telegram.queued],
        backgroundColor: "#F59E0B",
        borderRadius: 5,
      },
      {
        label: "Failed",
        data: [delivery.firebase.failed, delivery.telegram.failed],
        backgroundColor: "#EF4444",
        borderRadius: 5,
      },
    ],
  };

  const lineBarOptions = {
    responsive: true,
    maintainAspectRatio: false,
    plugins: {
      legend: { position: "bottom" as const, labels: { boxWidth: 10, font: { size: 11 } } },
    },
    scales: {
      x: { grid: { display: false }, ticks: commonTick },
      y: { grid: commonGrid, ticks: commonTick, beginAtZero: true },
    },
  };

  return (
    <AppShell title="Analytics">
      <PageHeader
        title="Security Analytics"
        description="Operational detection metrics from local SQLite logs alongside labelled AI evaluation benchmarks."
        actions={
          <Pill t={backendOnline ? "success" : "neutral"}>
            {backendOnline ? "Live SQLite Telemetry" : "Backend Offline"}
          </Pill>
        }
      />

      <div className="mb-3 flex items-center gap-2">
        <Activity className="size-4 text-primary" />
        <h2 className="text-sm font-semibold uppercase tracking-wide text-muted-foreground">
          Operational Statistics (
          {backendOnline ? "Live Local SQLite Database" : "Waiting for Local Backend"})
        </h2>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Panel title="Daily Detection Trends (Known vs Unknown)">
          <div className="h-64">
            {mounted ? (
              <Line data={dailyData} options={lineBarOptions} />
            ) : (
              <Skeleton className="size-full" />
            )}
          </div>
        </Panel>

        <Panel title="Weekly Detection Volume">
          <div className="h-64">
            {mounted ? (
              <Bar data={weeklyData} options={lineBarOptions} />
            ) : (
              <Skeleton className="size-full" />
            )}
          </div>
        </Panel>

        <Panel title="Known vs Unknown Face Distribution">
          <div className="grid items-center gap-4 sm:grid-cols-[200px_1fr]">
            <div className="mx-auto h-48 w-48">
              {mounted ? (
                <Doughnut
                  data={distributionData}
                  options={{
                    responsive: true,
                    maintainAspectRatio: false,
                    cutout: "66%",
                    plugins: { legend: { display: false } },
                  }}
                />
              ) : (
                <Skeleton className="size-full rounded-full" />
              )}
            </div>
            <div className="space-y-3 text-sm">
              <div className="flex items-center justify-between rounded-lg border p-3">
                <span className="flex items-center gap-2 font-medium">
                  <span className="size-2.5 rounded-full bg-success" />
                  Known Members
                </span>
                <span className="font-bold tabular-nums">{totalKnown}</span>
              </div>
              <div className="flex items-center justify-between rounded-lg border p-3">
                <span className="flex items-center gap-2 font-medium">
                  <span className="size-2.5 rounded-full bg-destructive" />
                  Unknown Faces
                </span>
                <span className="font-bold tabular-nums">{totalUnknown}</span>
              </div>
              <p className="text-xs text-muted-foreground">
                Ratio reflects the past 7 days of local front-door camera detections.
              </p>
            </div>
          </div>
        </Panel>

        <Panel title="Security Alerts by Time of Day">
          <div className="h-64">
            {mounted ? (
              <Bar data={hourlyData} options={lineBarOptions} />
            ) : (
              <Skeleton className="size-full" />
            )}
          </div>
        </Panel>
      </div>

      <div className="mt-4">
        <Panel
          title="Notification & Synchronisation Delivery Statistics"
          action={
            <Pill t="info">
              <Send className="size-3" />
              Independent channels
            </Pill>
          }
        >
          <div className="h-60">
            {mounted ? (
              <Bar data={deliveryData} options={lineBarOptions} />
            ) : (
              <Skeleton className="size-full" />
            )}
          </div>
        </Panel>
      </div>

      <div className="mt-8 mb-3 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <FlaskConical className="size-4 text-primary" />
          <h2 className="text-sm font-semibold uppercase tracking-wide text-muted-foreground">
            Experimental Evaluation Results (Labelled Verification Dataset)
          </h2>
        </div>
        <Pill t="warning">Offline Benchmark · Distinct from Operational Logs</Pill>
      </div>

      <div className="mb-4 rounded-xl border border-primary/20 bg-accent/60 p-3.5 text-xs text-foreground">
        <strong>Evaluation provenance:</strong>{" "}
        {hasEvaluation ? (
          <>
            Metrics below come from <span className="font-medium">{evalMetrics.datasetLabel}</span>{" "}
            evaluated with <span className="font-mono">{evalMetrics.model}</span>
            {evalMetrics.evaluatedAt ? ` on ${evalMetrics.evaluatedAt}` : ""}. They are kept
            distinct from operational household statistics above.
          </>
        ) : (
          "Connect the local Python Flask backend to load verified evaluation benchmark metrics."
        )}
      </div>

      <div className="grid gap-4 sm:grid-cols-3">
        <div className="rounded-xl border bg-card p-5 shadow-xs">
          <div className="flex items-center justify-between">
            <p className="text-sm text-muted-foreground">Recognition Accuracy</p>
            <span className="grid size-9 place-items-center rounded-lg bg-success/10 text-success">
              <Target className="size-4" />
            </span>
          </div>
          <p className="mt-2 text-3xl font-bold tabular-nums">
            {hasEvaluation ? `${evalMetrics.recognitionAccuracyPct}%` : "—"}
          </p>
          <p className="mt-1 text-xs text-muted-foreground">
            {hasEvaluation
              ? `TPR: ${evalMetrics.truePositiveRatePct ?? 0}% on labelled test set`
              : "No evaluation data loaded"}
          </p>
        </div>

        <div className="rounded-xl border bg-card p-5 shadow-xs">
          <div className="flex items-center justify-between">
            <p className="text-sm text-muted-foreground">False Alarm Rate</p>
            <span className="grid size-9 place-items-center rounded-lg bg-destructive/10 text-destructive">
              <ShieldAlert className="size-4" />
            </span>
          </div>
          <p className="mt-2 text-3xl font-bold tabular-nums">
            {hasEvaluation ? `${evalMetrics.falseAlarmRatePct}%` : "—"}
          </p>
          <p className="mt-1 text-xs text-muted-foreground">
            {hasEvaluation
              ? `FRR: ${evalMetrics.falseRejectRatePct ?? 0}% across verified trials`
              : "No evaluation data loaded"}
          </p>
        </div>

        <div className="rounded-xl border bg-card p-5 shadow-xs">
          <div className="flex items-center justify-between">
            <p className="text-sm text-muted-foreground">Avg Detection Response</p>
            <span className="grid size-9 place-items-center rounded-lg bg-accent text-primary">
              <Timer className="size-4" />
            </span>
          </div>
          <p className="mt-2 text-3xl font-bold tabular-nums">
            {hasEvaluation ? `${evalMetrics.avgResponseTimeMs} ms` : "—"}
          </p>
          <p className="mt-1 text-xs text-muted-foreground">
            {hasEvaluation
              ? "Local CPU inference (OpenCV + DeepFace)"
              : "Connect backend to measure"}
          </p>
        </div>
      </div>
    </AppShell>
  );
}
