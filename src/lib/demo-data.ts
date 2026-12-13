// Demonstration data only. Clearly labelled in the UI and replaced by the local Flask/SQLite API once connected.
export type Detection = "known" | "unknown" | "uncertain" | "none";
export type SyncState = "synced" | "pending" | "failed";

export interface Member {
  id: string;
  name: string;
  relationship: string;
  registered: string;
  lastSeen: string;
  status: "active" | "incomplete";
  samples: number;
  initials: string;
  avatarTone: string;
  notes?: string | undefined;
}

export interface EventLog {
  id: string;
  time: string;
  date: string;
  type: Detection;
  member: string | null;
  confidence: number | null;
  camera: string;
  alarm: boolean;
  evidence: boolean;
  evidenceId: string | null;
  firebase: SyncState;
  telegram: SyncState;
  summary: string;
}

export interface Evidence {
  id: string;
  eventId: string;
  time: string;
  date: string;
  type: Detection;
  camera: string;
  confidence: number;
  fileSizeKb: number;
  resolution: string;
  retentionDaysLeft: number;
}

export interface NotificationItem {
  id: string;
  eventId: string;
  message: string;
  time: string;
  firebase: SyncState;
  telegram: SyncState;
  level: "alert" | "info";
  retryCount: number;
  errorReason?: string | undefined;
}

export interface LiveDetectionEntry {
  id: string;
  time: string;
  type: Detection;
  label: string;
  confidence: number | null;
  camera: string;
}

export interface SystemSettings {
  general: {
    systemName: string;
    cameraName: string;
    timezone: string;
    dateTimeFormat: "24h" | "12h";
  };
  ai: {
    model: "Facenet512" | "ArcFace" | "VGG-Face" | "SFace";
    threshold: number;
    confirmationSeconds: number;
    cooldownSeconds: number;
  };
  security: {
    armedByDefault: boolean;
    alarmSound: "siren-high" | "pulse-alert" | "chime-warning";
    alarmVolume: number;
    autoEvidenceCapture: boolean;
  };
  storage: {
    usedGb: number;
    totalGb: number;
    evidenceGb: number;
    databaseGb: number;
    retentionDays: number;
  };
  integrations: {
    firebaseStatus: "not_configured" | "connected" | "offline";
    n8nWebhookUrl: string;
    hasN8nApiKey?: boolean;
    n8nApiKey?: string;
    telegramStatus: "not_configured" | "connected" | "offline";
    autoSyncOnReconnect: boolean;
    retryIntervalSeconds: number;
    syncBatchSize: number;
  };
}

export const initialMembers: Member[] = [
  {
    id: "M-001",
    name: "Rahul Sharma",
    relationship: "Father",
    registered: "2026-10-02",
    lastSeen: "2026-12-13 08:42",
    status: "active",
    samples: 12,
    initials: "RS",
    avatarTone: "bg-primary/10 text-primary",
    notes: "Primary household administrator",
  },
  {
    id: "M-002",
    name: "Priya Sharma",
    relationship: "Mother",
    registered: "2026-10-02",
    lastSeen: "2026-12-13 09:05",
    status: "active",
    samples: 10,
    initials: "PS",
    avatarTone: "bg-success/10 text-success",
    notes: "Household administrator",
  },
  {
    id: "M-003",
    name: "Aarav Sharma",
    relationship: "Son",
    registered: "2026-10-05",
    lastSeen: "2026-12-12 21:17",
    status: "active",
    samples: 11,
    initials: "AS",
    avatarTone: "bg-accent text-primary",
  },
  {
    id: "M-004",
    name: "Ananya Sharma",
    relationship: "Daughter",
    registered: "2026-10-05",
    lastSeen: "2026-12-13 07:58",
    status: "active",
    samples: 9,
    initials: "AN",
    avatarTone: "bg-success/10 text-success",
  },
  {
    id: "M-005",
    name: "Kamla Devi",
    relationship: "Grandmother",
    registered: "2026-11-20",
    lastSeen: "2026-12-11 18:30",
    status: "incomplete",
    samples: 3,
    initials: "KD",
    avatarTone: "bg-warning/15 text-warning-foreground",
    notes: "Needs 2 more frontal lighting samples",
  },
];

