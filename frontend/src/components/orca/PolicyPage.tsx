import { Link } from "react-router-dom";
import { AlertTriangle, ArrowLeft } from "lucide-react";
import { useI18n } from "@/lib/orca/i18n";
import { AppearanceMenu } from "./AppearanceMenu";
import { ThemeToggle } from "./ThemeToggle";
import { policyCopy } from "@/lib/orca/policy-copy";
import { faqCopy } from "@/lib/orca/faq-copy";
import { LanguageMenu } from "./LanguageMenu";
import { MatsyaWordmark } from "./Logo";
import { Footer } from "../Footer";
import { SEO } from "../SEO";
import { SUPPORT_EMAIL } from "@/lib/brand";

function renderSupportLinks(text: string) {
  if (!text.includes(SUPPORT_EMAIL)) return text;
  const parts = text.split(SUPPORT_EMAIL);
  return parts.flatMap((part, idx) =>
    idx < parts.length - 1
      ? [
          part,
          <a
            key={idx}
            href={`mailto:${SUPPORT_EMAIL}`}
            className="font-medium text-secondary underline underline-offset-2 hover:brightness-110"
          >
            {SUPPORT_EMAIL}
          </a>,
        ]
      : [part],
  );
}

function renderPolicySection(text: string, index: number) {
  const colonIdx = text.indexOf(":");
  if (colonIdx > 0 && colonIdx < 90) {
    const heading = text.slice(0, colonIdx);
    const body = text.slice(colonIdx + 1).trim();
    return (
      <section
        key={index}
        className="rounded-xl border border-border bg-card p-5 shadow-xs space-y-2"
      >
        <h2 className="text-base font-semibold text-foreground">{heading}</h2>
        <p className="text-sm leading-relaxed text-muted-foreground">
          {renderSupportLinks(body)}
        </p>
      </section>
    );
  }
  return (
    <p key={index} className="text-sm leading-relaxed text-muted-foreground">
      {renderSupportLinks(text)}
    </p>
  );
}

export function PolicyPage({ kind }: { kind: "privacy" | "terms" }) {
  const { lang, t } = useI18n();
  const copy = policyCopy[lang] ?? policyCopy.en;
  const faq = faqCopy[lang] ?? faqCopy.en;
  const pageTitle = t(kind === "privacy" ? "footer.privacy" : "footer.terms");
  const otherKind = kind === "privacy" ? "terms" : "privacy";
  const otherLabel = t(otherKind === "privacy" ? "footer.privacy" : "footer.terms");

  return (
    <div className="min-h-screen bg-background text-foreground flex flex-col" lang={lang}>
      <SEO
        title={`${pageTitle} | Matsya`}
        description="Privacy Policy, Terms of Service, DPDP Act 2023 rights, and safety disclaimers for Matsya, Sagar Mitra, and ORCA."
      />
      <header className="sticky top-0 z-30 border-b border-border bg-card/95 backdrop-blur">
        <div className="orca-container flex flex-wrap items-center justify-between gap-3 py-3">
          <Link to="/">
            <MatsyaWordmark compact />
          </Link>
          <div className="flex items-center gap-1.5">
            <LanguageMenu />
            <ThemeToggle />
            <AppearanceMenu />
          </div>
        </div>
      </header>
      <main className="mx-auto w-full max-w-3xl flex-1 px-5 py-8 sm:py-12">
        <Link
          to="/"
          className="inline-flex items-center gap-1.5 text-xs font-semibold text-secondary hover:underline underline-offset-2"
        >
          <ArrowLeft className="size-3.5" aria-hidden />
          {faq.backToHome}
        </Link>

        <h1 className="mt-4 text-2xl font-semibold sm:text-3xl">{pageTitle}</h1>
        <p className="mt-1 text-xs text-muted-foreground">{copy.lastUpdated}</p>

        <div
          role="note"
          className="mt-5 flex items-start gap-2.5 rounded-xl border border-amber-500/40 bg-amber-500/10 p-4 text-xs leading-relaxed text-amber-950 dark:text-amber-100"
        >
          <AlertTriangle
            className="mt-0.5 size-4 shrink-0 text-amber-600 dark:text-amber-300"
            aria-hidden
          />
          <p>{copy.draftNotice}</p>
        </div>

        <div className="mt-6 space-y-4">
          {copy[kind].map((text, i) => renderPolicySection(text, i))}
        </div>

        <div className="mt-8 flex flex-wrap items-center gap-4 border-t border-border pt-5 text-xs text-muted-foreground">
          <Link to={`/${otherKind}`} className="font-semibold text-secondary hover:underline underline-offset-2">
            {otherLabel}
          </Link>
          <span>·</span>
          <Link to="/faq" className="font-semibold text-secondary hover:underline underline-offset-2">
            {faq.navLabel}
          </Link>
          <span>·</span>
          <a
            href={`mailto:${SUPPORT_EMAIL}`}
            className="font-semibold text-secondary hover:underline underline-offset-2"
          >
            {SUPPORT_EMAIL}
          </a>
        </div>
      </main>
      <Footer />
    </div>
  );
}
