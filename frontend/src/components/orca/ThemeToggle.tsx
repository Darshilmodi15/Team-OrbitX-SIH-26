import { Moon, Sun } from "lucide-react";
import { useI18n, type LangCode } from "@/lib/orca/i18n";
import { useOptionalTheme } from "@/lib/orca/theme";
import { cn } from "@/lib/utils";

const THEME_TOGGLE_COPY: Record<LangCode, { toLight: string; toDark: string }> = {
  en: { toLight: "Switch to light mode", toDark: "Switch to dark mode" },
  hi: { toLight: "लाइट मोड पर स्विच करें", toDark: "डार्क मोड पर स्विच करें" },
  gu: { toLight: "લાઇટ મોડ પર સ્વિચ કરો", toDark: "ડાર્ક મોડ પર સ્વિચ કરો" },
  mr: { toLight: "लाइट मोडवर स्विच करा", toDark: "डार्क मोडवर स्विच करा" },
  ta: { toLight: "ஒளி பயன்முறைக்கு மாறவும்", toDark: "இருண்ட பயன்முறைக்கு மாறவும்" },
  te: { toLight: "లైట్ మోడ్‌కు మారండి", toDark: "డార్క్ మోడ్‌కు మారండి" },
  ml: { toLight: "ലൈറ്റ് മോഡിലേക്ക് മാറുക", toDark: "ഡാർക്ക് മോഡിലേക്ക് മാറുക" },
  bn: { toLight: "লাইট মোডে পরিবর্তন করুন", toDark: "ডার্ক মোডে পরিবর্তন করুন" },
  kn: { toLight: "ಲೈಟ್ ಮೋಡ್‌ಗೆ ಬದಲಾಯಿಸಿ", toDark: "ಡಾರ್ಕ್ ಮೋಡ್‌ಗೆ ಬದಲಾಯಿಸಿ" },
  or: { toLight: "ଲାଇଟ୍ ମୋଡ୍ କୁ ବଦଳାନ୍ତୁ", toDark: "ଡାର୍କ୍ ମୋଡ୍ କୁ ବଦଳାନ୍ତୁ" },
  pa: { toLight: "ਲਾਈਟ ਮੋਡ 'ਤੇ ਜਾਓ", toDark: "ਡਾਰਕ ਮੋਡ 'ਤੇ ਜਾਓ" },
};

export function ThemeToggle({ className }: { className?: string }) {
  const { lang } = useI18n();
  const themeCtx = useOptionalTheme();
  if (!themeCtx) return null;
  const { isDark, toggleTheme } = themeCtx;
  const copy = THEME_TOGGLE_COPY[lang] ?? THEME_TOGGLE_COPY.en;
  const label = isDark ? copy.toLight : copy.toDark;

  return (
    <button
      type="button"
      data-theme-toggle
      data-tour="nav-theme"
      aria-label={label}
      title={label}
      aria-pressed={isDark}
      onClick={toggleTheme}
      className={cn(
        "inline-flex size-8 sm:size-9 shrink-0 cursor-pointer items-center justify-center rounded-md text-foreground transition-colors hover:bg-muted focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
        className,
      )}
    >
      {isDark ? (
        <Sun className="size-4 sm:size-5" aria-hidden />
      ) : (
        <Moon className="size-4 sm:size-5" aria-hidden />
      )}
    </button>
  );
}