export const members = initialMembers;

const types: Detection[] = [
  "known",
  "unknown",
  "known",
  "uncertain",
  "known",
  "unknown",
  "known",
  "none",
];
const syncs: SyncState[] = ["synced", "synced", "pending", "synced", "failed", "synced"];

let evidenceCounter = 0;

export const events: EventLog[] = Array.from({ length: 36 }, (_, i) => {
  const type = types[i % types.length] ?? "known";
  const h = String(23 - (i % 24)).padStart(2, "0");
  const m = String((i * 17) % 60).padStart(2, "0");
  const day = 13 - Math.floor(i / 8);
  const date = `2026-12-${String(day).padStart(2, "0")}`;
  const hasEvidence = type === "unknown" || type === "uncertain";
  if (hasEvidence) {
    evidenceCounter += 1;
  }
  const evidenceId = hasEvidence ? `IMG-${String(evidenceCounter).padStart(4, "0")}` : null;
  const memberName = type === "known" ? (initialMembers[i % 4]?.name ?? null) : null;
  const confidence =
    type === "known"
      ? 92 + (i % 7)
      : type === "unknown"
        ? 31 + (i % 15)
        : type === "uncertain"
          ? 58 + (i % 12)
          : null;

  const summary =
    type === "unknown"
      ? "Confirmed unfamiliar individual detected at Front Door. Local siren armed and snapshot archived."
      : type === "uncertain"
        ? "Low-confidence facial match below threshold. Queued for manual household review."
        : type === "known"
          ? `${memberName ?? "Registered member"} verified by local DeepFace engine.`
          : "Motion trigger logged with no detectable face in frame.";

  return {
    id: `EV-${String(1240 - i).padStart(5, "0")}`,
    date,
    time: `${date} ${h}:${m}`,
    type,
    member: memberName,
    confidence,
    camera: "CAM-01 · Front Door",
    alarm: type === "unknown",
    evidence: hasEvidence,
    evidenceId,
    firebase: syncs[i % syncs.length] ?? "synced",
    telegram: type === "unknown" ? (syncs[(i + 2) % syncs.length] ?? "synced") : "synced",
    summary,
  };
});

export const initialEvidence: Evidence[] = events
  .filter((e) => e.evidence && e.evidenceId !== null)
  .map((e, i) => ({
    id: e.evidenceId ?? `IMG-${String(i + 1).padStart(4, "0")}`,
    eventId: e.id,
    date: e.date,
    time: e.time,
    type: e.type,
    camera: e.camera,
    confidence: e.confidence ?? 42,
    fileSizeKb: 184 + ((i * 37) % 140),
    resolution: "1280×720",
    retentionDaysLeft: Math.max(7, 30 - i),
  }));

export const evidence = initialEvidence;

export const initialNotifications: NotificationItem[] = events.slice(0, 14).map((e, i) => {
  const telegram = e.type === "known" ? "synced" : e.telegram;
  const failed = e.firebase === "failed" || telegram === "failed";
  const pending = e.firebase === "pending" || telegram === "pending";
  return {
    id: `N-${300 - i}`,
    eventId: e.id,
    message:
      e.type === "unknown"
        ? "Unknown face detected at Front Door — local alarm triggered"
        : e.type === "uncertain"
          ? "Uncertain recognition at Front Door — review recommended"
          : e.type === "known"
            ? `${e.member ?? "Member"} recognised at Front Door`
            : "Monitoring heartbeat recorded",
    time: e.time,
    firebase: e.firebase,
    telegram,
    level: e.type === "unknown" || e.type === "uncertain" ? "alert" : "info",
    retryCount: failed ? 2 : pending ? 1 : 0,
    errorReason: failed
      ? "Local queue could not reach remote endpoint (device offline or webhook unconfigured)"
      : pending
        ? "Waiting for internet connectivity to flush offline SQLite queue"
        : undefined,
  };
});

