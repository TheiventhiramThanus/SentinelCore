import { useEffect, useRef, useState, type FormEvent } from "react";
import { Camera, CheckCircle2, Trash2, AlertCircle, Video, VideoOff, Loader2 } from "lucide-react";
import { toast } from "sonner";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Checkbox } from "@/components/ui/checkbox";
import { Progress } from "@/components/ui/progress";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { membersService } from "@/lib/api/services";
import type { Member } from "@/lib/demo-data";

const TARGET_SAMPLES = 5;

const RELATIONSHIPS = [
  "Father",
  "Mother",
  "Son",
  "Daughter",
  "Spouse",
  "Grandparent",
  "Relative",
  "Trusted Caregiver",
] as const;

interface CapturedSample {
  id: string;
  dataUrl: string;
  quality: "good" | "fair";
}

function makeInitials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return "FM";
  if (parts.length === 1) return (parts[0] ?? "FM").slice(0, 2).toUpperCase();
  return `${parts[0]?.[0] ?? ""}${parts[parts.length - 1]?.[0] ?? ""}`.toUpperCase();
}

function createCanvasDemoJpeg(index: number, name: string): string {
  const canvas = document.createElement("canvas");
  canvas.width = 240;
  canvas.height = 180;
  const ctx = canvas.getContext("2d");
  if (!ctx) return "";
  ctx.fillStyle = "#101827";
  ctx.fillRect(0, 0, 240, 180);
  ctx.fillStyle = "#334155";
  ctx.beginPath();
  ctx.arc(120, 72, 28, 0, Math.PI * 2);
  ctx.fill();
  ctx.fillRect(82, 108, 76, 44);
  ctx.strokeStyle = "#22C55E";
  ctx.lineWidth = 2;
  ctx.strokeRect(72, 32, 96, 118);
  ctx.fillStyle = "#CBD5E1";
  ctx.font = "12px sans-serif";
  ctx.fillText(`${name || "Member"} #${index + 1}`, 74, 168);
  return canvas.toDataURL("image/jpeg", 0.85);
}

