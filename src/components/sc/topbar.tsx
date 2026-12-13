import { useEffect, useState } from "react";
import { Link, useRouter } from "@tanstack/react-router";
import {
  Bell,
  RefreshCw,
  Wifi,
  WifiOff,
  ShieldCheck,
  ShieldOff,
  HardDrive,
  ChevronDown,
  BellOff,
} from "lucide-react";
import { toast } from "sonner";
import { SidebarTrigger } from "@/components/ui/sidebar";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Pill } from "./ui-bits";
import { useSystem } from "./system-context";
import { authService } from "@/lib/api/services";
import { notifications } from "@/lib/demo-data";

export function Topbar({ title }: { title: string }) {
  const {
    armed,
    backendOnline,
    internetOnline,
    overview,
    alarmActive,
    silenceAlarm,
    refreshSystem,
  } = useSystem();
  const router = useRouter();
  const [now, setNow] = useState<Date | null>(null);

  useEffect(() => {
    setNow(new Date());
    const t = setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(t);
  }, []);

  const unread = backendOnline
    ? (overview?.stats.alertsToday ?? 0)
    : notifications.filter((n) => n.level === "alert").length;
  const pendingQueue = overview?.stats.pendingQueueCount ?? 0;

  return (
    <header className="sticky top-0 z-20 flex h-16 items-center gap-3 border-b bg-card px-4">
      <SidebarTrigger />
      <h1 className="min-w-0 flex-1 truncate text-lg font-semibold">{title}</h1>

      {alarmActive && (
        <button
          type="button"
          onClick={() => {
            void silenceAlarm();
            toast.success("Local intrusion alarm silenced");
          }}
          className="inline-flex items-center gap-1.5 rounded-full bg-destructive px-3 py-1 text-xs font-semibold text-destructive-foreground animate-live"
        >
          <BellOff className="size-3.5" />
          Silence Alarm
        </button>
      )}

      <div className="hidden items-center gap-2 lg:flex">
        {armed ? (
          <Pill t="success">
            <ShieldCheck className="size-3.5" />
            Armed
          </Pill>
        ) : (
          <Pill t="neutral">
            <ShieldOff className="size-3.5" />
            Disarmed
          </Pill>
        )}

        <Pill t={backendOnline ? "success" : "warning"}>
          <HardDrive className="size-3.5" />
          {backendOnline ? "Local Engine: Online" : "Local Engine: Demo"}
        </Pill>

        {internetOnline ? (
          <Pill t="info">
            <Wifi className="size-3.5" />
            Internet{pendingQueue > 0 ? ` (${pendingQueue} syncing)` : ""}
          </Pill>
        ) : (
          <Pill t="warning">
            <WifiOff className="size-3.5" />
            Offline{pendingQueue > 0 ? ` (${pendingQueue} queued)` : ""}
          </Pill>
        )}
      </div>

      <div className="hidden text-right text-xs leading-tight md:block">
        <p className="font-semibold tabular-nums">{now ? now.toLocaleTimeString() : "--:--:--"}</p>
        <p className="text-muted-foreground">
          {now
            ? now.toLocaleDateString(undefined, {
                weekday: "short",
                day: "numeric",
                month: "short",
                year: "numeric",
              })
            : ""}
        </p>
      </div>

      <button
        aria-label="Refresh"
        onClick={() => {
          void refreshSystem();
          void router.invalidate();
          toast.success("Data refreshed");
        }}
        className="grid size-9 place-items-center rounded-lg border hover:bg-muted"
      >
        <RefreshCw className="size-4" />
      </button>

      <Link
        to="/notifications"
        aria-label={`Notifications, ${unread} unread`}
        className="relative grid size-9 place-items-center rounded-lg border hover:bg-muted"
      >
        <Bell className="size-4" />
        {unread > 0 && (
          <span className="absolute -right-1 -top-1 grid min-w-5 place-items-center rounded-full bg-destructive px-1 text-[10px] font-bold text-destructive-foreground">
            {unread}
          </span>
        )}
      </Link>

      <DropdownMenu>
        <DropdownMenuTrigger className="flex items-center gap-2 rounded-lg border px-2 py-1.5 hover:bg-muted">
          <span className="grid size-7 place-items-center rounded-full bg-accent text-xs font-bold text-primary">
            AD
          </span>
          <span className="hidden text-sm font-medium sm:inline">Admin</span>
          <ChevronDown className="size-4 text-muted-foreground" />
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end">
          <DropdownMenuLabel>Administrator</DropdownMenuLabel>
          <DropdownMenuSeparator />
          <DropdownMenuItem asChild>
            <Link to="/settings">Settings</Link>
          </DropdownMenuItem>
          <DropdownMenuItem
            onClick={() => {
              void authService.logout().catch(() => undefined);
            }}
            asChild
          >
            <Link to="/login">Logout</Link>
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
    </header>
  );
}
