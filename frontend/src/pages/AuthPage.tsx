import { useNavigate, useLocation, Link } from "react-router-dom";
import { useEffect, useRef, useState } from "react";
import { GoogleSignInButton } from "@/components/GoogleSignInButton";
import {
  AlertCircle,
  ArrowLeft,
  ArrowRight,
  Eye,
  EyeOff,
  Loader2,
  Lock,
  Mail,
  User,
  Phone,
  ShieldCheck,
} from "lucide-react";
import { OrcaLogo } from "@/components/orca/Logo";
import { getLocalizedAppName } from "@/lib/brand";
import { useI18n } from "@/lib/orca/i18n";
import { authOceanCopy } from "@/lib/orca/ui-copy";
import { useSession } from "@/lib/orca/session";
import { LanguageMenu } from "@/components/orca/LanguageMenu";
import { ThemeToggle } from "@/components/orca/ThemeToggle";
import { AppearanceMenu } from "@/components/orca/AppearanceMenu";
import { ServiceStatusBanner } from "@/components/orca/ServiceStatusBanner";
import { statusBannerCopy } from "@/lib/orca/status-banner-copy";
import "@/components/orca/public-pages.css";
import { SEO } from "@/components/SEO";
import { trackEvent } from "@/lib/orca/analytics";
import {
  confirmPasswordReset,
  reportBackendHealthUnavailable,
  requestPasswordReset,
  resendVerificationOtp,
  warmUpBackend,
} from "@/services/api";
import {
  normalizePhoneNumber,
  PHONE_CONSENT_TEXT,
  PHONE_VALIDATION_MESSAGE,
} from "@/lib/orca/phone";

interface FieldErrors {
  name?: string;
  email?: string;
  phone?: string;
  password?: string;
  confirm?: string;
  resetToken?: string;
  otp?: string;
}

function isBackendOutageError(err: unknown): boolean {
  if (!err || typeof err !== "object") return false;
  const typed = err as { status?: unknown; code?: unknown; message?: unknown };
  if (typed.status === 502 || typed.status === 503 || typed.status === 504) return true;
  if (typed.code === "ACCOUNT_STORAGE_UNAVAILABLE") return true;
  const msg = typeof typed.message === "string" ? typed.message : "";
  return /ACCOUNT_STORAGE_UNAVAILABLE|Service Unavailable|Failed to fetch|NetworkError|Load failed/i.test(
    msg,
  );
}

