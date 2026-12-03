import { useCallback, useEffect, useRef } from "react";
import { useLocation } from "react-router-dom";
import { driver, type DriveStep, type Driver } from "driver.js";
import "driver.js/dist/driver.css";
import "./guided-tour.css";

import { useI18n } from "@/lib/orca/i18n";
import { feedbackCopy } from "@/lib/orca/feedback-copy";
import { useSession } from "@/lib/orca/session";
import {
  consumeTourReplayFlag,
  getTourCopy,
  isTourCompleted,
  markTourCompleted,
  TOUR_REPLAY_EVENT,
  type TourStepId,
} from "@/lib/orca/tour-copy";

const STEP_ORDER: TourStepId[] = [
  "nav-dashboard",
  "nav-map",
  "nav-assistant",
  "nav-alerts",
  "nav-services",
  "nav-language",
  "nav-appearance",
  "nav-faq",
  "nav-feedback",
  "nav-settings",
];

function isVisibleTourTarget(el: HTMLElement): boolean {
  if (typeof window === "undefined") return false;
  let current: HTMLElement | null = el;
  while (current) {
    const style = window.getComputedStyle(current);
    if (style.display === "none" || style.visibility === "hidden") return false;
    current = current.parentElement;
  }
  const rect = el.getBoundingClientRect();
  const isJsdom = typeof navigator !== "undefined" && /jsdom/i.test(navigator.userAgent);
  if (!isJsdom && rect.width === 0 && rect.height === 0) {
    return false;
  }
  return true;
}

function findVisibleTarget(stepId: TourStepId): HTMLElement | null {
  const selectors =
    stepId === "nav-appearance"
      ? ['[data-tour="nav-appearance"]', '[data-tour="nav-theme"]']
      : [`[data-tour="${stepId}"]`];
  for (const selector of selectors) {
    const candidates = Array.from(document.querySelectorAll<HTMLElement>(selector));
    for (const el of candidates) {
      if (isVisibleTourTarget(el)) return el;
    }
  }
  return null;
}

function hasOpenAccessibleModal(): boolean {
  if (typeof document === "undefined") return false;
  return Boolean(
    document.querySelector('[role="dialog"][aria-modal="true"], dialog[open]'),
  );
}

const AUTO_START_ROUTES = new Set(["/dashboard", "/admin", "/officer"]);

export function GuidedTour() {
  const { lang } = useI18n();
  const { user } = useSession();
  const { pathname } = useLocation();
  const driverRef = useRef<Driver | null>(null);

  const startTour = useCallback(() => {
    if (typeof document === "undefined") return;
    if (driverRef.current?.isActive()) return;
    if (hasOpenAccessibleModal()) return;

    const copy = getTourCopy(lang);
    const closeLabel = (feedbackCopy[lang] ?? feedbackCopy.en).close;
    const steps: DriveStep[] = [];
    for (const stepId of STEP_ORDER) {
      const target = findVisibleTarget(stepId);
      if (!target) continue;
      const stepCopy = copy.steps[stepId];
      steps.push({
        element: target,
        popover: {
          title: stepCopy.title,
          description: stepCopy.description,
          align: "center",
        },
      });
    }

    if (steps.length === 0) return;

    const instance = driver({
      showProgress: true,
      animate: true,
      allowClose: true,
      overlayColor: "#04161d",
      overlayOpacity: 0.68,
      stagePadding: 6,
      stageRadius: 10,
      popoverClass: "matsya-tour-popover",
      progressText: copy.progressTemplate,
      nextBtnText: copy.next,
      prevBtnText: copy.previous,
      doneBtnText: copy.done,
      closeBtnLabel: closeLabel,
      steps,
      onPopoverRender: (popover, opts) => {
        const existingSkip = popover.footerButtons.querySelector("[data-tour-skip]");
        if (existingSkip) existingSkip.remove();

        const skipButton = document.createElement("button");
        skipButton.type = "button";
        skipButton.className = "matsya-tour-skip-btn";
        skipButton.dataset.tourSkip = "true";
        skipButton.textContent = copy.skip;
        skipButton.addEventListener("click", () => {
          markTourCompleted();
          opts.driver.destroy();
        });
        popover.footerButtons.prepend(skipButton);
      },
      onDestroyed: (_element, _step, opts) => {
        if (opts.reason && opts.reason !== "api") {
          markTourCompleted();
        }
        if (driverRef.current === instance) {
          driverRef.current = null;
        }
      },
    });

    driverRef.current = instance;
    instance.drive(0);
  }, [lang]);

  useEffect(() => {
    let replayTimer: number | undefined;
    const handleReplay = () => {
      if (replayTimer !== undefined) window.clearTimeout(replayTimer);
      replayTimer = window.setTimeout(() => {
        consumeTourReplayFlag();
        startTour();
      }, 120);
    };
    window.addEventListener(TOUR_REPLAY_EVENT, handleReplay);
    return () => {
      window.removeEventListener(TOUR_REPLAY_EVENT, handleReplay);
      if (replayTimer !== undefined) window.clearTimeout(replayTimer);
    };
  }, [startTour]);

  useEffect(() => {
    if (!user) return;
    const replayRequested = consumeTourReplayFlag();
    const shouldAutoStart =
      replayRequested || (AUTO_START_ROUTES.has(pathname) && !isTourCompleted());
    if (!shouldAutoStart) return;

    const timer = window.setTimeout(() => {
      startTour();
    }, replayRequested ? 150 : 400);

    return () => {
      window.clearTimeout(timer);
    };
  }, [pathname, user, startTour]);

  useEffect(() => {
    return () => {
      if (driverRef.current?.isActive()) {
        driverRef.current.destroy();
      }
      driverRef.current = null;
    };
  }, []);

  return null;
}
