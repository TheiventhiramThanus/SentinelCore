import { createFileRoute } from "@tanstack/react-router";
import { useEffect, useState } from "react";
import {
  Camera,
  Cpu,
  Clock,
  ShieldCheck,
  ShieldOff,
  Volume2,
  VolumeX,
  BellOff,
  UserCheck,
  AlertTriangle,
  HelpCircle,
  UserMinus,
} from "lucide-react";
import { toast } from "sonner";
import { AppShell } from "@/components/sc/app-shell";
import { CameraFeed } from "@/components/sc/camera-feed";
import { useSystem } from "@/components/sc/system-context";
import { PageHeader, Panel, DetectionPill, Dot, Pill } from "@/components/sc/ui-bits";
import { Button } from "@/components/ui/button";
import type { Detection, Member } from "@/lib/demo-data";
import { membersService, recognitionService } from "@/lib/api/services";
import type { RecognitionStatus } from "@/lib/api/recognition";
import { pageHead } from "@/lib/seo";

export const Route = createFileRoute("/monitor")({
  head: () =>
    pageHead("Live Monitor", "Full-size live camera monitoring and facial recognition results."),
  component: LiveMonitorPage,
});

function formatDuration(totalSeconds: number): string {
  const hrs = Math.floor(totalSeconds / 3600);
  const mins = Math.floor((totalSeconds % 3600) / 60);
  const secs = totalSeconds % 60;
  return [hrs, mins, secs].map((v) => String(v).padStart(2, "0")).join(":");
}