export const notifications = initialNotifications;

export const recentMonitorDetections: LiveDetectionEntry[] = [
  {
    id: "DET-108",
    time: "09:12:44",
    type: "unknown",
    label: "Unfamiliar individual",
    confidence: 41,
    camera: "CAM-01",
  },
  {
    id: "DET-107",
    time: "09:05:10",
    type: "known",
    label: "Priya Sharma",
    confidence: 97,
    camera: "CAM-01",
  },
  {
    id: "DET-106",
    time: "08:51:33",
    type: "uncertain",
    label: "Uncertain match",
    confidence: 63,
    camera: "CAM-01",
  },
  {
    id: "DET-105",
    time: "08:42:18",
    type: "known",
    label: "Rahul Sharma",
    confidence: 96,
    camera: "CAM-01",
  },
  {
    id: "DET-104",
    time: "08:19:02",
    type: "none",
    label: "Motion only · No face",
    confidence: null,
    camera: "CAM-01",
  },
  {
    id: "DET-103",
    time: "07:58:40",
    type: "known",
    label: "Ananya Sharma",
    confidence: 94,
    camera: "CAM-01",
  },
];

export const dailyTrend = [
  { day: "Mon", known: 42, unknown: 3 },
  { day: "Tue", known: 38, unknown: 1 },
  { day: "Wed", known: 45, unknown: 4 },
  { day: "Thu", known: 40, unknown: 2 },
  { day: "Fri", known: 51, unknown: 5 },
  { day: "Sat", known: 57, unknown: 2 },
  { day: "Sun", known: 33, unknown: 1 },
];

export const weeklyTrend = [
  { week: "W45", detections: 248 },
  { week: "W46", detections: 271 },
  { week: "W47", detections: 259 },
  { week: "W48", detections: 302 },
  { week: "W49", detections: 288 },
  { week: "W50", detections: 324 },
];

export const hourlyAlerts = Array.from({ length: 12 }, (_, i) => ({
  hour: `${String(i * 2).padStart(2, "0")}:00`,
  alerts: [3, 2, 1, 0, 0, 1, 2, 1, 1, 2, 4, 5][i] ?? 0,
}));

export const experimentalEvaluation = {
  datasetLabel: "Labelled Household & LFW Validation Benchmark (n = 420 frames)",
  model: "Facenet512 (DeepFace + OpenCV YuNet)",
  recognitionAccuracyPct: 96.4,
  falseAlarmRatePct: 1.8,
  avgResponseTimeMs: 214,
  truePositiveRatePct: 97.1,
  falseRejectRatePct: 2.9,
  evaluatedAt: "2026-12-08",
};

export const notificationDeliveryStats = {
  firebase: { delivered: 118, queued: 6, failed: 2 },
  telegram: { delivered: 24, queued: 3, failed: 2 },
};

export const defaultSettings: SystemSettings = {
  general: {
    systemName: "SentinelCore Home Node",
    cameraName: "CAM-01 · Front Door",
    timezone: "Asia/Kolkata",
    dateTimeFormat: "24h",
  },
  ai: {
    model: "Facenet512",
    threshold: 0.72,
    confirmationSeconds: 3,
    cooldownSeconds: 30,
  },
  security: {
    armedByDefault: true,
    alarmSound: "siren-high",
    alarmVolume: 80,
    autoEvidenceCapture: true,
  },
  storage: {
    usedGb: 72,
    totalGb: 100,
    evidenceGb: 14.2,
    databaseGb: 0.8,
    retentionDays: 30,
  },
  integrations: {
    firebaseStatus: "not_configured",
    n8nWebhookUrl: "http://localhost:5678/webhook/smarthomeguardian-alert",
    hasN8nApiKey: false,
    telegramStatus: "not_configured",
    autoSyncOnReconnect: true,
    retryIntervalSeconds: 15,
    syncBatchSize: 25,
  },
};
