import { ShieldCheck } from "lucide-react";
export function Logo({ compact }: { compact?: boolean }) {
  return (
    <div className="flex items-center gap-2.5">
      <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-primary text-primary-foreground">
        <ShieldCheck className="size-5" />
      </span>
      {!compact && (
        <div className="min-w-0 leading-tight">
          <p className="truncate font-bold">SentinelCore</p>
          <p className="text-[11px] text-muted-foreground">v1.0.0 · Offline-first</p>
        </div>
      )}
    </div>
  );
}
