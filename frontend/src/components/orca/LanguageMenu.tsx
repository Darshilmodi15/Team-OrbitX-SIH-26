import { Languages, Check, ChevronDown } from "lucide-react";
import { LANGUAGES, useI18n } from "@/lib/orca/i18n";
import { useState, useRef, useEffect, useId } from "react";
import { cn } from "@/lib/utils";

export function LanguageMenu() {
  const { lang, setLang, t } = useI18n();
  const active = LANGUAGES.find((l) => l.code === lang);
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const menuId = useId();

  useEffect(() => {
    function handleClick(e: PointerEvent) {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    }
    document.addEventListener("pointerdown", handleClick);
    return () => document.removeEventListener("pointerdown", handleClick);
  }, []);

  return (
    <div
      ref={ref}
      className="relative"
      onBlur={(event) => {
        if (event.relatedTarget && !event.currentTarget.contains(event.relatedTarget)) setOpen(false);
      }}
      onKeyDown={(event) => {
        if (event.key === "Escape" && open) {
          setOpen(false);
          ref.current?.querySelector<HTMLButtonElement>("[data-language-trigger]")?.focus();
        }
      }}
    >
      <button
        type="button"
        onClick={() => setOpen(!open)}
        className="inline-flex h-8 sm:h-9 cursor-pointer items-center gap-1 rounded-md px-1.5 sm:px-2 text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
        aria-label={t("lang.title")}
        data-language-trigger
        data-tour="nav-language"
        aria-expanded={open}
        aria-controls={open ? menuId : undefined}
      >
        <Languages className="size-4 sm:size-5 text-secondary" aria-hidden />
        <span className="hidden max-w-24 truncate text-sm font-medium text-foreground sm:inline">{active?.native}</span>
        <ChevronDown className="size-3.5" aria-hidden />
      </button>

      {open && (
        <div id={menuId} aria-label={t("lang.title")} className="language-panel absolute right-0 top-full z-50 mt-1 max-h-80 w-52 overflow-y-auto rounded-md border border-border bg-card py-1 text-card-foreground shadow-xl">
          {LANGUAGES.map((l) => (
            <button
              key={l.code}
              type="button"
              onClick={() => {
                setLang(l.code);
                setOpen(false);
                ref.current?.querySelector<HTMLButtonElement>("[data-language-trigger]")?.focus();
              }}
              className="flex w-full cursor-pointer items-center justify-between px-3.5 py-2.5 text-sm text-foreground transition-colors hover:bg-muted"
            >
              <span className={cn("truncate font-medium", l.code === lang ? "text-secondary font-bold" : "text-foreground")}>
                {l.native}
              </span>
              {l.code === lang && <Check className="size-4 shrink-0 text-secondary" aria-hidden />}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