function LiveMonitorPage() {
  const {
    armed,
    setArmed,
    monitoring,
    muted,
    setMuted,
    alarmActive,
    silenceAlarm,
    sessionSeconds,
    cameraName,
    backendOnline,
    overview,
    liveDetection,
  } = useSystem();
  const [recStatus, setRecStatus] = useState<RecognitionStatus | null>(null);
  const [enrolledMembers, setEnrolledMembers] = useState<Member[]>([]);

  useEffect(() => {
    if (!backendOnline) {
      setRecStatus(null);
      setEnrolledMembers([]);
      return;
    }
    void recognitionService
      .status()
      .then(setRecStatus)
      .catch(() => undefined);
    void membersService
      .list()
      .then(setEnrolledMembers)
      .catch(() => undefined);
  }, [backendOnline]);

  const effectiveState: Detection = backendOnline && liveDetection ? liveDetection.state : "none";

  const matchedMember = liveDetection?.memberId
    ? enrolledMembers.find((m) => m.id === liveDetection.memberId)
    : undefined;

  const recentList =
    backendOnline && overview
      ? overview.stats.recentEvents.slice(0, 6).map((e) => ({
          id: e.id,
          time: e.time.slice(11),
          type: e.type,
          label:
            e.type === "known"
              ? (e.member ?? "Registered member")
              : e.type === "unknown"
                ? "Unfamiliar individual"
                : e.type === "uncertain"
                  ? "Uncertain match"
                  : "No face",
          confidence: e.confidence,
          camera: e.camera,
        }))
      : [];

  return (
    <AppShell title="Live Monitor">
      <PageHeader
        title="Live Monitor"
        description="Full-size real-time laptop webcam monitoring, OpenCV + DeepFace facial overlays and local alarm controls."
        actions={
          <Pill t={backendOnline ? "success" : "neutral"}>
            {backendOnline ? "Live AI Pipeline" : "Backend Offline"}
          </Pill>
        }
      />

      <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border bg-card px-4 py-3 shadow-xs">
        <div className="flex items-center gap-2 text-xs text-muted-foreground">
          <Dot t={backendOnline ? "success" : "neutral"} live={monitoring && backendOnline} />
          <span className="font-medium text-foreground">
            {backendOnline
              ? monitoring
                ? "Streaming frames to local OpenCV + DeepFace engine"
                : "Local AI engine connected — press Start Monitoring"
              : "Connect the local Python Flask backend to enable live facial recognition"}
          </span>
        </div>
        <div className="flex items-center gap-2 text-xs text-muted-foreground">
          <Clock className="size-3.5 text-primary" />
          <span>Session duration:</span>
          <span className="font-mono font-semibold text-foreground tabular-nums">
            {formatDuration(sessionSeconds)}
          </span>
        </div>
      </div>

      <div className="grid gap-4 xl:grid-cols-[minmax(0,7fr)_minmax(0,3fr)]">
        <div className="space-y-4">
          <CameraFeed tall />

          <div className="grid gap-4 sm:grid-cols-2">
            <Panel title="Camera Connection Status">
              <div className="space-y-2.5 text-sm">
                <div className="flex items-center justify-between">
                  <span className="flex items-center gap-2 text-muted-foreground">
                    <Camera className="size-4" /> Source
                  </span>
                  <span className="font-medium">{cameraName}</span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-muted-foreground">Laptop Webcam</span>
                  <Pill t={monitoring ? "success" : "neutral"}>
                    <Dot t={monitoring ? "success" : "neutral"} live={monitoring} />
                    {monitoring ? "Streaming" : "Standby"}
                  </Pill>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-muted-foreground">Local Flask API</span>
                  <Pill t={backendOnline ? "success" : "neutral"}>
                    {backendOnline ? "Connected" : "Not connected"}
                  </Pill>
                </div>
              </div>
            </Panel>

            <Panel title="Local AI Recognition Engine">
              <div className="space-y-2.5 text-sm">
                <div className="flex items-center justify-between">
                  <span className="flex items-center gap-2 text-muted-foreground">
                    <Cpu className="size-4" /> Pipeline
                  </span>
                  <span className="font-medium">{recStatus?.engine ?? "OpenCV + DeepFace"}</span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-muted-foreground">Configured Model</span>
                  <span className="font-mono text-xs font-medium">{recStatus?.model ?? "—"}</span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-muted-foreground">Engine State</span>
                  <Pill t={backendOnline ? "success" : "neutral"}>
                    {backendOnline
                      ? `Online (${liveDetection?.latencyMs ?? recStatus?.avgLatencyMs ?? 0} ms)`
                      : "Offline"}
                  </Pill>
                </div>
              </div>
            </Panel>
          </div>
        </div>

        <div className="space-y-4">
          <Panel title="Live Detection Result" action={<DetectionPill type={effectiveState} />}>
            {effectiveState === "known" && matchedMember && (
              <div className="space-y-3">
                <div className="flex items-center gap-3 rounded-lg border bg-success/5 p-3">
                  <div className="grid size-11 shrink-0 place-items-center rounded-full bg-success/15 font-bold text-success">
                    {matchedMember.initials}
                  </div>
                  <div className="min-w-0">
                    <p className="truncate font-semibold">{matchedMember.name}</p>
                    <p className="text-xs text-muted-foreground">
                      {matchedMember.relationship} · ID {matchedMember.id}
                    </p>
                  </div>
                  <UserCheck className="ml-auto size-5 shrink-0 text-success" />
                </div>
                <dl className="grid grid-cols-2 gap-2 text-xs">
                  <div className="rounded-lg bg-muted/60 p-2.5">
                    <dt className="text-muted-foreground">Confidence</dt>
                    <dd className="mt-0.5 font-semibold text-success">
                      {liveDetection?.confidence ?? 0}%
                    </dd>
                  </div>
                  <div className="rounded-lg bg-muted/60 p-2.5">
                    <dt className="text-muted-foreground">Enrolled samples</dt>
                    <dd className="mt-0.5 font-semibold">{matchedMember.samples} frames</dd>
                  </div>
                  <div className="rounded-lg bg-muted/60 p-2.5">
                    <dt className="text-muted-foreground">Registered</dt>
                    <dd className="mt-0.5 font-medium">{matchedMember.registered}</dd>
                  </div>
                  <div className="rounded-lg bg-muted/60 p-2.5">
                    <dt className="text-muted-foreground">Last recognised</dt>
                    <dd className="mt-0.5 font-medium">{matchedMember.lastSeen}</dd>
                  </div>
                </dl>
              </div>
            )}

            {effectiveState === "unknown" && (
              <div className="space-y-3">
                <div className="flex items-start gap-3 rounded-lg border border-destructive/30 bg-destructive/10 p-3">
                  <AlertTriangle className="mt-0.5 size-5 shrink-0 text-destructive" />
                  <div className="text-xs">
                    <p className="font-semibold text-destructive">
                      Confirmed unfamiliar individual
                    </p>
                    <p className="mt-1 text-muted-foreground">
                      Confidence below household threshold ({liveDetection?.confidence ?? 0}%).
                      Local alarm and evidence snapshot trigger automatically when armed.
                    </p>
                  </div>
                </div>
                <Button
                  size="sm"
                  variant="destructive"
                  className="w-full"
                  disabled={!alarmActive}
                  onClick={() => {
                    void silenceAlarm();
                    toast.success("Local alarm silenced");
                  }}
                >
                  <BellOff className="size-4" />
                  Silence alarm
                </Button>
              </div>
            )}

            {effectiveState === "uncertain" && (
              <div className="flex items-start gap-3 rounded-lg border border-warning/40 bg-warning/10 p-3">
                <HelpCircle className="mt-0.5 size-5 shrink-0 text-warning-foreground" />
                <div className="text-xs">
                  <p className="font-semibold text-warning-foreground">
                    Uncertain recognition ({liveDetection?.confidence ?? 0}%)
                  </p>
                  <p className="mt-1 text-muted-foreground">
                    Partial face angle or low lighting detected. Holding confirmation window before
                    raising intrusion alarm.
                  </p>
                </div>
              </div>
            )}

            {effectiveState === "none" && (
              <div className="flex items-start gap-3 rounded-lg border bg-muted/40 p-3">
                <UserMinus className="mt-0.5 size-5 shrink-0 text-muted-foreground" />
                <div className="text-xs">
                  <p className="font-semibold text-foreground">No face detected in frame</p>
                  <p className="mt-1 text-muted-foreground">
                    {backendOnline
                      ? "Camera is idle or scanning background without a frontal face."
                      : "Start your local Flask backend to run real-time detection."}
                  </p>
                </div>
              </div>
            )}
          </Panel>

          <Panel title="Quick Security Controls">
            <div className="grid grid-cols-2 gap-2">
              <Button
                variant={armed ? "default" : "outline"}
                size="sm"
                onClick={() => {
                  setArmed(!armed);
                  toast(armed ? "System disarmed" : "System armed");
                }}
              >
                {armed ? <ShieldCheck className="size-4" /> : <ShieldOff className="size-4" />}
                {armed ? "Armed" : "Disarmed"}
              </Button>
              <Button
                variant="outline"
                size="sm"
                onClick={() => {
                  setMuted(!muted);
                  toast(muted ? "Alarm unmuted" : "Alarm muted");
                }}
              >
                {muted ? <VolumeX className="size-4" /> : <Volume2 className="size-4" />}
                {muted ? "Unmute" : "Mute"}
              </Button>
            </div>
          </Panel>

          <Panel
            title="Recent Detection History"
            action={
              <Pill t={backendOnline ? "info" : "neutral"}>
                {backendOnline ? "SQLite" : "Offline"}
              </Pill>
            }
          >
            {recentList.length === 0 ? (
              <p className="py-4 text-center text-xs text-muted-foreground">
                No detections recorded yet.
              </p>
            ) : (
              <ul className="divide-y">
                {recentList.map((entry) => (
                  <li
                    key={entry.id}
                    className="flex items-center justify-between gap-2 py-2.5 text-xs"
                  >
                    <div className="min-w-0">
                      <p className="truncate font-medium text-foreground">{entry.label}</p>
                      <p className="font-mono text-[11px] text-muted-foreground">
                        {entry.time} · {entry.camera}
                        {entry.confidence !== null ? ` · ${entry.confidence}%` : ""}
                      </p>
                    </div>
                    <DetectionPill type={entry.type} />
                  </li>
                ))}
              </ul>
            )}
          </Panel>
        </div>
      </div>
    </AppShell>
  );
}
