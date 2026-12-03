import { useId } from "react";
import { POWERED_BY, getLocalizedAppName } from "@/lib/brand";
import { useOptionalLang } from "@/lib/orca/i18n";

export function MatsyaLogo({
  className = "size-8",
  animated = false,
}: {
  className?: string;
  animated?: boolean;
}) {
  const uid = useId();
  const leftGradId = `${uid}-swell-left`;
  const rightGradId = `${uid}-swell-right`;
  const lang = useOptionalLang();
  const appName = getLocalizedAppName(lang);
  return (
    <svg
      viewBox="0 0 120 120"
      className={className}
      role="img"
      aria-label={appName}
      fill="none"
    >
      <defs>
        <linearGradient
          id={leftGradId}
          x1="16"
          y1="96"
          x2="66"
          y2="24"
          gradientUnits="userSpaceOnUse"
        >
          <stop
            offset="0%"
            style={{ stopColor: "var(--matsya-mark-left-start, #0B5D56)" }}
          />
          <stop
            offset="100%"
            style={{ stopColor: "var(--matsya-mark-left-end, #2FB5A3)" }}
          />
        </linearGradient>
        <linearGradient
          id={rightGradId}
          x1="56"
          y1="76"
          x2="104"
          y2="24"
          gradientUnits="userSpaceOnUse"
        >
          <stop
            offset="0%"
            style={{ stopColor: "var(--matsya-mark-right-start, #14968A)" }}
          />
          <stop
            offset="100%"
            style={{ stopColor: "var(--matsya-mark-right-end, #0EA5E9)" }}
          />
        </linearGradient>
      </defs>
      {/* Left rising ocean swell forming left peak + valley of M */}
      <path
        className={animated ? "matsya-swell-left" : undefined}
        d="M16 92 C16 62, 26 26, 40 26 C49 26, 54 44, 60 58 L51 74 C46 62, 43 48, 39 48 C34 48, 31 70, 31 92 Z"
        fill={`url(#${leftGradId})`}
      />
      {/* Right interlocking swell crest forming right peak + sweep of M */}
      <path
        className={animated ? "matsya-swell-right" : undefined}
        d="M56 78 C65 56, 73 26, 86 26 C98 26, 104 60, 104 92 L89 92 C89 69, 86 48, 81 48 C76 48, 70 67, 63 86 C61 91, 56 91, 56 78 Z"
        fill={`url(#${rightGradId})`}
      />
      {/* Calm sea horizon accent bar */}
      <rect
        className={animated ? "matsya-wave-motion" : undefined}
        x="44"
        y="96"
        width="32"
        height="5"
        rx="2.5"
        style={{ fill: "var(--matsya-mark-horizon, #2FB5A3)" }}
        opacity="0.9"
      />
    </svg>
  );
}

export function MatsyaWordmark({ compact = false }: { compact?: boolean }) {
  const lang = useOptionalLang();
  const appName = getLocalizedAppName(lang);
  return (
    <span className="flex min-w-0 items-center gap-2.5">
      <MatsyaLogo className="size-8 shrink-0" />
      <span className="flex min-w-0 flex-col leading-tight">
        <span className="truncate text-sm font-bold tracking-tight text-foreground">
          {appName}
        </span>
        {!compact && (
          <span className="truncate text-[11px] text-muted-foreground">
            {POWERED_BY}
          </span>
        )}
      </span>
    </span>
  );
}

// Backward-compatible aliases while internal paths stay stable.
export const OrcaLogo = MatsyaLogo;
export const OrcaWordmark = MatsyaWordmark;