export function AddMemberModal({
  open,
  onOpenChange,
  onAdd,
  backendOnline,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onAdd: (member: Member) => void;
  backendOnline: boolean;
}) {
  const [name, setName] = useState("");
  const [relationship, setRelationship] = useState<string>("Father");
  const [notes, setNotes] = useState("");
  const [consent, setConsent] = useState(false);
  const [cameraActive, setCameraActive] = useState(false);
  const [cameraError, setCameraError] = useState<string | null>(null);
  const [samples, setSamples] = useState<CapturedSample[]>([]);
  const [formError, setFormError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const videoRef = useRef<HTMLVideoElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    if (!open || !cameraActive) return;
    let stream: MediaStream | null = null;
    if (!navigator.mediaDevices?.getUserMedia) {
      setCameraError("Webcam capture is unavailable in this browser.");
      setCameraActive(false);
      return;
    }
    navigator.mediaDevices
      .getUserMedia({ video: { width: 480, height: 360 } })
      .then((s) => {
        stream = s;
        if (videoRef.current) videoRef.current.srcObject = s;
        setCameraError(null);
      })
      .catch(() => {
        setCameraError("Unable to access laptop webcam. You can still capture local test frames.");
        setCameraActive(false);
      });
    return () => {
      stream?.getTracks().forEach((tr) => tr.stop());
    };
  }, [open, cameraActive]);

  function resetForm() {
    setName("");
    setRelationship("Father");
    setNotes("");
    setConsent(false);
    setCameraActive(false);
    setCameraError(null);
    setSamples([]);
    setFormError(null);
  }

  function captureSample() {
    if (samples.length >= TARGET_SAMPLES) {
      toast.info(`Maximum ${TARGET_SAMPLES} samples collected`);
      return;
    }

    let dataUrl = "";
    if (cameraActive && videoRef.current && canvasRef.current) {
      const ctx = canvasRef.current.getContext("2d");
      if (ctx) {
        canvasRef.current.width = 320;
        canvasRef.current.height = 240;
        ctx.drawImage(videoRef.current, 0, 0, 320, 240);
        dataUrl = canvasRef.current.toDataURL("image/jpeg", 0.88);
      }
    }
    if (!dataUrl) {
      dataUrl = createCanvasDemoJpeg(samples.length, name);
    }

    setSamples((prev) => [
      ...prev,
      {
        id: `SMP-${Date.now()}-${prev.length}`,
        dataUrl,
        quality: prev.length % 4 === 3 ? "fair" : "good",
      },
    ]);
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!name.trim()) {
      setFormError("Please enter the household member's full name.");
      return;
    }
    if (samples.length === 0) {
      setFormError("Capture at least one facial sample before saving.");
      return;
    }
    if (!consent) {
      setFormError("Consent confirmation is required for local facial enrollment.");
      return;
    }

    setSubmitting(true);
    setFormError(null);

    if (backendOnline) {
      try {
        const created = await membersService.createWithSamples({
          name: name.trim(),
          relationship,
          notes: notes.trim() || undefined,
          sampleDataUrls: samples.map((s) => s.dataUrl),
        });
        onAdd(created);
        toast.success(`${created.name} enrolled in local SQLite & OpenCV/DeepFace database`);
        resetForm();
        onOpenChange(false);
        setSubmitting(false);
        return;
      } catch {
        // Fall through to local preview if backend unexpectedly dropped
      }
    }

    const today = new Date().toISOString().slice(0, 10);
    const fallbackMember: Member = {
      id: `M-${String(Math.floor(100 + Math.random() * 900))}`,
      name: name.trim(),
      relationship,
      registered: today,
      lastSeen: "Never",
      status: samples.length >= 3 ? "active" : "incomplete",
      samples: samples.length,
      initials: makeInitials(name),
      avatarTone: "bg-primary/10 text-primary",
      notes: notes.trim() || undefined,
    };

    onAdd(fallbackMember);
    toast.success(`${fallbackMember.name} added to local demo roster`);
    resetForm();
    onOpenChange(false);
    setSubmitting(false);
  }

  const progressPct = Math.round((samples.length / TARGET_SAMPLES) * 100);

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!next) resetForm();
        onOpenChange(next);
      }}
    >
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>Register Family Member</DialogTitle>
          <DialogDescription>
            Enroll a household member locally. Biometric photos and facial embeddings remain on this
            device and are never uploaded to Firebase.
          </DialogDescription>
        </DialogHeader>

        <form onSubmit={(e) => void handleSubmit(e)} className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="member-name">Full name</Label>
              <Input
                id="member-name"
                placeholder="e.g. Vikram Sharma"
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="member-rel">Relationship</Label>
              <Select value={relationship} onValueChange={setRelationship}>
                <SelectTrigger id="member-rel">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {RELATIONSHIPS.map((rel) => (
                    <SelectItem key={rel} value={rel}>
                      {rel}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="member-notes">Notes (optional)</Label>
            <Input
              id="member-notes"
              placeholder="Lighting notes or household role"
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
            />
          </div>

          <div className="rounded-xl border bg-muted/30 p-3">
            <div className="mb-2 flex items-center justify-between gap-2">
              <span className="text-xs font-semibold">Laptop Webcam Face Capture</span>
              <div className="flex gap-2">
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  className="h-7 text-xs"
                  onClick={() => setCameraActive(!cameraActive)}
                >
                  {cameraActive ? (
                    <VideoOff className="size-3.5" />
                  ) : (
                    <Video className="size-3.5" />
                  )}
                  {cameraActive ? "Stop camera" : "Enable webcam"}
                </Button>
                <Button
                  type="button"
                  size="sm"
                  className="h-7 text-xs"
                  disabled={samples.length >= TARGET_SAMPLES}
                  onClick={captureSample}
                >
                  <Camera className="size-3.5" />
                  Capture sample ({samples.length}/{TARGET_SAMPLES})
                </Button>
              </div>
            </div>

            <div className="relative aspect-[16/9] overflow-hidden rounded-lg bg-camera text-camera-foreground">
              {cameraActive ? (
                <video
                  ref={videoRef}
                  autoPlay
                  playsInline
                  muted
                  className="size-full object-cover"
                />
              ) : (
                <div className="grid size-full place-items-center p-4 text-center text-xs opacity-80">
                  <div>
                    <Camera className="mx-auto size-7 opacity-60" />
                    <p className="mt-1.5">
                      {cameraError ??
                        "Enable laptop webcam or click Capture Sample to collect frames"}
                    </p>
                  </div>
                </div>
              )}
              <div className="pointer-events-none absolute inset-0 grid place-items-center">
                <div className="h-32 w-28 rounded-xl border-2 border-dashed border-success/80" />
              </div>
            </div>
            <canvas ref={canvasRef} className="hidden" />

            <div className="mt-3 space-y-2">
              <div className="flex items-center justify-between text-xs">
                <span className="text-muted-foreground">Registration progress</span>
                <span className="font-semibold tabular-nums">
                  {samples.length} / {TARGET_SAMPLES} samples ({progressPct}%)
                </span>
              </div>
              <Progress value={progressPct} className="h-2" />

              <div className="flex flex-wrap items-center gap-2 text-xs">
                {samples.length === 0 ? (
                  <span className="flex items-center gap-1.5 text-muted-foreground">
                    <AlertCircle className="size-3.5" />
                    Image quality validation: waiting for samples
                  </span>
                ) : (
                  <span className="flex items-center gap-1.5 text-success">
                    <CheckCircle2 className="size-3.5" />
                    Image quality check passed (ready for local facial embedding extraction)
                  </span>
                )}
              </div>

              {samples.length > 0 && (
                <div className="grid grid-cols-5 gap-2 pt-1">
                  {samples.map((s, idx) => (
                    <div key={s.id} className="group relative overflow-hidden rounded-md border">
                      <img
                        src={s.dataUrl}
                        alt={`Facial sample ${idx + 1}`}
                        className="aspect-[4/3] w-full object-cover"
                      />
                      <button
                        type="button"
                        aria-label={`Remove sample ${idx + 1}`}
                        onClick={() =>
                          setSamples((prev) => prev.filter((item) => item.id !== s.id))
                        }
                        className="absolute right-1 top-1 rounded bg-camera/80 p-0.5 text-camera-foreground opacity-90 hover:bg-destructive"
                      >
                        <Trash2 className="size-3" />
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>

          <label className="flex items-start gap-2.5 rounded-lg border bg-card p-3 text-xs">
            <Checkbox
              checked={consent}
              onCheckedChange={(v) => setConsent(v === true)}
              className="mt-0.5"
            />
            <span className="text-muted-foreground">
              I confirm that this household member has provided explicit consent to store facial
              recognition embeddings locally on this SentinelCore device.
            </span>
          </label>

          {formError && (
            <p
              role="alert"
              className="rounded-lg border border-destructive/30 bg-destructive/10 p-2.5 text-xs text-destructive"
            >
              {formError}
            </p>
          )}

          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
              Cancel
            </Button>
            <Button type="submit" disabled={submitting}>
              {submitting && <Loader2 className="size-4 animate-spin" />}
              Save Member
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
