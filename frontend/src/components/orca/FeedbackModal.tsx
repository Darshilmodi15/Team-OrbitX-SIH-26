import { useEffect, useId, useRef, useState } from "react";
import { CheckCircle2, Loader2, MessageSquarePlus, Star, X } from "lucide-react";
import { feedbackCopy, OPEN_FEEDBACK_EVENT } from "@/lib/orca/feedback-copy";
import { useI18n } from "@/lib/orca/i18n";
import { useSession } from "@/lib/orca/session";
import { submitFeedback } from "@/services/api";
import { cn } from "@/lib/utils";

interface FeedbackModalProps {
  defaultOpen?: boolean;
}

export function FeedbackModal({ defaultOpen = false }: FeedbackModalProps) {
  const { lang } = useI18n();
  const { user } = useSession();
  const copy = feedbackCopy[lang] ?? feedbackCopy.en;

  const [open, setOpen] = useState(defaultOpen);
  const [rating, setRating] = useState<number>(0);
  const [message, setMessage] = useState("");
  const [contact, setContact] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitted, setSubmitted] = useState(false);

  const titleId = useId();
  const messageInputRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    const handleOpen = () => {
      setOpen(true);
      setSubmitted(false);
      setError(null);
      setContact((prev) => prev || user?.email || user?.mobileNumber || "");
    };
    window.addEventListener(OPEN_FEEDBACK_EVENT, handleOpen);
    return () => window.removeEventListener(OPEN_FEEDBACK_EVENT, handleOpen);
  }, [user?.email, user?.mobileNumber]);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(false);
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [open]);

  if (!open) return null;

  function resetForm() {
    setRating(0);
    setMessage("");
    setError(null);
    setSubmitted(false);
  }

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    const trimmed = message.trim();
    if (rating < 1 || rating > 5 || trimmed.length < 3) {
      setError(copy.validationError);
      return;
    }

    setSubmitting(true);
    setError(null);
    try {
      await submitFeedback({
        rating,
        message: trimmed,
        contact: contact.trim() || undefined,
        page_path: typeof window !== "undefined" ? window.location.pathname : undefined,
        language: lang,
      });
      setSubmitted(true);
      setMessage("");
      setRating(0);
    } catch (err) {
      setError(err instanceof Error && err.message ? err.message : copy.submitError);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/55 p-4 backdrop-blur-xs"
      onClick={(event) => {
        if (event.target === event.currentTarget) setOpen(false);
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        className="w-full max-w-md rounded-2xl border border-border bg-card p-5 text-card-foreground shadow-2xl"
      >
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="flex size-9 shrink-0 items-center justify-center rounded-lg border border-teal-500/30 bg-teal-500/10 text-teal-600 dark:text-teal-300">
              <MessageSquarePlus className="size-4" aria-hidden />
            </div>
            <div>
              <h2 id={titleId} className="text-base font-semibold text-foreground">
                {copy.title}
              </h2>
              <p className="text-xs text-muted-foreground">{copy.subtitle}</p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setOpen(false)}
            aria-label={copy.close}
            className="inline-flex size-8 shrink-0 cursor-pointer items-center justify-center rounded-md text-muted-foreground transition hover:bg-muted hover:text-foreground"
          >
            <X className="size-4" aria-hidden />
          </button>
        </div>

        {submitted ? (
          <div className="mt-5 space-y-4 text-center">
            <div className="mx-auto flex size-12 items-center justify-center rounded-full border border-teal-500/40 bg-teal-500/15 text-teal-600 dark:text-teal-300">
              <CheckCircle2 className="size-6" aria-hidden />
            </div>
            <div>
              <h3 className="text-base font-semibold text-foreground">{copy.successTitle}</h3>
              <p className="mt-1 text-sm text-muted-foreground">{copy.successBody}</p>
            </div>
            <div className="flex flex-wrap justify-center gap-2 pt-1">
              <button
                type="button"
                onClick={resetForm}
                className="min-h-10 cursor-pointer rounded-md border border-border bg-background px-4 text-xs font-semibold text-foreground transition hover:bg-muted"
              >
                {copy.sendAnother}
              </button>
              <button
                type="button"
                onClick={() => setOpen(false)}
                className="min-h-10 cursor-pointer rounded-md bg-secondary px-4 text-xs font-semibold text-secondary-foreground transition hover:brightness-110"
              >
                {copy.close}
              </button>
            </div>
          </div>
        ) : (
          <form onSubmit={(e) => void handleSubmit(e)} className="mt-4 space-y-4" noValidate>
            <div>
              <span className="block text-xs font-semibold text-foreground">{copy.ratingLabel}</span>
              <div
                role="radiogroup"
                aria-label={copy.ratingLabel}
                className="mt-2 flex items-center gap-1.5"
              >
                {[1, 2, 3, 4, 5].map((value) => {
                  const selected = rating >= value;
                  const exact = rating === value;
                  return (
                    <button
                      key={value}
                      type="button"
                      role="radio"
                      aria-checked={exact}
                      aria-label={copy.ratingNames[value - 1]}
                      onClick={() => {
                        setRating(value);
                        setError(null);
                      }}
                      className={cn(
                        "inline-flex size-10 cursor-pointer items-center justify-center rounded-lg border transition",
                        selected
                          ? "border-amber-500/60 bg-amber-500/15 text-amber-500"
                          : "border-border bg-background text-muted-foreground hover:bg-muted hover:text-foreground",
                      )}
                    >
                      <Star
                        className={cn("size-5", selected ? "fill-amber-400 text-amber-500" : "")}
                        aria-hidden
                      />
                    </button>
                  );
                })}
                {rating > 0 && (
                  <span className="ml-2 text-xs font-medium text-muted-foreground">
                    {copy.ratingNames[rating - 1]}
                  </span>
                )}
              </div>
            </div>

            <div>
              <label htmlFor="matsya-feedback-message" className="block text-xs font-semibold text-foreground">
                {copy.messageLabel}
              </label>
              <textarea
                ref={messageInputRef}
                id="matsya-feedback-message"
                rows={4}
                maxLength={2000}
                value={message}
                onChange={(event) => {
                  setMessage(event.target.value);
                  setError(null);
                }}
                placeholder={copy.messagePlaceholder}
                className="mt-1.5 w-full rounded-lg border border-border bg-background px-3 py-2 text-sm text-foreground placeholder:text-muted-foreground focus:border-teal-500 focus:outline-none"
              />
              <div className="mt-1 flex justify-end text-[11px] text-muted-foreground">
                {message.length}/2000
              </div>
            </div>

            <div>
              <label htmlFor="matsya-feedback-contact" className="block text-xs font-semibold text-foreground">
                {copy.contactLabel}
              </label>
              <input
                id="matsya-feedback-contact"
                type="text"
                maxLength={255}
                value={contact}
                onChange={(event) => setContact(event.target.value)}
                placeholder={copy.contactPlaceholder}
                className="mt-1.5 min-h-10 w-full rounded-lg border border-border bg-background px-3 py-2 text-sm text-foreground placeholder:text-muted-foreground focus:border-teal-500 focus:outline-none"
              />
            </div>

            {error && (
              <p role="alert" className="rounded-md border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-600 dark:text-rose-300">
                {error}
              </p>
            )}

            <div className="flex items-center justify-end gap-2 pt-1">
              <button
                type="button"
                onClick={() => setOpen(false)}
                disabled={submitting}
                className="min-h-10 cursor-pointer rounded-md border border-border bg-background px-3.5 text-xs font-semibold text-foreground transition hover:bg-muted disabled:opacity-50"
              >
                {copy.cancel}
              </button>
              <button
                type="submit"
                disabled={submitting}
                className="inline-flex min-h-10 cursor-pointer items-center gap-2 rounded-md bg-secondary px-4 text-xs font-semibold text-secondary-foreground transition hover:brightness-110 disabled:opacity-50"
              >
                {submitting && <Loader2 className="size-3.5 animate-spin" aria-hidden />}
                <span>{submitting ? copy.submitting : copy.submit}</span>
              </button>
            </div>
          </form>
        )}
      </div>
    </div>
  );
}
