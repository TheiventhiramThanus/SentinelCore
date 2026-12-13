import { createFileRoute, Link } from "@tanstack/react-router";
import { useEffect, useMemo, useState } from "react";
import {
  Search,
  Download,
  Eye,
  ChevronLeft,
  ChevronRight,
  Siren,
  Image as ImageIcon,
  WifiOff,
} from "lucide-react";
import { toast } from "sonner";
import { AppShell } from "@/components/sc/app-shell";
import { useSystem } from "@/components/sc/system-context";
import { PageHeader, DetectionPill, SyncPill, Pill, EmptyState } from "@/components/sc/ui-bits";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { eventsService } from "@/lib/api/services";
import { events as demoEvents, type Detection, type EventLog } from "@/lib/demo-data";
import { pageHead } from "@/lib/seo";

export const Route = createFileRoute("/events")({
  head: () =>
    pageHead("Event Logs", "Searchable local history of every detection and security alarm."),
  component: EventLogsPage,
});

const PAGE_SIZE = 10;

interface ExtendedEventLog extends EventLog {
  wasOfflineAtDetection?: boolean;
}

function escapeCsvCell(value: string): string {
  if (/[",\n]/.test(value)) {
    return `"${value.replaceAll('"', '""')}"`;
  }
  return value;
}

function downloadEventsCsv(rows: ExtendedEventLog[]) {
  const headers = [
    "Event ID",
    "Original Detection Time",
    "Camera",
    "Detection Type",
    "Recognised Member",
    "Confidence (%)",
    "Alarm Triggered",
    "Captured Offline",
    "Evidence ID",
    "Firebase Sync",
    "Telegram Delivery",
  ];
  const lines = [
    headers.join(","),
    ...rows.map((r) =>
      [
        r.id,
        r.time,
        r.camera,
        r.type,
        r.member ?? "",
        r.confidence !== null ? String(r.confidence) : "",
        r.alarm ? "Yes" : "No",
        r.wasOfflineAtDetection ? "Yes" : "No",
        r.evidenceId ?? "",
        r.firebase,
        r.telegram,
      ]
        .map(escapeCsvCell)
        .join(","),
    ),
  ];
  const blob = new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = "sentinelcore-event-logs.csv";
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
  toast.success(`Exported ${rows.length} events to CSV`);
}

function EventLogsPage() {
  const { backendOnline, overview } = useSystem();
  const [liveRows, setLiveRows] = useState<ExtendedEventLog[]>(demoEvents);
  const [search, setSearch] = useState("");
  const [typeFilter, setTypeFilter] = useState<"all" | Detection>("all");
  const [dateFilter, setDateFilter] = useState("all");
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<ExtendedEventLog | null>(null);

  useEffect(() => {
    if (!backendOnline) {
      setLiveRows(demoEvents);
      return;
    }
    void eventsService
      .list({ pageSize: 200 })
      .then((res) => setLiveRows(res.items))
      .catch(() => undefined);
  }, [backendOnline, overview?.stats.alertsToday, overview?.stats.knownToday]);

  const uniqueDates = useMemo(() => {
    const set = new Set(liveRows.map((e) => e.date));
    return Array.from(set).toSorted().toReversed();
  }, [liveRows]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return liveRows.filter((e) => {
      if (typeFilter !== "all" && e.type !== typeFilter) return false;
      if (dateFilter !== "all" && e.date !== dateFilter) return false;
      if (!q) return true;
      return (
        e.id.toLowerCase().includes(q) ||
        (e.member ?? "").toLowerCase().includes(q) ||
        e.summary.toLowerCase().includes(q) ||
        e.time.toLowerCase().includes(q)
      );
    });
  }, [liveRows, search, typeFilter, dateFilter]);

  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const safePage = Math.min(page, totalPages);
  const pageRows = filtered.slice((safePage - 1) * PAGE_SIZE, safePage * PAGE_SIZE);

  return (
    <AppShell title="Event Logs">
      <PageHeader
        title="Event Logs"
        description="Searchable SQLite history of facial detections, alarm activations, local evidence and independent Firebase / Telegram statuses."
        actions={
          <>
            <Pill t={backendOnline ? "success" : "neutral"}>
              {backendOnline ? "Live SQLite Logs" : "Backend Offline"}
            </Pill>
            <Button
              variant="outline"
              onClick={() => downloadEventsCsv(filtered)}
              disabled={filtered.length === 0}
            >
              <Download className="size-4" />
              Export CSV
            </Button>
          </>
        }
      />

      <div className="mb-4 flex flex-wrap items-center gap-3 rounded-xl border bg-card p-3.5 shadow-xs">
        <div className="relative min-w-[220px] flex-1">
          <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            placeholder="Search event ID, member name or summary..."
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
            className="pl-9"
          />
        </div>

        <Select
          value={typeFilter}
          onValueChange={(v) => {
            if (
              v === "all" ||
              v === "known" ||
              v === "unknown" ||
              v === "uncertain" ||
              v === "none"
            ) {
              setTypeFilter(v);
              setPage(1);
            }
          }}
        >
          <SelectTrigger className="w-[175px]">
            <SelectValue placeholder="Event type" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All event types</SelectItem>
            <SelectItem value="known">Registered member</SelectItem>
            <SelectItem value="unknown">Unknown person</SelectItem>
            <SelectItem value="uncertain">Uncertain</SelectItem>
            <SelectItem value="none">No face</SelectItem>
          </SelectContent>
        </Select>

        <Select
          value={dateFilter}
          onValueChange={(v) => {
            setDateFilter(v);
            setPage(1);
          }}
        >
          <SelectTrigger className="w-[165px]">
            <SelectValue placeholder="Date filter" />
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
      </div>

      {pageRows.length === 0 ? (
        <EmptyState
          title="No events match your filters"
          text="Start webcam monitoring or adjust your search and date filters."
        />
      ) : (
        <div className="overflow-hidden rounded-xl border bg-card shadow-xs">
          <div className="overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Event ID</TableHead>
                  <TableHead>Original Detection Time</TableHead>
                  <TableHead>Detection Type</TableHead>
                  <TableHead>Recognised Member</TableHead>
                  <TableHead>Alarm</TableHead>
                  <TableHead>Evidence</TableHead>
                  <TableHead>Firebase Sync</TableHead>
                  <TableHead>Telegram</TableHead>
                  <TableHead className="text-right">Action</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {pageRows.map((row) => (
                  <TableRow key={row.id}>
                    <TableCell className="font-mono text-xs font-semibold">{row.id}</TableCell>
                    <TableCell className="whitespace-nowrap font-mono text-xs text-muted-foreground tabular-nums">
                      <span className="inline-flex items-center gap-1.5">
                        {row.time}
                        {row.wasOfflineAtDetection && (
                          <span
                            title="Captured while internet was offline"
                            className="inline-flex items-center gap-0.5 rounded bg-warning/15 px-1.5 py-0.5 font-sans text-[10px] font-medium text-warning-foreground"
                          >
                            <WifiOff className="size-2.5" />
                            Offline
                          </span>
                        )}
                      </span>
                    </TableCell>
                    <TableCell>
                      <DetectionPill type={row.type} />
                    </TableCell>
                    <TableCell className="text-sm font-medium">
                      {row.member ?? <span className="text-muted-foreground">—</span>}
                    </TableCell>
                    <TableCell>
                      {row.alarm ? (
                        <Pill t="danger">
                          <Siren className="size-3" />
                          Triggered
                        </Pill>
                      ) : (
                        <Pill t="neutral">Idle</Pill>
                      )}
                    </TableCell>
                    <TableCell>
                      {row.evidence ? (
                        <Pill t="info">
                          <ImageIcon className="size-3" />
                          {row.evidenceId}
                        </Pill>
                      ) : (
                        <span className="text-xs text-muted-foreground">None</span>
                      )}
                    </TableCell>
                    <TableCell>
                      <SyncPill s={row.firebase} />
                    </TableCell>
                    <TableCell>
                      <SyncPill s={row.telegram} />
                    </TableCell>
                    <TableCell className="text-right">
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => setSelected(row)}
                        aria-label={`View details for ${row.id}`}
                      >
                        <Eye className="size-4" />
                        Details
                      </Button>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 border-t px-4 py-3 text-xs text-muted-foreground">
            <span className="tabular-nums">
              Showing {(safePage - 1) * PAGE_SIZE + 1}–
              {Math.min(safePage * PAGE_SIZE, filtered.length)} of {filtered.length} events
            </span>
            <div className="flex items-center gap-2">
              <Button
                size="sm"
                variant="outline"
                disabled={safePage <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
              >
                <ChevronLeft className="size-4" />
                Previous
              </Button>
              <span className="px-1 font-medium text-foreground tabular-nums">
                Page {safePage} of {totalPages}
              </span>
              <Button
                size="sm"
                variant="outline"
                disabled={safePage >= totalPages}
                onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
              >
                Next
                <ChevronRight className="size-4" />
              </Button>
            </div>
          </div>
        </div>
      )}

      <Dialog
        open={selected !== null}
        onOpenChange={(o) => {
          if (!o) setSelected(null);
        }}
      >
        <DialogContent className="sm:max-w-lg">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <span className="font-mono">{selected?.id}</span>
              {selected && <DetectionPill type={selected.type} />}
            </DialogTitle>
            <DialogDescription>
              {selected?.camera} · Original Timestamp: {selected?.time}
            </DialogDescription>
          </DialogHeader>
          {selected && (
            <div className="space-y-4 text-sm">
              <p className="rounded-lg bg-muted/60 p-3 text-xs leading-relaxed text-foreground">
                {selected.summary}
              </p>
              <dl className="grid grid-cols-2 gap-3 text-xs">
                <div className="rounded-lg border p-2.5">
                  <dt className="text-muted-foreground">Recognised Member</dt>
                  <dd className="mt-1 font-semibold">{selected.member ?? "Unidentified"}</dd>
                </div>
                <div className="rounded-lg border p-2.5">
                  <dt className="text-muted-foreground">Confidence Score</dt>
                  <dd className="mt-1 font-semibold">
                    {selected.confidence !== null ? `${selected.confidence}%` : "N/A"}
                  </dd>
                </div>
                <div className="rounded-lg border p-2.5">
                  <dt className="text-muted-foreground">Firebase Metadata Sync</dt>
                  <dd className="mt-1">
                    <SyncPill s={selected.firebase} />
                  </dd>
                </div>
                <div className="rounded-lg border p-2.5">
                  <dt className="text-muted-foreground">Telegram Alert Status</dt>
                  <dd className="mt-1">
                    <SyncPill s={selected.telegram} />
                  </dd>
                </div>
              </dl>
            </div>
          )}
          <DialogFooter>
            {selected?.evidence && (
              <Button asChild variant="outline">
                <Link to="/evidence">Open Evidence Gallery</Link>
              </Button>
            )}
            <Button onClick={() => setSelected(null)}>Close</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </AppShell>
  );
}
