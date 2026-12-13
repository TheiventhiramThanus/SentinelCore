import { useEffect, useRef, useState } from "react";
import {
  Camera,
  Maximize,
  Play,
  Square,
  Volume2,
  VolumeX,
  ShieldCheck,
  ShieldOff,
  VideoOff,
  ScanFace,
  BellOff,
} from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import type { Detection } from "@/lib/demo-data";
import { recognitionService } from "@/lib/api/services";
import { useSystem } from "./system-context";
import { Dot, DetectionPill } from "./ui-bits";

interface OverlayBox {
  x: number;
  y: number;
  w: number;
  h: number;
  label: string;
  borderClass: string;
  badgeClass: string;
}

const toneForState: Record<Detection, { borderClass: string; badgeClass: string }> = {
  known: {
    borderClass: "border-success",
    badgeClass: "bg-success text-success-foreground",
  },
  unknown: {
    borderClass: "border-destructive",
    badgeClass: "bg-destructive text-destructive-foreground",
  },
  uncertain: {
    borderClass: "border-warning",
    badgeClass: "bg-warning text-warning-foreground",
  },
  none: {
    borderClass: "border-border",
    badgeClass: "bg-muted text-foreground",
  },
};

// Clearly labelled demonstration bounding boxes — used only when the local Flask AI engine is offline.
const overlayByState: Record<Detection, OverlayBox[]> = {
  known: [
    {
      x: 34,
      y: 20,
      w: 24,
      h: 42,
      label: "Rahul Sharma · 96%",
      ...toneForState.known,
    },
  ],
  unknown: [
    {
      x: 42,
      y: 22,
      w: 24,
      h: 40,
      label: "Unknown Individual · 41%",
      ...toneForState.unknown,
    },
  ],
  uncertain: [
    {
      x: 38,
      y: 24,
      w: 22,
      h: 38,
      label: "Uncertain Match · 63%",
      ...toneForState.uncertain,
    },
  ],
  none: [],
};

const defaultMultiBoxes: OverlayBox[] = [
  {
    x: 18,
    y: 22,
    w: 18,
    h: 34,
    label: "Rahul Sharma · 96%",
    ...toneForState.known,
  },
  {
    x: 54,
    y: 25,
    w: 17,
    h: 31,
    label: "Unknown · 41%",
    ...toneForState.unknown,
  },
  {
    x: 76,
    y: 29,
    w: 15,
    h: 26,
    label: "Uncertain · 63%",
    ...toneForState.uncertain,
  },
];

