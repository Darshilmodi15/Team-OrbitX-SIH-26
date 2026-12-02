import React from 'react';
import { useI18n } from '@/lib/orca/i18n';
import { Link } from 'react-router-dom';
import { openCookieSettings } from '@/lib/orca/cookies';
import { faqCopy } from '@/lib/orca/faq-copy';
import { feedbackCopy, openFeedbackModal } from '@/lib/orca/feedback-copy';
import { getLocalizedAppName, POWERED_BY, SUPPORT_EMAIL } from '@/lib/brand';

interface FooterProps {
  currentLang?: string;
}

export const Footer: React.FC<FooterProps> = () => {
  const { lang, t } = useI18n();
  const appName = getLocalizedAppName(lang);
  const faqLabel = (faqCopy[lang] ?? faqCopy.en).navLabel;
  const feedbackLabel = (feedbackCopy[lang] ?? feedbackCopy.en).buttonLabel;

  return (
    <footer className="w-full px-4 py-3 bg-card/90 backdrop-blur-sm border-t border-border text-[11px] text-muted-foreground flex flex-col sm:flex-row items-center justify-between gap-2 select-none">
      <div className="flex flex-wrap items-center justify-center gap-2 text-center">
        <span className="font-semibold text-foreground">{appName}</span>
        <span className="font-mono text-[10px] text-muted-foreground">{POWERED_BY}</span>
        <span>·</span>
        <span>{t("footer.rights")}</span>
      </div>
      <div className="flex flex-wrap justify-center items-center gap-x-3 gap-y-1">
        <Link to="/faq" className="hover:text-foreground transition-colors">{faqLabel}</Link>
        <span>·</span>
        <button
          type="button"
          onClick={openFeedbackModal}
          className="hover:text-foreground transition-colors underline-offset-2 hover:underline cursor-pointer"
        >
          {feedbackLabel}
        </button>
        <span>·</span>
        <Link to="/privacy" className="hover:text-foreground transition-colors">{t("footer.privacy")}</Link>
        <span>·</span>
        <Link to="/terms" className="hover:text-foreground transition-colors">{t("footer.terms")}</Link>
        <span>·</span>
        <button
          type="button"
          onClick={openCookieSettings}
          className="hover:text-foreground transition-colors underline-offset-2 hover:underline cursor-pointer"
        >
          {t("footer.cookies")}
        </button>
        <span>·</span>
        <a
          href={`mailto:${SUPPORT_EMAIL}`}
          className="hover:text-foreground transition-colors underline-offset-2 hover:underline"
        >
          {SUPPORT_EMAIL}
        </a>

      </div>
      <div className="flex items-center gap-3 sm:ml-auto"><Link to="/emergency" className="underline">SOS</Link><a className="font-semibold text-foreground underline" href="tel:112">{t("svc.call")} 112</a><a className="font-semibold text-foreground underline" href="tel:1554">1554</a></div>
    </footer>
  );
};
