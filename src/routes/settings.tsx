import { createFileRoute } from "@tanstack/react-router";
import { useEffect, useState, type FormEvent } from "react";
import {
  Save,
  Sliders,
  Brain,
  Shield,
  HardDrive,
  Plug,
  Lock,
  Trash2,
  CheckCircle2,
} from "lucide-react";
import { toast } from "sonner";
import { AppShell } from "@/components/sc/app-shell";
import { useSystem } from "@/components/sc/system-context";
import { PageHeader, Panel, Pill } from "@/components/sc/ui-bits";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Slider } from "@/components/ui/slider";
import { Progress } from "@/components/ui/progress";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { ApiRequestError } from "@/lib/api/client";
import { defaultSettings, type SystemSettings } from "@/lib/demo-data";
import { authService, evidenceService, settingsService } from "@/lib/api/services";
import { pageHead } from "@/lib/seo";

export const Route = createFileRoute("/settings")({
  head: () =>
    pageHead("Settings", "System, AI recognition, security, storage and integration settings."),
  component: SettingsPage,
});

function SettingsPage() {
  const { backendOnline, setCameraName, refreshSystem } = useSystem();
  const [cfg, setCfg] = useState<SystemSettings>(defaultSettings);
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState<string | null>(null);

  const [currentPwd, setCurrentPwd] = useState("");
  const [newPwd, setNewPwd] = useState("");
  const [confirmPwd, setConfirmPwd] = useState("");
  const [pwdError, setPwdError] = useState<string | null>(null);
  const [n8nApiKeyInput, setN8nApiKeyInput] = useState("");

  useEffect(() => {
    if (!backendOnline) return;
    void settingsService
      .get()
      .then(setCfg)
      .catch(() => undefined);
  }, [backendOnline]);

  async function handleSaveAll() {
    setSaving(true);
    setCameraName(cfg.general.cameraName);
    const payload: SystemSettings = n8nApiKeyInput.trim()
      ? {
          ...cfg,
          integrations: { ...cfg.integrations, n8nApiKey: n8nApiKeyInput.trim() },
        }
      : cfg;
    try {
      const saved = await settingsService.save(payload);
      setCfg(saved);
      setN8nApiKeyInput("");
      void refreshSystem();
      toast.success("Settings saved to local SentinelCore SQLite database");
    } catch {
      toast.info(
        "Settings applied in local UI preview. Start `python run_backend.py` to persist to SQLite.",
      );
    } finally {
      setSaving(false);
    }
  }

  async function handleTestIntegration(name: "firebase" | "n8n" | "telegram") {
    setTesting(name);
    try {
      const res = await settingsService.testIntegration(name);
      toast.success(`${name.toUpperCase()}: ${res.message} (${res.latencyMs} ms)`);
    } catch (err: unknown) {
      if (err instanceof ApiRequestError) {
        toast.error(`${name.toUpperCase()}: ${err.message}`);
      } else {
        toast.error(
          `Cannot test ${name.toUpperCase()} — local Flask backend is not reachable. Integration secrets stay on the backend.`,
        );
      }
    } finally {
      setTesting(null);
    }
  }

  async function handlePasswordSubmit(e: FormEvent) {
    e.preventDefault();
    if (!currentPwd || newPwd.length < 6) {
      setPwdError("Enter your current password and a new password of at least 6 characters.");
      return;
    }
    if (newPwd !== confirmPwd) {
      setPwdError("New password and confirmation do not match.");
      return;
    }
    setPwdError(null);
    try {
      await authService.changePassword(currentPwd, newPwd);
      toast.success("Local console password updated in SQLite");
      setCurrentPwd("");
      setNewPwd("");
      setConfirmPwd("");
    } catch (err: unknown) {
      if (err instanceof ApiRequestError) {
        setPwdError(err.message);
      } else {
        setPwdError(
          "Local Flask authentication service is not reachable. Password was not changed.",
        );
      }
    }
  }

  async function handlePurgeExpired() {
    try {
      const res = await evidenceService.purgeExpired();
      toast.success(`Purged ${res.removed} expired evidence files`);
    } catch {
      toast.error("Local Flask service not reachable — no evidence files were deleted.");
    }
  }

  const storagePct = Math.round((cfg.storage.usedGb / Math.max(1, cfg.storage.totalGb)) * 100);

  return (
    <AppShell title="Settings">
      <PageHeader
        title="System Settings"
        description="Configure local camera monitoring, DeepFace AI thresholds, alarms, storage retention and integrations."
        actions={
          <>
            <Pill t={backendOnline ? "success" : "neutral"}>
              {backendOnline ? "Live SQLite Config" : "Backend Offline"}
            </Pill>
            <Button disabled={saving} onClick={() => void handleSaveAll()}>
              <Save className="size-4" />
              {saving ? "Saving..." : "Save Changes"}
            </Button>
          </>
        }
      />

      <Tabs defaultValue="general" className="space-y-4">
        <TabsList className="flex h-auto flex-wrap justify-start gap-1 border bg-card p-1">
          <TabsTrigger value="general" className="gap-1.5">
            <Sliders className="size-3.5" /> General
          </TabsTrigger>
          <TabsTrigger value="ai" className="gap-1.5">
            <Brain className="size-3.5" /> AI Recognition
          </TabsTrigger>
          <TabsTrigger value="security" className="gap-1.5">
            <Shield className="size-3.5" /> Security
          </TabsTrigger>
          <TabsTrigger value="storage" className="gap-1.5">
            <HardDrive className="size-3.5" /> Storage
          </TabsTrigger>
          <TabsTrigger value="integrations" className="gap-1.5">
            <Plug className="size-3.5" /> Integrations
          </TabsTrigger>
        </TabsList>

        <TabsContent value="general">
          <Panel title="General System Configuration">
            <div className="grid max-w-2xl gap-4 sm:grid-cols-2">
              <div className="space-y-1.5">
                <Label htmlFor="sys-name">System Name</Label>
                <Input
                  id="sys-name"
                  value={cfg.general.systemName}
                  onChange={(e) =>
                    setCfg((prev) => ({
                      ...prev,
                      general: { ...prev.general, systemName: e.target.value },
                    }))
                  }
                />
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="cam-name">Camera Name</Label>
                <Input
                  id="cam-name"
                  value={cfg.general.cameraName}
                  onChange={(e) =>
                    setCfg((prev) => ({
                      ...prev,
                      general: { ...prev.general, cameraName: e.target.value },
                    }))
                  }
                />
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="tz">Timezone</Label>
                <Select
                  value={cfg.general.timezone}
                  onValueChange={(v) =>
                    setCfg((prev) => ({ ...prev, general: { ...prev.general, timezone: v } }))
                  }
                >
                  <SelectTrigger id="tz">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="Asia/Kolkata">Asia/Kolkata (UTC+05:30)</SelectItem>
                    <SelectItem value="UTC">UTC (UTC+00:00)</SelectItem>
                    <SelectItem value="Europe/London">Europe/London</SelectItem>
                    <SelectItem value="America/New_York">America/New_York</SelectItem>
                  </SelectContent>
                </Select>
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="dt-fmt">Date &amp; Time Format</Label>
                <Select
                  value={cfg.general.dateTimeFormat}
                  onValueChange={(v) => {
                    if (v === "24h" || v === "12h") {
                      setCfg((prev) => ({
                        ...prev,
                        general: { ...prev.general, dateTimeFormat: v },
                      }));
                    }
                  }}
                >
                  <SelectTrigger id="dt-fmt">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="24h">24-hour (YYYY-MM-DD HH:mm:ss)</SelectItem>
                    <SelectItem value="12h">12-hour (MM/DD/YYYY hh:mm AM/PM)</SelectItem>
                  </SelectContent>
                </Select>
              </div>
            </div>
          </Panel>
        </TabsContent>

        <TabsContent value="ai">
          <Panel title="AI Facial Recognition Engine (DeepFace + OpenCV)">
            <div className="max-w-2xl space-y-5">
              <div className="space-y-1.5">
                <Label htmlFor="ai-model">Recognition Model</Label>
                <Select
                  value={cfg.ai.model}
                  onValueChange={(v) => {
                    if (
                      v === "Facenet512" ||
                      v === "ArcFace" ||
                      v === "VGG-Face" ||
                      v === "SFace"
                    ) {
                      setCfg((prev) => ({ ...prev, ai: { ...prev.ai, model: v } }));
                    }
                  }}
                >
                  <SelectTrigger id="ai-model" className="max-w-sm">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="Facenet512">
                      Facenet512 (Balanced accuracy &amp; speed)
                    </SelectItem>
                    <SelectItem value="ArcFace">ArcFace (High precision)</SelectItem>
                    <SelectItem value="VGG-Face">VGG-Face (Legacy compatibility)</SelectItem>
                    <SelectItem value="SFace">SFace (Lightweight edge CPU)</SelectItem>
                  </SelectContent>
                </Select>
              </div>

              <div className="space-y-2">
                <div className="flex items-center justify-between text-sm">
                  <Label>Recognition Confidence Threshold</Label>
                  <span className="font-mono text-xs font-semibold">
                    {Math.round(cfg.ai.threshold * 100)}%
                  </span>
                </div>
                <Slider
                  value={[Math.round(cfg.ai.threshold * 100)]}
                  min={50}
                  max={95}
                  step={1}
                  onValueChange={(vals) => {
                    const next = vals[0];
                    if (next !== undefined) {
                      setCfg((prev) => ({
                        ...prev,
                        ai: { ...prev.ai, threshold: next / 100 },
                      }));
                    }
                  }}
                />
                <p className="text-xs text-muted-foreground">
                  Detections below this threshold are classified as uncertain or unfamiliar.
                </p>
              </div>

              <div className="grid gap-4 sm:grid-cols-2">
                <div className="space-y-1.5">
                  <Label htmlFor="confirm-sec">Detection Confirmation Duration (seconds)</Label>
                  <Input
                    id="confirm-sec"
                    type="number"
                    min={0}
                    max={15}
                    value={cfg.ai.confirmationSeconds}
                    onChange={(e) =>
                      setCfg((prev) => ({
                        ...prev,
                        ai: { ...prev.ai, confirmationSeconds: Number(e.target.value) || 0 },
                      }))
                    }
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="cooldown-sec">Alert Cooldown Duration (seconds)</Label>
                  <Input
                    id="cooldown-sec"
                    type="number"
                    min={5}
                    max={300}
                    value={cfg.ai.cooldownSeconds}
                    onChange={(e) =>
                      setCfg((prev) => ({
                        ...prev,
                        ai: { ...prev.ai, cooldownSeconds: Number(e.target.value) || 5 },
                      }))
                    }
                  />
                </div>
              </div>
            </div>
          </Panel>
        </TabsContent>

        <TabsContent value="security" className="space-y-4">
          <Panel title="Arming & Local Alarm Behaviour">
            <div className="max-w-2xl space-y-5">
              <div className="flex items-center justify-between gap-4 rounded-lg border p-3.5">
                <div>
                  <p className="text-sm font-medium">Arm System Automatically on Startup</p>
                  <p className="text-xs text-muted-foreground">
                    Ensures intrusion monitoring resumes immediately after power recovery.
                  </p>
                </div>
                <Switch
                  checked={cfg.security.armedByDefault}
                  onCheckedChange={(checked) =>
                    setCfg((prev) => ({
                      ...prev,
                      security: { ...prev.security, armedByDefault: checked },
                    }))
                  }
                />
              </div>

              <div className="flex items-center justify-between gap-4 rounded-lg border p-3.5">
                <div>
                  <p className="text-sm font-medium">Automatic Local Evidence Capture</p>
                  <p className="text-xs text-muted-foreground">
                    Save local snapshots whenever an unknown or uncertain face is detected.
                  </p>
                </div>
                <Switch
                  checked={cfg.security.autoEvidenceCapture}
                  onCheckedChange={(checked) =>
                    setCfg((prev) => ({
                      ...prev,
                      security: { ...prev.security, autoEvidenceCapture: checked },
                    }))
                  }
                />
              </div>

              <div className="grid gap-4 sm:grid-cols-2">
                <div className="space-y-1.5">
                  <Label htmlFor="alarm-sound">Local Alarm Sound</Label>
                  <Select
                    value={cfg.security.alarmSound}
                    onValueChange={(v) => {
                      if (v === "siren-high" || v === "pulse-alert" || v === "chime-warning") {
                        setCfg((prev) => ({
                          ...prev,
                          security: { ...prev.security, alarmSound: v },
                        }));
                      }
                    }}
                  >
                    <SelectTrigger id="alarm-sound">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="siren-high">High-Pitch Security Siren</SelectItem>
                      <SelectItem value="pulse-alert">Pulsed Intrusion Alert</SelectItem>
                      <SelectItem value="chime-warning">Indoor Warning Chime</SelectItem>
                    </SelectContent>
                  </Select>
                </div>

                <div className="space-y-2">
                  <div className="flex items-center justify-between text-sm">
                    <Label>Alarm Volume</Label>
                    <span className="font-mono text-xs font-semibold">
                      {cfg.security.alarmVolume}%
                    </span>
                  </div>
                  <Slider
                    value={[cfg.security.alarmVolume]}
                    min={0}
                    max={100}
                    step={5}
                    onValueChange={(vals) => {
                      const next = vals[0];
                      if (next !== undefined) {
                        setCfg((prev) => ({
                          ...prev,
                          security: { ...prev.security, alarmVolume: next },
                        }));
                      }
                    }}
                  />
                </div>
              </div>
            </div>
          </Panel>

          <Panel title="Local Admin Password Management">
            <form onSubmit={(e) => void handlePasswordSubmit(e)} className="max-w-md space-y-3.5">
              <div className="space-y-1.5">
                <Label htmlFor="cur-pwd">Current Password</Label>
                <Input
                  id="cur-pwd"
                  type="password"
                  value={currentPwd}
                  onChange={(e) => setCurrentPwd(e.target.value)}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="new-pwd">New Password</Label>
                <Input
                  id="new-pwd"
                  type="password"
                  value={newPwd}
                  onChange={(e) => setNewPwd(e.target.value)}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="cfm-pwd">Confirm New Password</Label>
                <Input
                  id="cfm-pwd"
                  type="password"
                  value={confirmPwd}
                  onChange={(e) => setConfirmPwd(e.target.value)}
                />
              </div>
              {pwdError && (
                <p
                  role="alert"
                  className="rounded-lg border border-destructive/30 bg-destructive/10 p-2.5 text-xs text-destructive"
                >
                  {pwdError}
                </p>
              )}
              <Button type="submit" variant="outline">
                <Lock className="size-4" />
                Update Local Password
              </Button>
            </form>
          </Panel>
        </TabsContent>

        <TabsContent value="storage">
          <Panel title="Local Disk & Evidence Storage">
            <div className="max-w-2xl space-y-5">
              <div className="space-y-2">
                <div className="flex items-center justify-between text-sm">
                  <span className="font-medium">Local Storage Usage</span>
                  <span className="font-mono text-xs text-muted-foreground">
                    {cfg.storage.usedGb} GB / {cfg.storage.totalGb} GB ({storagePct}%)
                  </span>
                </div>
                <Progress value={storagePct} className="h-2.5" />
                <div className="flex flex-wrap gap-4 text-xs text-muted-foreground">
                  <span>Evidence snapshots: {cfg.storage.evidenceGb} GB</span>
                  <span>SQLite event database: {cfg.storage.databaseGb} GB</span>
                </div>
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="retention">Evidence Retention Period</Label>
                <Select
                  value={String(cfg.storage.retentionDays)}
                  onValueChange={(v) =>
                    setCfg((prev) => ({
                      ...prev,
                      storage: { ...prev.storage, retentionDays: Number(v) || 30 },
                    }))
                  }
                >
                  <SelectTrigger id="retention" className="max-w-xs">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="7">7 days</SelectItem>
                    <SelectItem value="14">14 days</SelectItem>
                    <SelectItem value="30">30 days (Recommended)</SelectItem>
                    <SelectItem value="60">60 days</SelectItem>
                    <SelectItem value="90">90 days</SelectItem>
                  </SelectContent>
                </Select>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border p-3.5">
                <div>
                  <p className="text-sm font-medium">Purge Expired Evidence Files</p>
                  <p className="text-xs text-muted-foreground">
                    Immediately remove local snapshots older than {cfg.storage.retentionDays} days.
                  </p>
                </div>
                <AlertDialog>
                  <AlertDialogTrigger asChild>
                    <Button variant="outline" className="text-destructive hover:text-destructive">
                      <Trash2 className="size-4" />
                      Purge Expired
                    </Button>
                  </AlertDialogTrigger>
                  <AlertDialogContent>
                    <AlertDialogHeader>
                      <AlertDialogTitle>Purge expired local evidence?</AlertDialogTitle>
                      <AlertDialogDescription>
                        Files older than {cfg.storage.retentionDays} days will be permanently
                        deleted from local disk via the Flask service.
                      </AlertDialogDescription>
                    </AlertDialogHeader>
                    <AlertDialogFooter>
                      <AlertDialogCancel>Cancel</AlertDialogCancel>
                      <AlertDialogAction
                        onClick={() => void handlePurgeExpired()}
                        className="bg-destructive text-destructive-foreground hover:bg-destructive/90"
                      >
                        Purge files
                      </AlertDialogAction>
                    </AlertDialogFooter>
                  </AlertDialogContent>
                </AlertDialog>
              </div>
            </div>
          </Panel>
        </TabsContent>

        <TabsContent value="integrations">
          <Panel title="External Integrations & Offline Synchronisation">
            <div className="max-w-2xl space-y-5">
              <div className="flex items-start gap-2.5 rounded-lg border border-primary/20 bg-accent/60 p-3 text-xs text-foreground">
                <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-primary" />
                <span>
                  <strong>Backend-only credentials:</strong> Configure <code>FIREBASE_API_KEY</code>
                  , <code>TELEGRAM_BOT_TOKEN</code> and <code>TELEGRAM_CHAT_ID</code> in{" "}
                  <code>backend/.env.local</code> (gitignored). Facial photos, embeddings and
                  intrusion evidence never leave local storage.
                </span>
              </div>

              <div className="divide-y rounded-xl border">
                <div className="flex flex-wrap items-center justify-between gap-3 p-4">
                  <div>
                    <p className="text-sm font-semibold">
                      Firebase Cloud Firestore (smart-security-33950)
                    </p>
                    <p className="text-xs text-muted-foreground">
                      Real-time event metadata synchronisation &amp; snapshot listener.
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    <Pill
                      t={
                        cfg.integrations.firebaseStatus === "connected"
                          ? "success"
                          : cfg.integrations.firebaseStatus === "offline"
                            ? "info"
                            : "warning"
                      }
                    >
                      {cfg.integrations.firebaseStatus === "connected"
                        ? "Connected"
                        : cfg.integrations.firebaseStatus === "offline"
                          ? "Offline queue"
                          : "Awaiting key"}
                    </Pill>
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={testing === "firebase"}
                      onClick={() => void handleTestIntegration("firebase")}
                    >
                      {testing === "firebase" ? "Testing..." : "Test Connection"}
                    </Button>
                  </div>
                </div>

                <div className="space-y-3 p-4">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div>
                      <p className="text-sm font-semibold">Self-Hosted n8n Automation</p>
                      <p className="text-xs text-muted-foreground">
                        Triggered by the Firestore real-time listener to dispatch Telegram alerts.
                      </p>
                    </div>
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={testing === "n8n"}
                      onClick={() => void handleTestIntegration("n8n")}
                    >
                      {testing === "n8n" ? "Testing..." : "Test Connection"}
                    </Button>
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="n8n-url" className="text-xs">
                      Webhook Endpoint URL (<code>POST /webhook/smarthomeguardian-alert</code>)
                    </Label>
                    <Input
                      id="n8n-url"
                      value={cfg.integrations.n8nWebhookUrl}
                      onChange={(e) =>
                        setCfg((prev) => ({
                          ...prev,
                          integrations: { ...prev.integrations, n8nWebhookUrl: e.target.value },
                        }))
                      }
                    />
                  </div>
                  <div className="space-y-1">
                    <div className="flex items-center justify-between gap-2">
                      <Label htmlFor="n8n-api-key" className="text-xs">
                        Header Auth Key (<code>X-API-Key</code>, stored locally in SQLite only)
                      </Label>
                      <Pill t={cfg.integrations.hasN8nApiKey ? "success" : "neutral"}>
                        {cfg.integrations.hasN8nApiKey
                          ? "Key saved on backend"
                          : "Optional / unset"}
                      </Pill>
                    </div>
                    <Input
                      id="n8n-api-key"
                      type="password"
                      autoComplete="off"
                      placeholder={
                        cfg.integrations.hasN8nApiKey
                          ? "Leave blank to keep existing X-API-Key"
                          : "Enter n8n Header Auth X-API-Key"
                      }
                      value={n8nApiKeyInput}
                      onChange={(e) => setN8nApiKeyInput(e.target.value)}
                    />
                  </div>
                </div>

                <div className="flex flex-wrap items-center justify-between gap-3 p-4">
                  <div>
                    <p className="text-sm font-semibold">Telegram Bot API</p>
                    <p className="text-xs text-muted-foreground">
                      Homeowner intrusion alerts (real-time &amp; delayed offline timestamps).
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    <Pill t={cfg.integrations.telegramStatus === "connected" ? "success" : "info"}>
                      {cfg.integrations.telegramStatus === "connected"
                        ? "Direct + n8n"
                        : "Via n8n workflow"}
                    </Pill>
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={testing === "telegram"}
                      onClick={() => void handleTestIntegration("telegram")}
                    >
                      {testing === "telegram" ? "Testing..." : "Test Connection"}
                    </Button>
                  </div>
                </div>
              </div>

              <div className="space-y-4 rounded-xl border p-4">
                <div className="flex items-center justify-between gap-4">
                  <div>
                    <p className="text-sm font-medium">Auto-Sync Offline Queue on Reconnect</p>
                    <p className="text-xs text-muted-foreground">
                      Automatically flush pending SQLite events when internet connectivity returns.
                    </p>
                  </div>
                  <Switch
                    checked={cfg.integrations.autoSyncOnReconnect}
                    onCheckedChange={(checked) =>
                      setCfg((prev) => ({
                        ...prev,
                        integrations: { ...prev.integrations, autoSyncOnReconnect: checked },
                      }))
                    }
                  />
                </div>
                <div className="grid gap-4 sm:grid-cols-2">
                  <div className="space-y-1.5">
                    <Label htmlFor="retry-int">Retry Interval (seconds)</Label>
                    <Input
                      id="retry-int"
                      type="number"
                      min={5}
                      max={600}
                      value={cfg.integrations.retryIntervalSeconds}
                      onChange={(e) =>
                        setCfg((prev) => ({
                          ...prev,
                          integrations: {
                            ...prev.integrations,
                            retryIntervalSeconds: Number(e.target.value) || 15,
                          },
                        }))
                      }
                    />
                  </div>
                  <div className="space-y-1.5">
                    <Label htmlFor="batch-size">Sync Batch Size</Label>
                    <Input
                      id="batch-size"
                      type="number"
                      min={5}
                      max={100}
                      value={cfg.integrations.syncBatchSize}
                      onChange={(e) =>
                        setCfg((prev) => ({
                          ...prev,
                          integrations: {
                            ...prev.integrations,
                            syncBatchSize: Number(e.target.value) || 25,
                          },
                        }))
                      }
                    />
                  </div>
                </div>
              </div>
            </div>
          </Panel>
        </TabsContent>
      </Tabs>
    </AppShell>
  );
}