export function CameraFeed({
  tall,
  previewState,
  showDemoOverlayWhenStopped = true,
}: {
  tall?: boolean;
  previewState?: Detection;
  showDemoOverlayWhenStopped?: boolean;
}) {
  const {
    armed,
    setArmed,
    monitoring,
    setMonitoring,
    muted,
    setMuted,
    alarmActive,
    setAlarmActive,
    silenceAlarm,
    cameraName,
    backendOnline,
    liveDetection,
    setLiveDetection,
    refreshSystem,
  } = useSystem();
  const video = useRef<HTMLVideoElement>(null);
  const captureCanvas = useRef<HTMLCanvasElement>(null);
  const wrap = useRef<HTMLDivElement>(null);
  const analyzingRef = useRef(false);
  const [now, setNow] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const update = () => setNow(new Date().toLocaleString());
    update();
    const t = setInterval(update, 1000);
    return () => clearInterval(t);
  }, []);

  useEffect(() => {
    if (!monitoring) return;
    let stream: MediaStream | null = null;
    if (!navigator.mediaDevices?.getUserMedia) {
      setError("Webcam API is not available in this browser context.");
      setMonitoring(false);
      return;
    }
    navigator.mediaDevices
      .getUserMedia({ video: { width: 640, height: 480 } })
      .then((s) => {
        stream = s;
        if (video.current) video.current.srcObject = s;
        setError(null);
      })
      .catch(() => {
        setError("Camera access was blocked or no laptop webcam was detected.");
        setMonitoring(false);
      });
    return () => {
      stream?.getTracks().forEach((tr) => tr.stop());
    };
  }, [monitoring, setMonitoring]);

  // Real-time laptop webcam frame streaming to local OpenCV + DeepFace Flask backend
  useEffect(() => {
    if (!monitoring || !backendOnline) return;
    const interval = setInterval(() => {
      if (analyzingRef.current) return;
      const vid = video.current;
      const canvas = captureCanvas.current;
      if (!vid || !canvas || vid.readyState < 2) return;
      const ctx = canvas.getContext("2d");
      if (!ctx) return;

      canvas.width = 480;
      canvas.height = 360;
      ctx.drawImage(vid, 0, 0, 480, 360);
      const frameDataUrl = canvas.toDataURL("image/jpeg", 0.78);

      analyzingRef.current = true;
      void recognitionService
        .analyzeFrame(frameDataUrl)
        .then((res) => {
          setLiveDetection(res);
          if (res.alarmActive !== undefined) {
            setAlarmActive(res.alarmActive);
          }
          if (res.loggedEventId) {
            void refreshSystem();
          }
        })
        .catch(() => undefined)
        .finally(() => {
          analyzingRef.current = false;
        });
    }, 750);

    return () => clearInterval(interval);
  }, [monitoring, backendOnline, setLiveDetection, setAlarmActive, refreshSystem]);

  const usingRealAi = monitoring && backendOnline && liveDetection !== null;

  const boxes: OverlayBox[] = usingRealAi
    ? liveDetection.boxes.map((b) => ({
        x: b.x,
        y: b.y,
        w: b.w,
        h: b.h,
        label: b.label,
        ...toneForState[b.state],
      }))
    : backendOnline && !previewState
      ? []
      : previewState
        ? overlayByState[previewState]
        : defaultMultiBoxes;

  const activeState: Detection = usingRealAi
    ? liveDetection.state
    : (previewState ?? (backendOnline ? "none" : "known"));

  const recognisedText = usingRealAi
    ? liveDetection.state === "known"
      ? `${liveDetection.memberName ?? "Member"} (${liveDetection.confidence ?? 0}%)`
      : liveDetection.state === "unknown"
        ? `Unfamiliar Individual (${liveDetection.confidence ?? 0}%)`
        : liveDetection.state === "uncertain"
          ? `Uncertain Match (${liveDetection.confidence ?? 0}%)`
          : "No Face in Frame"
    : activeState === "known"
      ? "Rahul Sharma (Demo)"
      : activeState === "unknown"
        ? "Unfamiliar Individual"
        : activeState === "uncertain"
          ? "Uncertain Recognition"
          : "No Face Detected";

  const showBoxes =
    usingRealAi ||
    (!backendOnline && (monitoring || showDemoOverlayWhenStopped)) ||
    Boolean(previewState);

  return (
    <div ref={wrap} className="flex flex-col overflow-hidden rounded-xl border bg-card shadow-xs">
      <div
        className={cn(
          "relative bg-camera text-camera-foreground",
          tall ? "aspect-video lg:min-h-[480px]" : "aspect-video",
        )}
      >
        {monitoring ? (
          <video
            ref={video}
            autoPlay
            playsInline
            muted
            className="absolute inset-0 size-full object-cover"
          />
        ) : (
          <div className="absolute inset-0 grid place-items-center p-6 text-center">
            <div className="max-w-xs">
              <VideoOff className="mx-auto size-10 opacity-50" />
              <p className="mt-2.5 text-sm font-medium opacity-85">
                {error ?? "Laptop webcam monitoring is in standby"}
              </p>
              <p className="mt-1 text-xs opacity-60">
                Press Start Monitoring to stream live frames to local AI recognition.
              </p>
            </div>
          </div>
        )}
        <canvas ref={captureCanvas} className="hidden" />

        {showBoxes &&
          boxes.map((b, idx) => (
            <div
              key={`${b.label}-${idx}`}
              className={cn(
                "pointer-events-none absolute rounded-sm border-2 transition-all",
                b.borderClass,
              )}
              style={{
                left: `${b.x}%`,
                top: `${b.y}%`,
                width: `${b.w}%`,
                height: `${b.h}%`,
              }}
            >
              <span
                className={cn(
                  "absolute -top-6 left-0 whitespace-nowrap rounded px-1.5 py-0.5 text-[11px] font-semibold",
                  b.badgeClass,
                )}
              >
                {b.label}
              </span>
            </div>
          ))}

        <div className="absolute left-3 top-3 flex items-center gap-2 rounded-md bg-camera/85 px-2.5 py-1 text-xs font-medium">
          <Camera className="size-3.5" />
          <span>{cameraName}</span>
        </div>

        <div className="absolute right-3 top-3 flex items-center gap-2 rounded-md bg-camera/85 px-2.5 py-1 text-xs font-semibold">
          <Dot t={monitoring ? "danger" : "neutral"} live={monitoring} />
          <span>{monitoring ? "LIVE" : "STANDBY"}</span>
        </div>

        <div className="absolute bottom-3 left-3 rounded-md bg-camera/85 px-2.5 py-1 font-mono text-xs tabular-nums">
          {now || "--"}
        </div>

        {backendOnline ? (
          <div className="absolute bottom-3 right-3 rounded-md bg-success px-2 py-1 text-[11px] font-semibold text-success-foreground">
            {usingRealAi
              ? `Local AI Active · ${liveDetection.latencyMs ?? 0} ms`
              : "Local Flask AI Ready"}
          </div>
        ) : (
          <div className="absolute bottom-3 right-3 rounded-md bg-warning px-2 py-1 text-[11px] font-semibold text-warning-foreground">
            Demo overlay · Local AI engine offline
          </div>
        )}
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 border-t bg-muted/30 px-3 py-2 text-xs">
        <div className="flex items-center gap-2">
          <ScanFace className="size-4 text-primary" />
          <span className="font-medium text-foreground">{recognisedText}</span>
          <DetectionPill type={activeState} />
        </div>
        <span className="text-muted-foreground">
          {usingRealAi
            ? "OpenCV + DeepFace local inference"
            : monitoring
              ? "Webcam stream active"
              : "Standby mode"}
        </span>
      </div>

      <div className="flex flex-wrap items-center gap-2 border-t p-3">
        <Button
          size="sm"
          variant={armed ? "default" : "outline"}
          onClick={() => {
            setArmed(!armed);
            toast(armed ? "System disarmed" : "System armed");
          }}
        >
          {armed ? <ShieldCheck className="size-4" /> : <ShieldOff className="size-4" />}
          {armed ? "Armed" : "Disarmed"}
        </Button>

        <Button
          size="sm"
          variant="outline"
          onClick={() => {
            setMonitoring(!monitoring);
            toast(monitoring ? "Monitoring stopped" : "Starting laptop webcam monitoring");
          }}
        >
          {monitoring ? <Square className="size-4" /> : <Play className="size-4" />}
          {monitoring ? "Stop monitoring" : "Start monitoring"}
        </Button>

        <Button
          size="sm"
          variant="outline"
          onClick={() => {
            setMuted(!muted);
            toast(muted ? "Local alarm unmuted" : "Local alarm muted");
          }}
          aria-label={muted ? "Unmute alarm" : "Mute alarm"}
        >
          {muted ? <VolumeX className="size-4" /> : <Volume2 className="size-4" />}
          {muted ? "Alarm muted" : "Alarm active"}
        </Button>

        {alarmActive && (
          <Button
            size="sm"
            variant="destructive"
            onClick={() => {
              void silenceAlarm();
              toast.success("Intrusion alarm silenced");
            }}
          >
            <BellOff className="size-4" />
            Silence Alarm
          </Button>
        )}

        <Button
          size="sm"
          variant="ghost"
          className="ml-auto"
          aria-label="Fullscreen"
          onClick={() =>
            void wrap.current
              ?.requestFullscreen()
              .catch(() => toast.error("Fullscreen mode is unavailable"))
          }
        >
          <Maximize className="size-4" />
        </Button>
      </div>
    </div>
  );
}
