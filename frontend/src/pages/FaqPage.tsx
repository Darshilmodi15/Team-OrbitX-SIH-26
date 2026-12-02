import { Link } from "react-router-dom";
import { ArrowLeft, ChevronDown, HelpCircle, Mail, PhoneCall } from "lucide-react";
import { AppearanceMenu } from "@/components/orca/AppearanceMenu";
import { LanguageMenu } from "@/components/orca/LanguageMenu";
import { ThemeToggle } from "@/components/orca/ThemeToggle";
import { MatsyaWordmark } from "@/components/orca/Logo";
import { Footer } from "@/components/Footer";
import { SEO } from "@/components/SEO";
import { SUPPORT_EMAIL } from "@/lib/brand";
import { faqCopy } from "@/lib/orca/faq-copy";
import { useI18n } from "@/lib/orca/i18n";
import { useSession } from "@/lib/orca/session";

function renderFaqAnswer(text: string) {
  if (!text.includes(SUPPORT_EMAIL)) return text;
  const parts = text.split(SUPPORT_EMAIL);
  return parts.flatMap((part, idx) =>
    idx < parts.length - 1
      ? [
          part,
          <a
            key={idx}
            href={`mailto:${SUPPORT_EMAIL}`}
            className="font-semibold text-secondary underline underline-offset-2 hover:brightness-110"
          >
            {SUPPORT_EMAIL}
          </a>,
        ]
      : [part],
  );
}

export default function FaqPage() {
  const { lang } = useI18n();
  const { user } = useSession();
  const copy = faqCopy[lang] ?? faqCopy.en;
  const backTarget = user ? "/dashboard" : "/";
  const backLabel = user ? copy.backToDashboard : copy.backToHome;

  return (
    <div className="flex min-h-screen flex-col bg-background text-foreground" lang={lang}>
      <SEO
        title={`${copy.title} | Matsya`}
        description="Answers to common questions about Matsya, data sources, supported languages, location sharing, and SOS emergency handling."
      />
      <header className="sticky top-0 z-30 border-b border-border bg-card/95 backdrop-blur">
        <div className="orca-container flex flex-wrap items-center justify-between gap-3 py-3">
          <Link to={backTarget}>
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
          to={backTarget}
          className="inline-flex items-center gap-1.5 text-xs font-semibold text-secondary hover:underline underline-offset-2"
        >
          <ArrowLeft className="size-3.5" aria-hidden />
          {backLabel}
        </Link>

        <div className="mt-4 flex items-start gap-3">
          <div className="mt-1 flex size-10 shrink-0 items-center justify-center rounded-xl border border-teal-500/30 bg-teal-500/10 text-teal-600 dark:text-teal-300">
            <HelpCircle className="size-5" aria-hidden />
          </div>
          <div>
            <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">{copy.title}</h1>
            <p className="mt-1 text-sm text-muted-foreground">{copy.subtitle}</p>
          </div>
        </div>

        <section className="mt-8 space-y-3" aria-label={copy.title}>
          {copy.items.map((item) => (
            <details
              key={item.id}
              open
              className="group rounded-xl border border-border bg-card shadow-xs transition-colors open:border-teal-500/35"
            >
              <summary className="flex cursor-pointer list-none items-center justify-between gap-3 px-4 py-3.5 text-left text-sm font-semibold text-foreground sm:px-5 sm:py-4 sm:text-base [&::-webkit-details-marker]:hidden">
                <span>{item.question}</span>
                <ChevronDown
                  className="size-4 shrink-0 text-muted-foreground transition-transform group-open:rotate-180"
                  aria-hidden
                />
              </summary>
              <div className="border-t border-border/60 px-4 py-3.5 text-sm leading-relaxed text-muted-foreground sm:px-5 sm:py-4">
                <p>{renderFaqAnswer(item.answer)}</p>
              </div>
            </details>
          ))}
        </section>

        <section className="mt-8 rounded-xl border border-border bg-card p-5 shadow-xs space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-sm font-semibold text-foreground">{copy.stillNeedHelp}</h2>
              <p className="mt-0.5 text-xs text-muted-foreground">{SUPPORT_EMAIL}</p>
            </div>
            <a
              href={`mailto:${SUPPORT_EMAIL}`}
              className="inline-flex min-h-10 items-center gap-2 rounded-md border border-border bg-background px-3.5 text-xs font-semibold text-foreground transition hover:bg-muted"
            >
              <Mail className="size-3.5 text-secondary" aria-hidden />
              {copy.contactSupport}
            </a>
          </div>
          <div className="flex items-start gap-2 rounded-lg border border-amber-500/35 bg-amber-500/10 p-3 text-xs text-amber-950 dark:text-amber-100">
            <PhoneCall className="mt-0.5 size-4 shrink-0 text-amber-600 dark:text-amber-300" aria-hidden />
            <p>
              {copy.emergencyLine}{" "}
              <a href="tel:112" className="font-bold underline">
                112
              </a>
              {" · "}
              <a href="tel:1554" className="font-bold underline">
                1554
              </a>
            </p>
          </div>
        </section>
      </main>

      <Footer />
    </div>
  );
}
