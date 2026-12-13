// Shared domain types and clean default configuration for SentinelCore.
// All operational records come strictly from the local Flask/SQLite backend.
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

export const initialMembers: Member[] = [];
export const members: Member[] = [];
export const events: EventLog[] = [];
export const initialEvidence: Evidence[] = [];
export const evidence: Evidence[] = [];
export const initialNotifications: NotificationItem[] = [];
export const notifications: NotificationItem[] = [];
export const recentMonitorDetections: LiveDetectionEntry[] = [];

export const dailyTrend = [
  { day: "Mon", known: 0, unknown: 0 },
  { day: "Tue", known: 0, unknown: 0 },
  { day: "Wed", known: 0, unknown: 0 },
  { day: "Thu", known: 0, unknown: 0 },
  { day: "Fri", known: 0, unknown: 0 },
  { day: "Sat", known: 0, unknown: 0 },
  { day: "Sun", known: 0, unknown: 0 },
];

export const weeklyTrend = [
  { week: "W1", detections: 0 },
  { week: "W2", detections: 0 },
  { week: "W3", detections: 0 },
  { week: "W4", detections: 0 },
];

export const hourlyAlerts = Array.from({ length: 12 }, (_, i) => ({
  hour: `${String(i * 2).padStart(2, "0")}:00`,
  alerts: 0,
}));

export const experimentalEvaluation = {
  datasetLabel: "No evaluation dataset loaded",
  model: "Not connected",
  recognitionAccuracyPct: 0,
  falseAlarmRatePct: 0,
  avgResponseTimeMs: 0,
  truePositiveRatePct: 0,
  falseRejectRatePct: 0,
  evaluatedAt: "",
};

export const notificationDeliveryStats = {
  firebase: { delivered: 0, queued: 0, failed: 0 },
  telegram: { delivered: 0, queued: 0, failed: 0 },
};

export const defaultSettings: SystemSettings = {
  general: {
    systemName: "SmartHomeGuardian · SentinelCore",
    cameraName: "CAM 01 · Main Entrance",
    timezone: "Asia/Colombo",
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
    usedGb: 0,
    totalGb: 100,
    evidenceGb: 0,
    databaseGb: 0,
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