export default function AuthPage() {
  const { lang, t } = useI18n();
  const { signIn, signInGoogle, register, verifyEmail } = useSession();
  const navigate = useNavigate();
  const { state } = useLocation();
  const [mode, setMode] = useState<"signin" | "register" | "verify" | "reset">("signin");
  const [signInMethod, setSignInMethod] = useState<"email" | "phone">("email");
  const [form, setForm] = useState({
    name: "",
    email: "",
    phone: "",
    password: "",
    confirm: "",
    resetToken: "",
  });
  const [pendingEmail, setPendingEmail] = useState("");
  const [otpCode, setOtpCode] = useState("");
  const [resendCountdown, setResendCountdown] = useState(0);
  const [verifyNotice, setVerifyNotice] = useState<string | null>(null);
  const [resendingOtp, setResendingOtp] = useState(false);
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({});
  const [googleError, setGoogleError] = useState<string | null>(null);
  const [loginError, setLoginError] = useState<string | null>(null);
  const [resetStatus, setResetStatus] = useState<string | null>(null);
  const [resetStep, setResetStep] = useState<"request" | "confirm">("request");
  const submittingRef = useRef(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [submitStage, setSubmitStage] = useState<"initial" | "waking" | "starting">("initial");
  const [remember, setRemember] = useState(true);
  const [showPassword, setShowPassword] = useState(false);

  // Pre-warm the backend while the user types credentials so cold-start latency is hidden.
  useEffect(() => {
    warmUpBackend();
  }, []);

  useEffect(() => {
    if (!isSubmitting) return;
    const t1 = window.setTimeout(() => setSubmitStage("waking"), 2500);
    const t2 = window.setTimeout(() => setSubmitStage("starting"), 8000);
    return () => {
      window.clearTimeout(t1);
      window.clearTimeout(t2);
    };
  }, [isSubmitting]);

  useEffect(() => {
    if (mode !== "verify" || resendCountdown <= 0) return;
    const timer = window.setInterval(() => {
      setResendCountdown((prev) => (prev <= 1 ? 0 : prev - 1));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [mode, resendCountdown]);

  const clearErrors = () => {
    setGoogleError(null);
    setLoginError(null);
    setResetStatus(null);
  };

  const set =
    (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) => {
      setForm((f) => ({ ...f, [k]: e.target.value }));
      if (fieldErrors[k]) {
        setFieldErrors((prev) => ({ ...prev, [k]: undefined }));
      }
      setLoginError(null);
      setGoogleError(null);
    };

  const resolvePostAuthTarget = (navState: unknown): string => {
    const rawFrom =
      navState && typeof navState === "object" && "from" in navState
        ? (navState as { from?: unknown }).from
        : null;
    if (
      typeof rawFrom === "string" &&
      /^(?:\/(?:dashboard|map|location|alerts|services|settings|operations|admin|officer)|\/assistant\/c\/[0-9a-f-]{36})$/i.test(
        rawFrom,
      )
    ) {
      return rawFrom;
    }
    return "/dashboard";
  };

  const validate = (): boolean => {
    const errors: FieldErrors = {};
    const email = form.email.trim();
    const phone = form.phone.trim();
    const validEmail = /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email);

    if (mode === "register") {
      if (!form.name.trim()) {
        errors.name = "Please enter your full name or vessel master name.";
      }
      if (!email) {
        errors.email = "Email address is required.";
      } else if (!validEmail) {
        errors.email = "Enter a valid email address.";
      }
      if (!phone) {
        errors.phone = "Mobile number is required.";
      } else if (!normalizePhoneNumber(phone)) {
        errors.phone = PHONE_VALIDATION_MESSAGE;
      }
      if (form.password !== form.confirm) {
        errors.confirm = "Passwords do not match.";
      }
    } else if (signInMethod === "email") {
      if (!email) {
        errors.email = "Please enter your email address.";
      } else if (!validEmail) {
        errors.email = "Enter a valid email address.";
      }
    } else {
      if (!phone) {
        errors.phone = "Please enter your mobile number.";
      } else if (!normalizePhoneNumber(phone)) {
        errors.phone = PHONE_VALIDATION_MESSAGE;
      }
    }

    if (!form.password) {
      errors.password = "Password is required.";
    } else if (form.password.length < 6) {
      errors.password = "Password must be at least 6 characters in length.";
    }

    setFieldErrors(errors);
    return Object.keys(errors).length === 0;
  };

  async function submitGoogle(credential: string) {
    if (submittingRef.current) return;
    submittingRef.current = true;
    setSubmitStage("initial");
    setIsSubmitting(true);
    clearErrors();
    try {
      await signInGoogle(credential, remember, lang);
      navigate(resolvePostAuthTarget(state), { replace: true });
    } catch (error) {
      if (isBackendOutageError(error)) {
        try {
          reportBackendHealthUnavailable?.();
        } catch {
          // ignore in partial mocks
        }
        setGoogleError((statusBannerCopy[lang] ?? statusBannerCopy.en).loginUnavailable);
      } else {
        setGoogleError(
          error instanceof Error
            ? error.message
            : "Google sign-in failed. Please retry.",
        );
      }
    } finally {
      submittingRef.current = false;
      setIsSubmitting(false);
    }
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (submittingRef.current) return;
    clearErrors();

    if (!validate()) return;
    submittingRef.current = true;
    setSubmitStage("initial");
    setIsSubmitting(true);
    try {
      const cleanedEmail = form.email.trim().toLowerCase();
      const normalizedPhone = normalizePhoneNumber(form.phone) || form.phone.trim();
      if (mode === "register") {
        const outcome = await register({
          email: cleanedEmail,
          mobileNumber: normalizedPhone,
          password: form.password,
          name: form.name.trim() || "Marine Fisher",
          preferredLanguage: lang || "en",
          remember,
        });
        if (outcome && typeof outcome === "object" && "verificationRequired" in outcome && outcome.verificationRequired) {
          setPendingEmail(outcome.email);
          setOtpCode("");
          setResendCountdown(outcome.resendCooldownSeconds ?? 60);
          setVerifyNotice(outcome.message || "Enter the 6-digit verification code sent to your email.");
          setFieldErrors({});
          setMode("verify");
          return;
        }
      } else {
        const signInIdentifier = signInMethod === "email" ? cleanedEmail : normalizedPhone;
        await signIn({
          contact: signInIdentifier,
          password: form.password,
          remember,
        });
      }
      trackEvent("user_auth_success", {
        mode,
        contactType: mode === "register" || signInMethod === "email" ? "email" : "mobile_nmfd",
      });
      navigate(resolvePostAuthTarget(state), { replace: true });
    } catch (err: unknown) {
      if (
        err &&
        typeof err === "object" &&
        (err as { code?: string }).code === "EMAIL_VERIFICATION_REQUIRED"
      ) {
        const typed = err as { email?: string; resendCooldownSeconds?: number; message?: string };
        setPendingEmail(typed.email || form.email.trim().toLowerCase());
        setOtpCode("");
        setResendCountdown(typed.resendCooldownSeconds ?? 60);
        setVerifyNotice(
          typed.message || "Please verify your email address with the 6-digit code sent to your inbox.",
        );
        setFieldErrors({});
        setMode("verify");
        return;
      }
      if (isBackendOutageError(err)) {
        try {
          reportBackendHealthUnavailable?.();
        } catch {
          // ignore in partial mocks
        }
        setLoginError((statusBannerCopy[lang] ?? statusBannerCopy.en).loginUnavailable);
      } else {
        const msg =
          err instanceof Error
            ? err.message
            : "Authentication failed. Please verify credentials and retry.";
        setLoginError(msg);
      }
    } finally {
      submittingRef.current = false;
      setIsSubmitting(false);
    }
  }

  async function submitVerifyOtp(e: React.FormEvent) {
    e.preventDefault();
    if (submittingRef.current) return;
    clearErrors();
    const cleaned = otpCode.replace(/\D/g, "");
    if (cleaned.length !== 6) {
      setFieldErrors({ otp: "Enter the 6-digit verification code from your email." });
      return;
    }
    submittingRef.current = true;
    setSubmitStage("initial");
    setIsSubmitting(true);
    try {
      await verifyEmail({ email: pendingEmail, code: cleaned, remember });
      trackEvent("user_auth_success", { mode: "verify", contactType: "email" });
      navigate(resolvePostAuthTarget(state), { replace: true });
    } catch (err: unknown) {
      setLoginError(
        err instanceof Error ? err.message : "Could not verify your code. Please check and retry.",
      );
    } finally {
      submittingRef.current = false;
      setIsSubmitting(false);
    }
  }

  async function handleResendOtp() {
    if (resendingOtp || resendCountdown > 0 || !pendingEmail) return;
    setResendingOtp(true);
    setLoginError(null);
    try {
      const res = await resendVerificationOtp(pendingEmail);
      setResendCountdown(
        typeof res?.resend_cooldown_seconds === "number" ? res.resend_cooldown_seconds : 60,
      );
      setVerifyNotice(
        res?.message || "A new 6-digit verification code has been sent to your email.",
      );
    } catch (err: unknown) {
      const retryAfter =
        err && typeof err === "object" && typeof (err as { retryAfterSeconds?: unknown }).retryAfterSeconds === "number"
          ? (err as { retryAfterSeconds: number }).retryAfterSeconds
          : null;
      if (retryAfter && retryAfter > 0) {
        setResendCountdown(retryAfter);
      }
      setLoginError(
        err instanceof Error ? err.message : "Unable to resend verification code right now.",
      );
    } finally {
      setResendingOtp(false);
    }
  }

  async function submitReset(e: React.FormEvent) {
    e.preventDefault();
    if (submittingRef.current) return;
    clearErrors();
    const email = form.email.trim();
    if (resetStep === "request") {
      const validEmail = /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email);
      if (!validEmail) {
        setFieldErrors({ email: "Password reset works by email. Enter the email on your account." });
        return;
      }
      submittingRef.current = true;
      setIsSubmitting(true);
      try {
        const res = await requestPasswordReset(email);
        setResetStatus(res?.message || "If a matching account exists, password reset instructions have been sent to your email.");
        setResetStep("confirm");
      } catch (err: unknown) {
        const msg =
          err instanceof Error && (err as { code?: string }).code === "PASSWORD_RESET_DELIVERY_UNCONFIGURED"
            ? "Password reset email delivery is not configured on this server yet."
            : err instanceof Error
              ? err.message
              : "Could not start password reset.";
        setLoginError(msg);
      } finally {
        submittingRef.current = false;
        setIsSubmitting(false);
      }
      return;
    }

    if (!form.resetToken.trim()) {
      setLoginError("Enter the reset code sent to your email.");
      return;
    }
    if (!form.password || form.password.length < 6) {
      setFieldErrors({ password: "Password must be at least 6 characters in length." });
      return;
    }
    submittingRef.current = true;
    setSubmitStage("initial");
    setIsSubmitting(true);
    try {
      await confirmPasswordReset(form.resetToken.trim(), form.password);
      setMode("signin");
      setSignInMethod("email");
      setResetStep("request");
      setFieldErrors({});
      setForm((f) => ({ ...f, resetToken: "", password: "" }));
      setResetStatus("Password updated. Please sign in with your new password.");
    } catch (err: unknown) {
      setLoginError(err instanceof Error ? err.message : "Password reset failed.");
    } finally {
      submittingRef.current = false;
      setIsSubmitting(false);
    }
  }

  return (
    <div className="auth-page">
      <section className="auth-form-panel">
        <div className="auth-form-inner">
          <SEO
            title={
              mode === "signin"
                ? "Fisher & Vessel Login | Matsya"
                : "Register Vessel & Fisher Profile | Matsya"
            }
            description="Sign in to your Matsya account using your email or mobile number and password."
          />

          {/* Back to Home Navigation */}
          <div className="auth-back-row">
            <Link
              to="/"
              className="inline-flex items-center gap-1.5 text-xs font-semibold text-muted-foreground transition-colors hover:text-teal-400 group"
            >
              <ArrowLeft className="size-3.5 transition-transform group-hover:-translate-x-0.5" />
              <span>Back to home</span>
            </Link>
            <div className="flex items-center gap-1"><LanguageMenu /><ThemeToggle /><AppearanceMenu /></div>
          </div>

          <div className="flex items-center gap-3">
            <Link
              to="/"
              aria-label="Matsya Home"
              className="transition-transform hover:scale-105"
            >
              <OrcaLogo className="size-10" />
            </Link>
            <Link to="/" className="group block">
              <span className="text-xs font-mono uppercase tracking-widest text-teal-700 dark:text-teal-300 font-semibold block">
                powered by ORCA
              </span>
              <span className="text-base font-bold text-foreground group-hover:text-teal-400 transition-colors">
                {getLocalizedAppName(lang)}
              </span>
            </Link>
          </div>

          <h1 className="mt-6 text-2xl font-bold tracking-tight text-foreground">
            {mode === "signin"
              ? t("auth.title")
              : mode === "register"
                ? t("auth.registerTitle")
                : mode === "verify"
                  ? "Verify your email"
                  : "Reset your Matsya password"}
          </h1>
          <p className="mt-1.5 text-xs sm:text-sm text-muted-foreground">
            {mode === "verify"
              ? `We sent a 6-digit code to ${pendingEmail}. Enter it within 10 minutes to activate your account.`
              : t("auth.subtitle")}
          </p>

          <ServiceStatusBanner />

          {resetStatus && (
            <p role="status" className="mt-4 rounded-lg border border-teal-500/40 bg-teal-500/10 p-3 text-xs text-teal-600 dark:text-teal-300">
              {resetStatus}
            </p>
          )}

          {mode === "verify" ? (
            <form onSubmit={submitVerifyOtp} className="mt-6 space-y-4" noValidate>
              {verifyNotice && (
                <p role="status" className="rounded-lg border border-teal-500/40 bg-teal-500/10 p-3 text-xs text-teal-700 dark:text-teal-300">
                  {verifyNotice}
                </p>
              )}
              <div className="space-y-1.5">
                <label
                  htmlFor="otp-code"
                  className="text-xs font-semibold text-foreground flex items-center justify-between"
                >
                  <span>6-digit verification code</span>
                  {fieldErrors.otp && (
                    <span className="text-[11px] font-normal text-rose-500 flex items-center gap-1">
                      <AlertCircle className="size-3" />
                      {fieldErrors.otp}
                    </span>
                  )}
                </label>
                <div className="relative">
                  <input
                    id="otp-code"
                    type="text"
                    inputMode="numeric"
                    autoComplete="one-time-code"
                    maxLength={6}
                    value={otpCode}
                    onChange={(e) => {
                      const digits = e.target.value.replace(/\D/g, "").slice(0, 6);
                      setOtpCode(digits);
                      if (fieldErrors.otp) setFieldErrors((prev) => ({ ...prev, otp: undefined }));
                      setLoginError(null);
                    }}
                    placeholder="000000"
                    aria-invalid={!!fieldErrors.otp}
                    className={`flex h-12 w-full rounded-lg border bg-background px-3.5 pl-10 text-center font-mono text-lg tracking-[0.4em] outline-none transition-colors ${
                      fieldErrors.otp
                        ? "border-rose-500 bg-rose-500/5 focus:border-rose-500 focus:ring-1 focus:ring-rose-500"
                        : "border-input hover:border-slate-400 focus:border-teal-500 focus:ring-1 focus:ring-teal-500"
                    }`}
                  />
                  <Mail className="absolute left-3 top-4 size-4 text-muted-foreground pointer-events-none" />
                </div>
                <p className="text-[11px] text-muted-foreground">
                  Check your inbox (and spam folder) for an email from Matsya. Code expires in 10 minutes; up to 5 attempts allowed.
                </p>
              </div>
              {loginError && (
                <div role="alert" className="flex items-start gap-2.5 rounded-lg border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-400">
                  <AlertCircle className="size-4 shrink-0 mt-0.5" />
                  <span>{loginError}</span>
                </div>
              )}
              <button type="submit" disabled={isSubmitting} className="auth-submit">
                {isSubmitting ? (
                  <>
                    <Loader2 className="size-4 animate-spin" />
                    <span>Verifying...</span>
                  </>
                ) : (
                  <>
                    <span>Verify email</span>
                    <ArrowRight className="size-4" />
                  </>
                )}
              </button>
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
                <button
                  type="button"
                  disabled={resendCountdown > 0 || resendingOtp}
                  onClick={() => void handleResendOtp()}
                  className="font-semibold text-teal-600 dark:text-teal-400 underline-offset-2 hover:underline disabled:opacity-50 disabled:no-underline"
                >
                  {resendingOtp
                    ? "Sending..."
                    : resendCountdown > 0
                      ? `Resend code in ${resendCountdown}s`
                      : "Resend code"}
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setMode("signin");
                    setVerifyNotice(null);
                    setFieldErrors({});
                    clearErrors();
                  }}
                  className="underline hover:text-foreground"
                >
                  Back to sign in
                </button>
              </div>
            </form>
          ) : mode === "reset" ? (
            <form onSubmit={submitReset} className="mt-6 space-y-4" noValidate>
              {resetStep === "request" ? (
                <div className="space-y-1.5">
                  <p className="text-xs text-muted-foreground">
                    Password reset works by email. Enter the email on your account.
                  </p>
                  <label htmlFor="reset-contact" className="text-xs font-semibold text-foreground">
                    {t("auth.email")}
                  </label>
                  <input
                    id="reset-contact"
                    type="email"
                    autoComplete="email"
                    value={form.email}
                    onChange={set("email")}
                    placeholder="e.g. fisher@example.com"
                    aria-invalid={!!fieldErrors.email}
                    className="flex h-11 w-full rounded-lg border border-input bg-background px-3.5 text-sm outline-none focus:border-teal-500 focus:ring-1 focus:ring-teal-500"
                  />
                  {fieldErrors.email && (
                    <p role="alert" className="text-xs text-rose-400">
                      {fieldErrors.email}
                    </p>
                  )}
                </div>
              ) : (
                <>
                  <div className="space-y-1.5">
                    <label htmlFor="reset-token" className="text-xs font-semibold text-foreground">
                      Reset code
                    </label>
                    <input
                      id="reset-token"
                      value={form.resetToken}
                      onChange={set("resetToken")}
                      placeholder="Paste single-use reset code"
                      className="flex h-11 w-full rounded-lg border border-input bg-background px-3.5 text-sm outline-none focus:border-teal-500 focus:ring-1 focus:ring-teal-500"
                    />
                  </div>
                  <div className="space-y-1.5">
                    <label htmlFor="reset-password" className="text-xs font-semibold text-foreground">
                      New password
                    </label>
                    <input
                      id="reset-password"
                      type="password"
                      value={form.password}
                      onChange={set("password")}
                      placeholder="At least 6 characters"
                      aria-invalid={!!fieldErrors.password}
                      className="flex h-11 w-full rounded-lg border border-input bg-background px-3.5 text-sm outline-none focus:border-teal-500 focus:ring-1 focus:ring-teal-500"
                    />
                    {fieldErrors.password && (
                      <p role="alert" className="text-xs text-rose-400">
                        {fieldErrors.password}
                      </p>
                    )}
                  </div>
                </>
              )}
              {loginError && (
                <div role="alert" className="flex items-start gap-2.5 rounded-lg border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-400">
                  <AlertCircle className="size-4 shrink-0 mt-0.5" />
                  <span>{loginError}</span>
                </div>
              )}
              <button type="submit" disabled={isSubmitting} className="auth-submit">
                {isSubmitting ? "Processing..." : resetStep === "request" ? "Send Reset Code" : "Update Password"}
              </button>
              <div className="flex justify-between text-xs text-muted-foreground">
                <button
                  type="button"
                  onClick={() => {
                    setResetStep(resetStep === "request" ? "confirm" : "request");
                    setLoginError(null);
                  }}
                  className="underline hover:text-foreground"
                >
                  {resetStep === "request" ? "Already have a reset code?" : "Request a new code"}
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setMode("signin");
                    clearErrors();
                  }}
                  className="underline hover:text-foreground"
                >
                  Back to sign in
                </button>
              </div>
            </form>
          ) : (
          <>

          <div
            className="auth-mode-switch"
            role="group"
            aria-label="Account access"
          >
            <button
              type="button"
              aria-pressed={mode === "signin"}
              onClick={() => {
                setMode("signin");
                setFieldErrors({});
                clearErrors();
              }}
            >
              {t("cta.signIn")}
            </button>
            <button
              type="button"
              aria-pressed={mode === "register"}
              onClick={() => {
                setMode("register");
                setFieldErrors({});
                clearErrors();
              }}
            >
              {t("cta.register")}
            </button>
          </div>

          {import.meta.env.VITE_GOOGLE_CLIENT_ID && (
            <div className="my-5">
              <GoogleSignInButton
                onSuccess={submitGoogle}
                onError={setGoogleError}
                disabled={isSubmitting}
              />
              {/* Google sign-in error — shown near the Google button */}
              {googleError && (
                <div
                  role="alert"
                  className="mt-3 flex items-start gap-2.5 rounded-lg border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-400 animate-in fade-in"
                >
                  <AlertCircle className="size-4 shrink-0 mt-0.5" />
                  <span>{googleError}</span>
                </div>
              )}
              <p className="mt-4 text-center text-xs text-muted-foreground">
                or continue with email or mobile
              </p>
            </div>
          )}

          <form onSubmit={submit} className="mt-6 space-y-4" noValidate>
            {mode === "register" && (
              <div className="space-y-1.5">
                <label
                  htmlFor="name"
                  className="text-xs font-semibold text-foreground flex items-center justify-between"
                >
                  <span>{t("auth.name")}</span>
                  {fieldErrors.name && (
                    <span className="text-[11px] font-normal text-rose-500 flex items-center gap-1">
                      <AlertCircle className="size-3" />
                      {fieldErrors.name}
                    </span>
                  )}
                </label>
                <div className="relative">
                  <input
                    id="name"
                    value={form.name}
                    onChange={set("name")}
                    autoComplete="name"
                    placeholder="e.g. Master Captain Ramesh Kumar"
                    aria-invalid={!!fieldErrors.name}
                    className={`flex h-11 w-full rounded-lg border bg-background px-3.5 pl-10 text-sm outline-none transition-colors ${
                      fieldErrors.name
                        ? "border-rose-500 bg-rose-500/5 focus:border-rose-500 focus:ring-1 focus:ring-rose-500"
                        : "border-input hover:border-slate-400 focus:border-teal-500 focus:ring-1 focus:ring-teal-500"
                    }`}
                  />
                  <User className="absolute left-3 top-3.5 size-4 text-muted-foreground pointer-events-none" />
                </div>
              </div>
            )}

            {(mode === "register" || signInMethod === "email") && (
              <div className="space-y-1.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <label
                    htmlFor="email"
                    className="text-xs font-semibold text-foreground"
                  >
                    {t("auth.email")}
                  </label>
                  {mode === "signin" && (
                    <button
                      type="button"
                      onClick={() => {
                        setSignInMethod("phone");
                        setFieldErrors({});
                        clearErrors();
                      }}
                      className="text-[11px] font-medium text-teal-600 dark:text-teal-400 underline-offset-2 hover:underline"
                    >
                      Sign in with mobile number
                    </button>
                  )}
                </div>
                {fieldErrors.email && (
                  <p role="alert" className="text-[11px] font-normal text-rose-500 flex items-center gap-1">
                    <AlertCircle className="size-3 shrink-0" />
                    <span>{fieldErrors.email}</span>
                  </p>
                )}
                <div className="relative">
                  <input
                    id="email"
                    type="email"
                    value={form.email}
                    onChange={set("email")}
                    inputMode="email"
                    autoComplete={mode === "signin" ? "username" : "email"}
                    required
                    placeholder="e.g. fisher@example.com"
                    aria-invalid={!!fieldErrors.email}
                    className={`flex h-11 w-full rounded-lg border bg-background px-3.5 pl-10 text-sm outline-none transition-colors ${
                      fieldErrors.email
                        ? "border-rose-500 bg-rose-500/5 focus:border-rose-500 focus:ring-1 focus:ring-rose-500"
                        : "border-input hover:border-slate-400 focus:border-teal-500 focus:ring-1 focus:ring-teal-500"
                    }`}
                  />
                  <Mail className="absolute left-3 top-3.5 size-4 text-muted-foreground pointer-events-none" />
                </div>
              </div>
            )}

            {(mode === "register" || signInMethod === "phone") && (
              <div className="space-y-1.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <label
                    htmlFor="phone"
                    className="text-xs font-semibold text-foreground"
                  >
                    {t("auth.mobile")}
                  </label>
                  {mode === "signin" && (
                    <button
                      type="button"
                      onClick={() => {
                        setSignInMethod("email");
                        setFieldErrors({});
                        clearErrors();
                      }}
                      className="text-[11px] font-medium text-teal-600 dark:text-teal-400 underline-offset-2 hover:underline"
                    >
                      Sign in with email
                    </button>
                  )}
                </div>
                {fieldErrors.phone && (
                  <p role="alert" className="text-[11px] font-normal text-rose-500 flex items-center gap-1">
                    <AlertCircle className="size-3 shrink-0" />
                    <span>{fieldErrors.phone}</span>
                  </p>
                )}
                <div className="relative">
                  <input
                    id="phone"
                    type="tel"
                    value={form.phone}
                    onChange={set("phone")}
                    inputMode="tel"
                    autoComplete="tel"
                    required
                    placeholder="+91 98765 43210"
                    aria-invalid={!!fieldErrors.phone}
                    aria-describedby={mode === "register" ? "phone-consent" : undefined}
                    className={`flex h-11 w-full rounded-lg border bg-background px-3.5 pl-10 text-sm outline-none transition-colors ${
                      fieldErrors.phone
                        ? "border-rose-500 bg-rose-500/5 focus:border-rose-500 focus:ring-1 focus:ring-rose-500"
                        : "border-input hover:border-slate-400 focus:border-teal-500 focus:ring-1 focus:ring-teal-500"
                    }`}
                  />
                  <Phone className="absolute left-3 top-3.5 size-4 text-muted-foreground pointer-events-none" />
                </div>
                {mode === "register" && (
                  <p id="phone-consent" className="text-[11px] leading-relaxed text-muted-foreground">
                    {PHONE_CONSENT_TEXT}
                  </p>
                )}
              </div>
            )}

            <div className="space-y-1.5">
              <label
                htmlFor="password"
                className="text-xs font-semibold text-foreground flex items-center justify-between"
              >
                <span>{t("auth.password")}</span>
                {fieldErrors.password && (
                  <span className="text-[11px] font-normal text-rose-500 flex items-center gap-1">
                    <AlertCircle className="size-3" />
                    {fieldErrors.password}
                  </span>
                )}
              </label>
              <div className="relative">
                <input
                  id="password"
                  type={showPassword ? "text" : "password"}
                  value={form.password}
                  onChange={set("password")}
                  autoComplete={
                    mode === "signin" ? "current-password" : "new-password"
                  }
                  required
                  placeholder="••••••••"
                  aria-invalid={!!fieldErrors.password}
                  className={`flex h-11 w-full rounded-lg border bg-background px-3.5 pl-10 text-sm outline-none transition-colors ${
                    fieldErrors.password
                      ? "border-rose-500 bg-rose-500/5 focus:border-rose-500 focus:ring-1 focus:ring-rose-500"
                      : "border-input hover:border-slate-400 focus:border-teal-500 focus:ring-1 focus:ring-teal-500"
                  }`}
                />
                <Lock className="absolute left-3 top-3.5 size-4 text-muted-foreground pointer-events-none" />
                <button
                  type="button"
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  onClick={() => setShowPassword((value) => !value)}
                  className="absolute right-0 top-0 grid size-11 place-items-center text-muted-foreground hover:text-foreground"
                >
                  {showPassword ? (
                    <EyeOff className="size-4" />
                  ) : (
                    <Eye className="size-4" />
                  )}
                </button>
              </div>
            </div>

            {mode === "register" && (
              <div className="space-y-1.5">
                <label
                  htmlFor="confirm"
                  className="text-xs font-semibold text-foreground flex items-center justify-between"
                >
                  <span>{t("auth.confirm")}</span>
                  {fieldErrors.confirm && (
                    <span className="text-[11px] font-normal text-rose-500 flex items-center gap-1">
                      <AlertCircle className="size-3" />
                      {fieldErrors.confirm}
                    </span>
                  )}
                </label>
                <div className="relative">
                  <input
                    id="confirm"
                    type="password"
                    value={form.confirm}
                    onChange={set("confirm")}
                    autoComplete="new-password"
                    required
                    placeholder="••••••••"
                    aria-invalid={!!fieldErrors.confirm}
                    className={`flex h-11 w-full rounded-lg border bg-background px-3.5 pl-10 pr-11 text-sm outline-none transition-colors ${
                      fieldErrors.confirm
                        ? "border-rose-500 bg-rose-500/5 focus:border-rose-500 focus:ring-1 focus:ring-rose-500"
                        : "border-input hover:border-slate-400 focus:border-teal-500 focus:ring-1 focus:ring-teal-500"
                    }`}
                  />
                  <Lock className="absolute left-3 top-3.5 size-4 text-muted-foreground pointer-events-none" />
                </div>
              </div>
            )}

            {/* Email/Mobile login error — shown near the form fields, above Remember me */}
            {loginError && (
              <div
                role="alert"
                className="flex items-start gap-2.5 rounded-lg border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-400 animate-in fade-in"
              >
                <AlertCircle className="size-4 shrink-0 mt-0.5" />
                <span>{loginError}</span>
              </div>
            )}

            <div className="flex items-center justify-between gap-3 text-xs">
              <label className="flex cursor-pointer items-center gap-2">
                <input
                  type="checkbox"
                  checked={remember}
                  onChange={(event) => setRemember(event.target.checked)}
                />
                Remember me
              </label>
              <button
                type="button"
                onClick={() => {
                  setMode("reset");
                  setResetStep("request");
                  setFieldErrors({});
                  clearErrors();
                }}
                className="text-teal-600 dark:text-teal-400 underline-offset-2 hover:underline"
              >
                Forgot password?
              </button>
            </div>

            <button
              type="submit"
              disabled={isSubmitting}
              className="auth-submit"
            >
              {isSubmitting ? (
                <>
                  <Loader2 className="size-4 animate-spin" />
                  <span>
                    {submitStage === "starting"
                      ? "Server is starting up — almost ready..."
                      : submitStage === "waking"
                        ? "Waking up server, almost ready..."
                        : mode === "register"
                          ? "Creating account..."
                          : "Signing in..."}
                  </span>
                </>
              ) : (
                <>
                  <span>
                    {mode === "signin" ? t("cta.signIn") : t("cta.register")}
                  </span>
                  <ArrowRight className="size-4" />
                </>
              )}
            </button>
          </form>

          <p className="mt-5 text-center text-xs text-muted-foreground">
            {mode === "signin" ? t("auth.noAccount") : t("auth.haveAccount")}{" "}
            <button
              type="button"
              className="font-bold text-teal-500 dark:text-teal-400 underline-offset-2 hover:underline"
              onClick={() => {
                setMode(mode === "signin" ? "register" : "signin");
                setFieldErrors({});
                clearErrors();
              }}
            >
              {mode === "signin" ? t("cta.register") : t("cta.signIn")}
            </button>
          </p>
          </>
          )}

          <div className="mt-8 border-t border-border pt-4 text-center text-[11px] text-muted-foreground">
            <p className="flex items-center justify-center gap-1.5">
              <ShieldCheck className="size-3.5" />
              {t("auth.subtitle")}
            </p>
            <div className="mt-2 flex justify-center gap-4 text-slate-400">
              <Link to="/privacy" className="hover:text-foreground">
                Privacy Policy
              </Link>
              <span>·</span>
              <Link to="/terms" className="hover:text-foreground">
                Terms of Service
              </Link>
            </div>
          </div>
        </div>
      </section>
      <aside className="auth-ocean-panel">
        <img src="/hero-ocean-surface.webp" alt="" width={1920} height={1080} />
        <div className="auth-ocean-top">
          <OrcaLogo className="size-9" />
          <span>{getLocalizedAppName(lang)}</span>
        </div>
        <div className="auth-ocean-copy">
          <span>{(authOceanCopy[lang] ?? authOceanCopy.en).eyebrow}</span>
          <h2>{(authOceanCopy[lang] ?? authOceanCopy.en).headline}</h2>
          <p>{t("land.f4d")}</p>
          <div className="auth-ocean-tags">
            <span>{t("nav.assistant")}</span>
            <span>{t("nav.map")}</span>
            <span>{t("land.languages")}</span>
          </div>
        </div>
      </aside>
    </div>
  );
}
