import { createFileRoute } from "@tanstack/react-router";
import { useEffect, useMemo, useState } from "react";
import { Maximize2, Download, Trash2, HardDrive, Calendar, Camera } from "lucide-react";
import { toast } from "sonner";
import { AppShell } from "@/components/sc/app-shell";
import { useSystem } from "@/components/sc/system-context";
import { PageHeader, DetectionPill, Pill, EmptyState } from "@/components/sc/ui-bits";
import { Button } from "@/components/ui/button";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { evidenceService } from "@/lib/api/services";
import { initialEvidence, type Detection, type Evidence } from "@/lib/demo-data";
import { pageHead } from "@/lib/seo";

export const Route = createFileRoute("/evidence")({
  head: () => pageHead("Evidence Gallery", "Locally captured intrusion evidence snapshots."),
  component: EvidenceGalleryPage,
});

function buildEvidenceSvg(item: Evidence): string {
  const stroke = item.type === "unknown" ? "#EF4444" : "#F59E0B";
  const badgeText =
    item.type === "unknown" ? `UNKNOWN · ${item.confidence}%` : `UNCERTAIN · ${item.confidence}%`;
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="640" height="360" viewBox="0 0 640 360">
  <rect width="640" height="360" fill="#101827"/>
  <rect x="20" y="20" width="600" height="320" rx="8" fill="#172033" stroke="#334155" stroke-width="1"/>
  <circle cx="320" cy="148" r="38" fill="#334155"/>
  <path d="M250 265c12-46 128-46 140 0" fill="#334155"/>
  <rect x="242" y="92" width="156" height="176" rx="4" fill="none" stroke="${stroke}" stroke-width="3"/>
  <rect x="242" y="66" width="142" height="24" rx="4" fill="${stroke}"/>
  <text x="250" y="82" fill="#FFFFFF" font-family="sans-serif" font-size="12" font-weight="700">${badgeText}</text>
  <text x="32" y="44" fill="#CBD5E1" font-family="monospace" font-size="12">${item.camera}</text>
  <text x="608" y="44" fill="#94A3B8" font-family="monospace" font-size="12" text-anchor="end">${item.id}</text>
  <text x="32" y="328" fill="#CBD5E1" font-family="monospace" font-size="12">${item.time}</text>
  <text x="608" y="328" fill="#94A3B8" font-family="sans-serif" font-size="11" text-anchor="end">DEMO LOCAL SNAPSHOT</text>
</svg>`;
  return `data:image/svg+xml;utf8,${encodeURIComponent(svg)}`;
}

function EvidenceGalleryPage() {
  const { backendOnline, overview } = useSystem();
  const [items, setItems] = useState<Evidence[]>(initialEvidence);
  const [dateFilter, setDateFilter] = useState("all");
  const [typeFilter, setTypeFilter] = useState<"all" | Detection>("all");
  const [preview, setPreview] = useState<Evidence | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<Evidence | null>(null);

  useEffect(() => {
    if (!backendOnline) {
      setItems(initialEvidence);
      return;
    }
    void evidenceService
      .list()
      .then(setItems)
      .catch(() => undefined);
  }, [backendOnline, overview?.stats.alertsToday]);

  const uniqueDates = useMemo(() => {
    const set = new Set(items.map((i) => i.date));
    return Array.from(set).toSorted().toReversed();
  }, [items]);

  const filtered = useMemo(() => {
    return items.filter((item) => {
      if (dateFilter !== "all" && item.date !== dateFilter) return false;
      if (typeFilter !== "all" && item.type !== typeFilter) return false;
      return true;
    });
  }, [items, dateFilter, typeFilter]);

  function getImageSrc(item: Evidence): string {
    return backendOnline ? evidenceService.imageUrl(item.id) : buildEvidenceSvg(item);
  }

  function downloadEvidence(item: Evidence) {
    const link = document.createElement("a");
    if (backendOnline) {
      link.href = evidenceService.downloadUrl(item.id);
      link.download = `${item.id}_${item.eventId}.jpg`;
    } else {
      link.href = buildEvidenceSvg(item);
      link.download = `${item.id}_${item.eventId}.svg`;
    }
    document.body.appendChild(link);
    link.click();
    link.remove();
    toast.success(`Downloaded ${item.id}`);
  }

  async function confirmDelete() {
    if (!deleteTarget) return;
    if (backendOnline) {
      await evidenceService.remove(deleteTarget.id).catch(() => undefined);
    }
    setItems((prev) => prev.filter((i) => i.id !== deleteTarget.id));
    if (preview?.id === deleteTarget.id) setPreview(null);
    toast.success(`Deleted local evidence ${deleteTarget.id}`);
    setDeleteTarget(null);
  }

  return (
    <AppShell title="Evidence Gallery">
      <PageHeader
        title="Evidence Gallery"
        description="Locally archived intrusion photographs (stored strictly on local disk for privacy — never uploaded to Firebase)."
        actions={
          <Pill t={backendOnline ? "success" : "neutral"}>
            {backendOnline ? "Local Disk Storage" : "Backend Offline"}
          </Pill>
        }
      />

      <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border bg-card px-4 py-3 text-xs shadow-xs">
        <div className="flex items-center gap-2.5">
          <span className="grid size-8 place-items-center rounded-lg bg-accent text-primary">
            <HardDrive className="size-4" />
          </span>
          <div>
            <p className="font-semibold text-foreground">
              Local Privacy Policy: 30-Day Retention ({items.length} snapshots stored)
            </p>
            <p className="text-muted-foreground">
              Photographic evidence stays exclusively on this device; only non-biometric event
              metadata is synchronised to Firebase Firestore.
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Select value={dateFilter} onValueChange={setDateFilter}>
            <SelectTrigger className="h-8 w-[155px] text-xs">
              <SelectValue placeholder="Filter date" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All dates</SelectItem>
              {uniqueDates.map((d) => (
                <SelectItem key={d} value={d}>
                  {d}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>

          <Select
            value={typeFilter}
            onValueChange={(v) => {
              if (v === "all" || v === "unknown" || v === "uncertain") setTypeFilter(v);
            }}
          >
            <SelectTrigger className="h-8 w-[160px] text-xs">
              <SelectValue placeholder="Detection type" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All detections</SelectItem>
              <SelectItem value="unknown">Unknown person</SelectItem>
              <SelectItem value="uncertain">Uncertain</SelectItem>
            </SelectContent>
          </Select>
        </div>
      </div>

      {filtered.length === 0 ? (
        <EmptyState
          title="No local evidence snapshots"
          text={
            backendOnline
              ? "No intrusion photographs have been captured yet, or none match your selected filters."
              : "No snapshots match the selected date or detection filter."
          }
        />
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          {filtered.map((item) => (
            <article
              key={item.id}
              className="flex flex-col overflow-hidden rounded-xl border bg-card shadow-xs transition-colors hover:border-primary/30"
            >
              <button
                type="button"
                onClick={() => setPreview(item)}
                className="group relative aspect-video w-full overflow-hidden bg-camera text-left"
              >
                <img
                  src={getImageSrc(item)}
                  alt={`Evidence snapshot ${item.id} for event ${item.eventId}`}
                  className="size-full object-cover transition-transform duration-300 group-hover:scale-[1.02]"
                />
                <span className="absolute right-2 top-2 grid size-7 place-items-center rounded-md bg-camera/80 text-camera-foreground opacity-0 transition-opacity group-hover:opacity-100">
                  <Maximize2 className="size-3.5" />
                </span>
              </button>

              <div className="flex flex-1 flex-col p-3.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono text-xs font-semibold">{item.eventId}</span>
                  <DetectionPill type={item.type} />
                </div>

                <div className="mt-2 space-y-1 text-xs text-muted-foreground">
                  <p className="flex items-center gap-1.5 font-mono tabular-nums">
                    <Calendar className="size-3.5" />
                    {item.time}
                  </p>
                  <p className="flex items-center gap-1.5">
                    <Camera className="size-3.5" />
                    {item.camera} · {item.fileSizeKb} KB
                  </p>
                  <p className="text-[11px]">Retained for {item.retentionDaysLeft} more days</p>
                </div>

                <div className="mt-3 flex items-center gap-1.5 border-t pt-3">
                  <Button
                    size="sm"
                    variant="outline"
                    className="h-8 flex-1 text-xs"
                    onClick={() => setPreview(item)}
                  >
                    <Maximize2 className="size-3.5" />
                    Preview
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    className="h-8 px-2.5"
                    aria-label={`Download ${item.id}`}
                    onClick={() => downloadEvidence(item)}
                  >
                    <Download className="size-3.5" />
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    className="h-8 px-2.5 text-destructive hover:bg-destructive/10 hover:text-destructive"
                    aria-label={`Delete ${item.id}`}
                    onClick={() => setDeleteTarget(item)}
                  >
                    <Trash2 className="size-3.5" />
                  </Button>
                </div>
              </div>
            </article>
          ))}
        </div>
      )}

      <Dialog
        open={preview !== null}
        onOpenChange={(o) => {
          if (!o) setPreview(null);
        }}
      >
        <DialogContent className="sm:max-w-3xl">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <span className="font-mono">{preview?.id}</span>
              <span className="text-sm font-normal text-muted-foreground">
                ({preview?.eventId})
              </span>
              {preview && <DetectionPill type={preview.type} />}
            </DialogTitle>
            <DialogDescription>
              {preview?.camera} · Captured {preview?.time} · {preview?.resolution} ·{" "}
              {preview?.fileSizeKb} KB
            </DialogDescription>
          </DialogHeader>
          {preview && (
            <div className="overflow-hidden rounded-lg border bg-camera">
              <img
                src={getImageSrc(preview)}
                alt={`Full preview of evidence ${preview.id}`}
                className="aspect-video w-full object-contain"
              />
            </div>
          )}
          <DialogFooter>
            {preview && (
              <>
                <Button variant="outline" onClick={() => downloadEvidence(preview)}>
                  <Download className="size-4" />
                  Download
                </Button>
                <Button variant="destructive" onClick={() => setDeleteTarget(preview)}>
                  <Trash2 className="size-4" />
                  Delete
                </Button>
              </>
            )}
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <AlertDialog
        open={deleteTarget !== null}
        onOpenChange={(o) => {
          if (!o) setDeleteTarget(null);
        }}
      >
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Delete evidence {deleteTarget?.id}?</AlertDialogTitle>
            <AlertDialogDescription>
              This permanently removes the local snapshot associated with event{" "}
              {deleteTarget?.eventId}. This action cannot be undone.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction
              onClick={() => void confirmDelete()}
              className="bg-destructive text-destructive-foreground hover:bg-destructive/90"
            >
              Delete snapshot
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </AppShell>
  );
}
