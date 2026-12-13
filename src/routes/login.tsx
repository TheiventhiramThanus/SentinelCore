import { createFileRoute, Link } from "@tanstack/react-router";
import { useEffect, useState, type FormEvent } from "react";
import { Eye, EyeOff, HardDrive, Loader2, ArrowLeft, ShieldPlus } from "lucide-react";
import { toast } from "sonner";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Button } from "@/components/ui/button";
import { Logo } from "@/components/sc/logo";
import { ApiRequestError } from "@/lib/api/client";
import { authService } from "@/lib/api/services";
import { pageHead } from "@/lib/seo";

export const Route = createFileRoute("/login")({
  head: () => pageHead("Sign in", "Sign in to the SentinelCore local security console."),
  component: Login,
});

function Login() {
  const [show, setShow] = useState(false);
  const [needsSetup, setNeedsSetup] = useState(false);
  const [backendReachable, setBackendReachable] = useState<boolean | null>(null);
  const [user, setUser] = useState("");
  const [pass, setPass] = useState("");
  const [errors, setErrors] = useState<{ user?: string; pass?: string; form?: string }>({});
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    void authService
      .session()
      .then((sess) => {
        setBackendReachable(true);
        setNeedsSetup(Boolean(sess.needsSetup));
      })
      .catch(() => {
        setBackendReachable(false);
      });
  }, []);

  async function submit(e: FormEvent) {
    e.preventDefault();
    const next: typeof errors = {};
    if (!user.trim()) next.user = "Enter your username";
    if (pass.length < 6) next.pass = "Password must be at least 6 characters";
    setErrors(next);
    if (Object.keys(next).length) return;
    setBusy(true);
    try {
      if (needsSetup) {
        await authService.setup(user, pass);
        toast.success("Local admin account created");
      } else {
        await authService.login(user, pass);
        toast.success("Signed in to local console");
      }
      window.location.assign("/");
    } catch (err: unknown) {
      if (err instanceof ApiRequestError) {
        setErrors({ form: err.message });
      } else {
        setErrors({
          form: "Cannot reach the local SentinelCore Flask service (http://localhost:5000/api). Start `python run_backend.py` to authenticate.",
        });
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid min-h-screen place-items-center bg-background p-4">
      <div className="w-full max-w-sm rounded-xl border bg-card p-8 shadow-xs">
        <Logo />
        <h1 className="mt-6 text-xl font-bold tracking-tight">
          {needsSetup ? "Create local admin account" : "Sign in to console"}
        </h1>
        <p className="mt-1 text-sm text-muted-foreground">
          {needsSetup
            ? "First-run setup: credentials are hashed and stored locally in SQLite."
            : "Authentication runs locally on this device — no internet required."}
        </p>

        <form onSubmit={(e) => void submit(e)} className="mt-6 space-y-4" noValidate>
          <div className="space-y-1.5">
            <Label htmlFor="u">Username</Label>
            <Input
              id="u"
              placeholder="admin"
              value={user}
              onChange={(e) => setUser(e.target.value)}
              autoComplete="username"
              aria-invalid={!!errors.user}
            />
            {errors.user && <p className="text-xs text-destructive">{errors.user}</p>}
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="p">Password</Label>
            <div className="relative">
              <Input
                id="p"
                type={show ? "text" : "password"}
                placeholder={needsSetup ? "Create password (min 6 chars)" : "Enter local password"}
                value={pass}
                onChange={(e) => setPass(e.target.value)}
                autoComplete={needsSetup ? "new-password" : "current-password"}
                aria-invalid={!!errors.pass}
                className="pr-10"
              />
              <button
                type="button"
                onClick={() => setShow(!show)}
                aria-label={show ? "Hide password" : "Show password"}
                className="absolute right-2.5 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
              >
                {show ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
              </button>
            </div>
            {errors.pass && <p className="text-xs text-destructive">{errors.pass}</p>}
          </div>

          {errors.form && (
            <p
              role="alert"
              className="rounded-lg border border-destructive/30 bg-destructive/10 p-3 text-xs text-destructive"
            >
              {errors.form}
            </p>
          )}

          <Button type="submit" className="w-full" disabled={busy}>
            {busy ? (
              <Loader2 className="size-4 animate-spin" />
            ) : needsSetup ? (
              <ShieldPlus className="size-4" />
            ) : null}
            {needsSetup ? "Initialize Local Admin" : "Sign in locally"}
          </Button>
        </form>

        <div className="mt-5 flex items-center gap-2 rounded-lg border bg-muted/60 p-3 text-xs text-muted-foreground">
          <HardDrive className="size-4 shrink-0 text-primary" />
          <span>
            {backendReachable
              ? "Local Flask + SQLite auth service online"
              : "Offline authentication · Verified by local Flask + SQLite service"}
          </span>
        </div>

        <div className="mt-4 border-t pt-4 text-center">
          <Button
            asChild
            variant="ghost"
            size="sm"
            className="w-full text-xs text-muted-foreground"
          >
            <Link to="/">
              <ArrowLeft className="size-3.5" />
              Return to Console View
            </Link>
          </Button>
        </div>
      </div>
    </div>
  );
}
