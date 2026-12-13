import type { ReactNode } from "react";
import type { Detection, SyncState } from "@/lib/demo-data";
import { cn } from "@/lib/utils";

export function Panel({
  title,
  action,
  children,
  className,
}: {
  title?: string;
  action?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={cn("rounded-xl border bg-card p-5 shadow-xs", className)}>
      {title && (
        <div className="mb-4 flex items-center justify-between gap-3">
          <h2 className="text-sm font-semibold text-foreground">{title}</h2>
          {action}
        </div>
      )}
      {children}
    </section>
  );
}

export function PageHeader({
  title,
  description,
  actions,
}: {
  title: string;
  description: string;
  actions?: ReactNode;
}) {
  return (
    <div className="mb-6 grid grid-cols-[minmax(0,1fr)_auto] items-end gap-4">
      <div className="min-w-0">
        <h1 className="truncate text-2xl font-bold tracking-tight">{title}</h1>
        <p className="mt-1 text-sm text-muted-foreground">{description}</p>
      </div>
      <div className="flex shrink-0 gap-2">{actions}</div>
    </div>
  );
}

export function DemoBadge() {
  return (
    <span className="rounded-md border border-warning/40 bg-warning/10 px-2 py-0.5 text-[11px] font-medium text-warning-foreground">
      Demo data
    </span>
  );
}

const tone = {
  success: "bg-success/10 text-success border-success/30",
  danger: "bg-destructive/10 text-destructive border-destructive/30",
  warning: "bg-warning/15 text-warning-foreground border-warning/40",
  neutral: "bg-muted text-muted-foreground border-border",
  info: "bg-accent text-primary border-primary/20",
} as const;
export type Tone = keyof typeof tone;

export function Pill({ t, children }: { t: Tone; children: ReactNode }) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs font-medium",
        tone[t],
      )}
    >
      {children}
    </span>
  );
}

export function Dot({ t, live }: { t: Tone; live?: boolean }) {
  const c = {
    success: "bg-success",
    danger: "bg-destructive",
    warning: "bg-warning",
    neutral: "bg-muted-foreground",
    info: "bg-primary",
  }[t];
  return <span className={cn("inline-block size-2 rounded-full", c, live && "animate-live")} />;
}

export const detectionMeta: Record<Detection, { label: string; t: Tone }> = {
  known: { label: "Registered member", t: "success" },
  unknown: { label: "Unknown person", t: "danger" },
  uncertain: { label: "Uncertain", t: "warning" },
  none: { label: "No face", t: "neutral" },
};
export function DetectionPill({ type }: { type: Detection }) {
  const m = detectionMeta[type];
  return <Pill t={m.t}>{m.label}</Pill>;
}
export function SyncPill({ s }: { s: SyncState }) {
  const map = {
    synced: ["success", "Delivered"],
    pending: ["warning", "Queued"],
    failed: ["danger", "Failed"],
  } as const;
  const [t, l] = map[s];
  return <Pill t={t}>{l}</Pill>;
}

export function Ring({
  value,
  label,
  sub,
  t = "info",
}: {
  value: number;
  label: string;
  sub: string;
  t?: Tone;
}) {
  const r = 34,
    c = 2 * Math.PI * r;
  const stroke = {
    success: "stroke-success",
    danger: "stroke-destructive",
    warning: "stroke-warning",
    neutral: "stroke-muted-foreground",
    info: "stroke-primary",
  }[t];
  return (
    <div className="flex flex-col items-center gap-2">
      <div className="relative size-24">
        <svg viewBox="0 0 80 80" className="size-24 -rotate-90">
          <circle cx="40" cy="40" r={r} className="fill-none stroke-muted" strokeWidth="7" />
          <circle
            cx="40"
            cy="40"
            r={r}
            className={cn("fill-none transition-all duration-700", stroke)}
            strokeWidth="7"
            strokeLinecap="round"
            strokeDasharray={c}
            strokeDashoffset={c - (c * value) / 100}
          />
        </svg>
        <span className="absolute inset-0 grid place-items-center text-lg font-bold">{value}%</span>
      </div>
      <div className="text-center">
        <p className="text-sm font-medium">{label}</p>
        <p className="text-xs text-muted-foreground">{sub}</p>
      </div>
    </div>
  );
}

export function EmptyState({ title, text }: { title: string; text: string }) {
  return (
    <div className="rounded-xl border border-dashed bg-card p-10 text-center">
      <p className="font-semibold">{title}</p>
      <p className="mt-1 text-sm text-muted-foreground">{text}</p>
    </div>
  );
}
