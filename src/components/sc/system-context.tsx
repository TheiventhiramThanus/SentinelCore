import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { cameraService, systemService } from "@/lib/api/services";
import type { SystemOverview } from "@/lib/api/system";
import type { RecognitionFrameResult } from "@/lib/api/recognition";

interface SystemState {
  armed: boolean;
  setArmed: (v: boolean) => void;
  monitoring: boolean;
  setMonitoring: (v: boolean) => void;
  muted: boolean;
  setMuted: (v: boolean) => void;
  alarmActive: boolean;
  setAlarmActive: (v: boolean) => void;
  silenceAlarm: () => Promise<void>;
  sessionSeconds: number;
  cameraName: string;
  setCameraName: (name: string) => void;
  backendOnline: boolean;
  internetOnline: boolean;
  overview: SystemOverview | null;
  liveDetection: RecognitionFrameResult | null;
  setLiveDetection: (res: RecognitionFrameResult | null) => void;
  refreshSystem: () => Promise<void>;
}

const Ctx = createContext<SystemState | null>(null);

function playBrowserAlarmTone() {
  try {
    const AudioCtx = window.AudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = "triangle";
    osc.frequency.setValueAtTime(1040, ctx.currentTime);
    osc.frequency.setValueAtTime(1480, ctx.currentTime + 0.14);
    gain.gain.setValueAtTime(0.08, ctx.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.3);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start();
    osc.stop(ctx.currentTime + 0.3);
    osc.onended = () => {
      void ctx.close();
    };
  } catch {
    // Browser autoplay policies may block audio before user gesture
  }
}

export function SystemProvider({ children }: { children: ReactNode }) {
  const [armed, setArmedState] = useState(true);
  const [monitoring, setMonitoringState] = useState(false);
  const [muted, setMutedState] = useState(false);
  const [alarmActive, setAlarmActive] = useState(false);
  const [sessionSeconds, setSessionSeconds] = useState(0);
  const [cameraName, setCameraName] = useState("CAM-01 · Front Door");
  const [backendOnline, setBackendOnline] = useState(false);
  const [internetOnline, setInternetOnline] = useState(true);
  const [overview, setOverview] = useState<SystemOverview | null>(null);
  const [liveDetection, setLiveDetection] = useState<RecognitionFrameResult | null>(null);
  const initializedFromBackend = useRef(false);

  const refreshSystem = useCallback(async () => {
    try {
      const data = await systemService.overview();
      setOverview(data);
      setBackendOnline(true);
      setInternetOnline(data.internetOnline);
      setAlarmActive(data.camera.alarmActive);
      setCameraName(data.camera.cameraName);
      if (!initializedFromBackend.current) {
        setArmedState(data.camera.armed);
        setMutedState(data.camera.alarmMuted);
        initializedFromBackend.current = true;
      }
    } catch {
      setBackendOnline(false);
      setInternetOnline(typeof navigator !== "undefined" ? navigator.onLine : false);
    }
  }, []);

  useEffect(() => {
    void refreshSystem();
    const poll = setInterval(() => {
      void refreshSystem();
    }, 5000);
    return () => clearInterval(poll);
  }, [refreshSystem]);

  useEffect(() => {
    if (!monitoring) {
      setSessionSeconds(0);
      return;
    }
    const timer = setInterval(() => {
      setSessionSeconds((s) => s + 1);
    }, 1000);
    return () => clearInterval(timer);
  }, [monitoring]);

  useEffect(() => {
    if (!alarmActive || muted) return;
    playBrowserAlarmTone();
    const t = setInterval(playBrowserAlarmTone, 1400);
    return () => clearInterval(t);
  }, [alarmActive, muted]);

  const setArmed = useCallback((v: boolean) => {
    setArmedState(v);
    if (!v) setAlarmActive(false);
    void cameraService.arm(v).catch(() => undefined);
  }, []);

  const setMonitoring = useCallback((v: boolean) => {
    setMonitoringState(v);
    if (!v) setLiveDetection(null);
    void cameraService.monitor(v).catch(() => undefined);
  }, []);

  const setMuted = useCallback((v: boolean) => {
    setMutedState(v);
    void cameraService.setAlarmMute(v).catch(() => undefined);
  }, []);

  const silenceAlarm = useCallback(async () => {
    setAlarmActive(false);
    await cameraService.silenceAlarm().catch(() => undefined);
  }, []);

  const value = useMemo(
    () => ({
      armed,
      setArmed,
      monitoring,
      setMonitoring,
      muted,
      setMuted,
      alarmActive,
      setAlarmActive,
      silenceAlarm,
      sessionSeconds,
      cameraName,
      setCameraName,
      backendOnline,
      internetOnline,
      overview,
      liveDetection,
      setLiveDetection,
      refreshSystem,
    }),
    [
      armed,
      setArmed,
      monitoring,
      setMonitoring,
      muted,
      setMuted,
      alarmActive,
      silenceAlarm,
      sessionSeconds,
      cameraName,
      backendOnline,
      internetOnline,
      overview,
      liveDetection,
      refreshSystem,
    ],
  );

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useSystem() {
  const v = useContext(Ctx);
  if (!v) throw new Error("useSystem must be used inside SystemProvider");
  return v;
}
