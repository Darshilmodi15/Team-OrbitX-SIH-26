import { useEffect, useId, useRef, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import {
  ChevronDown,
  HelpCircle,
  Loader2,
  LogOut,
  Menu,
  MessageSquarePlus,
  Settings,
  User,
} from "lucide-react";

import { TextSizeControls } from "./AppearanceMenu";
import { useI18n, type LangCode } from "@/lib/orca/i18n";
import { faqCopy } from "@/lib/orca/faq-copy";
import { feedbackCopy, openFeedbackModal } from "@/lib/orca/feedback-copy";
import { useSession } from "@/lib/orca/session";
import { cn } from "@/lib/utils";

const ACCOUNT_MENU_LABEL: Record<LangCode, string> = {
  en: "Account & menu",
  hi: "खाता और मेनू",
  gu: "ખાતું અને મેનુ",
  mr: "खाते आणि मेनू",
  ta: "கணக்கு & மெனு",
  te: "ఖాతా & మెనూ",
  ml: "അക്കൗണ്ടും മെനുവും",
  bn: "অ্যাকাউন্ট ও মেনু",
  kn: "ಖಾತೆ ಮತ್ತು ಮೆನು",
  or: "ଖାତା ଓ ମେନୁ",
  pa: "ਖਾਤਾ ਅਤੇ ਮੀਨੂ",
};

function getUserInitials(name?: string | null, email?: string | null): string {
  const source = (name || "").trim();
  if (source) {
    const parts = source.split(/\s+/).filter(Boolean);
    if (parts.length >= 2) {
      return `${parts[0]![0] ?? ""}${parts[parts.length - 1]![0] ?? ""}`.toUpperCase();
    }
    return source.slice(0, 2).toUpperCase();
  }
  const mail = (email || "").trim();
  if (mail) return mail.slice(0, 2).toUpperCase();
  return "";
}

export function AccountMenu() {
  const { lang, t } = useI18n();
  const { user, signOut } = useSession();
  const { pathname } = useLocation();
  const [open, setOpen] = useState(false);
  const [signingOut, setSigningOut] = useState(false);

  const containerRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const panelId = useId();

  const triggerLabel = ACCOUNT_MENU_LABEL[lang] ?? ACCOUNT_MENU_LABEL.en;
  const faqLabel = (faqCopy[lang] ?? faqCopy.en).navLabel;
  const feedbackLabel = (feedbackCopy[lang] ?? feedbackCopy.en).buttonLabel;
  const initials = getUserInitials(user?.name, user?.email);
  const displayName = user?.name || user?.contact || "";
  const subLabel = user?.email || user?.mobileNumber || "";
  const roleLabel =
    user?.role === "admin"
      ? t("ops.admin")
      : user?.role === "government"
        ? t("ops.officer")
        : null;

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: PointerEvent) => {
      if (containerRef.current && !containerRef.current.contains(event.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("pointerdown", onPointerDown);
    return () => document.removeEventListener("pointerdown", onPointerDown);
  }, [open]);

  const handleClose = () => setOpen(false);

  const handleFeedback = () => {
    setOpen(false);
    openFeedbackModal();
  };

  const handleSignOut = () => {
    if (typeof signOut !== "function") return;
    setSigningOut(true);
    void signOut("/").finally(() => {
      setSigningOut(false);
      setOpen(false);
    });
  };

  const isMenuRouteActive = pathname === "/settings" || pathname === "/faq";

  return (
    <div
      ref={containerRef}
      className="relative shrink-0"
      onBlur={(event) => {
        if (event.relatedTarget && !event.currentTarget.contains(event.relatedTarget)) {
          setOpen(false);
        }
      }}
      onKeyDown={(event) => {
        if (event.key === "Escape" && open) {
          setOpen(false);
          triggerRef.current?.focus();
        }
      }}
    >
      <button
        ref={triggerRef}
        type="button"
        data-account-menu-trigger
        data-tour="nav-settings"
        aria-label={triggerLabel}
        title={triggerLabel}
        aria-expanded={open}
        aria-controls={open ? panelId : undefined}
        onClick={() => setOpen((v) => !v)}
        className={cn(
          "inline-flex h-8 sm:h-9 cursor-pointer items-center gap-1.5 rounded-full border px-1.5 sm:pr-2 transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
          open || isMenuRouteActive
            ? "border-teal-500/45 bg-teal-500/12 text-teal-700 dark:text-teal-300"
            : "border-border/80 bg-background/70 text-foreground hover:bg-muted",
        )}
      >
        <span
          className={cn(
            "inline-flex size-6 items-center justify-center rounded-full text-[11px] font-bold tracking-tight",
            user
              ? "bg-teal-600/15 text-teal-700 dark:bg-teal-400/20 dark:text-teal-300"
              : "bg-muted text-muted-foreground",
          )}
          aria-hidden
        >
          {initials ? (
            initials
          ) : user ? (
            <User className="size-3.5" />
          ) : (
            <Menu className="size-3.5" />
          )}
        </span>
        <ChevronDown
          className={cn(
            "size-3.5 text-muted-foreground transition-transform duration-150",
            open && "rotate-180",
          )}
          aria-hidden
        />
      </button>

      {open && (
        <section
          id={panelId}
          data-testid="account-menu-panel"
          aria-label={triggerLabel}
          className="account-panel absolute right-0 top-full z-50 mt-2 max-h-[80dvh] w-72 max-w-[calc(100vw-2rem)] overflow-y-auto rounded-xl border border-border bg-card text-card-foreground shadow-xl"
        >
          {user && (
            <div className="border-b border-border px-4 py-3">
              <div className="flex items-center justify-between gap-2">
                <p className="truncate text-sm font-semibold text-foreground">
                  {displayName || subLabel}
                </p>
                {roleLabel && (
                  <span className="shrink-0 rounded-full border border-teal-500/30 bg-teal-500/10 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-teal-700 dark:text-teal-300">
                    {roleLabel}
                  </span>
                )}
              </div>
              {subLabel && displayName && subLabel !== displayName && (
                <p className="mt-0.5 truncate text-xs text-muted-foreground">
                  {subLabel}
                </p>
              )}
            </div>
          )}

          {/* Inline Text Size Control */}
          <div className="border-b border-border px-4 py-3">
            <TextSizeControls compact />
          </div>

          {/* Utility Links */}
          <div className="p-1.5">
            <Link
              to="/settings"
              onClick={handleClose}
              aria-current={pathname === "/settings" ? "page" : undefined}
              className={cn(
                "flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm font-medium transition-colors",
                pathname === "/settings"
                  ? "bg-teal-500/12 text-teal-700 dark:text-teal-300 font-semibold"
                  : "text-foreground hover:bg-muted",
              )}
            >
              <Settings className="size-4 text-muted-foreground" aria-hidden />
              <span>{t("nav.settings")}</span>
            </Link>

            <Link
              to="/faq"
              onClick={handleClose}
              aria-current={pathname === "/faq" ? "page" : undefined}
              className={cn(
                "flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm font-medium transition-colors",
                pathname === "/faq"
                  ? "bg-teal-500/12 text-teal-700 dark:text-teal-300 font-semibold"
                  : "text-foreground hover:bg-muted",
              )}
            >
              <HelpCircle className="size-4 text-muted-foreground" aria-hidden />
              <span>{faqLabel}</span>
            </Link>

            <button
              type="button"
              onClick={handleFeedback}
              className="flex w-full cursor-pointer items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-sm font-medium text-foreground transition-colors hover:bg-muted"
            >
              <MessageSquarePlus className="size-4 text-muted-foreground" aria-hidden />
              <span>{feedbackLabel}</span>
            </button>
          </div>

          {user && (
            <div className="border-t border-border p-1.5">
              <button
                type="button"
                disabled={signingOut}
                onClick={handleSignOut}
                className="flex w-full cursor-pointer items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-sm font-medium text-rose-600 transition-colors hover:bg-rose-500/10 disabled:opacity-50 dark:text-rose-400"
              >
                {signingOut ? (
                  <Loader2 className="size-4 animate-spin" aria-hidden />
                ) : (
                  <LogOut className="size-4" aria-hidden />
                )}
                <span>{t("cta.signOut")}</span>
              </button>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
