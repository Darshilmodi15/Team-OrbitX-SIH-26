import { expect, test, type Page } from "@playwright/test";

const VIEWPORTS = [
  { width: 360, height: 800, label: "360px (Android compact)" },
  { width: 390, height: 844, label: "390px (iPhone / Android)" },
  { width: 412, height: 915, label: "412px (Pixel / Android Chrome)" },
] as const;

const MOCK_USER = {
  id: "u-mobile-1",
  name: "Captain Ramesh Koli",
  email: "fisher@matsya.app",
  mobile_number: "9876543210",
  preferred_language: "en",
  role: "USER",
  vessel_class: "motorized_gillnetter",
  location_permission_status: "granted",
  location_sharing_enabled: true,
  created_at: "2026-11-01T00:00:00Z",
  last_login: "2026-11-29T10:00:00Z",
};

const MOCK_LOCATION = {
  lat: 18.922,
  lon: 72.8347,
  is_coastal_supported: true,
  distance_to_coast_km: 1.4,
  coastal_region: "Maharashtra",
};

const MOCK_DEMO_SCENARIOS = {
  mumbai: { name: "Mumbai Port & Sassoon Dock", lat: 18.922, lon: 72.8347 },
  surat: { name: "Surat / Hazira", lat: 21.1, lon: 72.7 },
  veraval: { name: "Veraval Port", lat: 20.9, lon: 70.37 },
};

const MOCK_SNAPSHOT = {
  snapshot_id: "snap-mobile-test-01",
  location: { name: "Mumbai Port & Sassoon Dock", lat: 18.922, lon: 72.8347 },
  request: { requested_date: "2026-11-29", requested_time: "2026-11-29T10:00:00Z" },
  weather: {
    wave_height_m: 1.2,
    wave_period_s: 7.5,
    wave_direction_deg: 240,
    wind_speed_kmh: 18,
    wind_direction_deg: 235,
    swell_height_m: 0.8,
    swell_period_s: 9,
    swell_direction_deg: 225,
    current_speed: 1.1,
    current_direction: 160,
    weather_code: 2,
    wind_wave_height_m: 0.6,
    wind_wave_period_s: 4.5,
    wind_wave_direction_deg: 235,
  },
  ocean: { sst_c: 28.4, chlorophyll: null },
  pfz: { availability: "unavailable", advisory_id: null, issued_at: null, valid_until: null, source: null, zones: [] },
  tide: { availability: "unavailable", high_tide: null, low_tide: null },
  boundary: {
    availability: "available",
    eez: { name: "Indian EEZ", inside: true },
    nearest_boundary_distance: 142.5,
    warnings: [],
    geometry: null,
    provenance: {},
  },
  hazards: [],
  risk: { level: "low", reasons: ["Wave height 1.2 m within safe band."] },
  provenance: {
    provider: ["Matsya Illustrative Dataset [SIMULATION]"],
    source: ["Matsya Illustrative Dataset [SIMULATION]"],
    issued_at: "2026-11-29T00:00:00Z",
    forecast_valid_at: "2026-11-29T10:00:00Z",
    retrieved_at: "2026-11-29T10:00:00Z",
    grid_lat: 18.92,
    grid_lon: 72.83,
    cache_status: "cached",
    data_age_seconds: 10,
    fallback_used: false,
    fields: {
      "weather.wave_height_m": {
        source: "Open-Meteo Marine",
        issued_at: "2026-11-29T00:00:00Z",
        forecast_valid_at: "2026-11-29T10:00:00Z",
        retrieved_at: "2026-11-29T10:00:00Z",
        grid_lat: 18.92,
        grid_lon: 72.83,
        cache_status: "cached",
      },
    },
  },
  missing_fields: [],
  expires_at: "2099-11-29T10:05:00Z",
  backend_sha: "test-sha",
};

async function setupAuthenticatedMocks(page: Page, options: { tourCompleted?: boolean } = {}) {
  const tourCompleted = options.tourCompleted ?? true;
  await page.addInitScript((completed) => {
    sessionStorage.setItem("orca.auth.session", "test.jwt.token");
    localStorage.setItem(
      "orca_cookie_consent",
      JSON.stringify({ essential: true, telemetry: false, analytics: false, savedAt: "2026-11-29T00:00:00Z" }),
    );
    if (completed) {
      localStorage.setItem("matsya.guided_tour.completed.v1", "1");
    } else {
      localStorage.removeItem("matsya.guided_tour.completed.v1");
    }
  }, tourCompleted);

  await page.route("**/health", (route) =>
    route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ status: "healthy" }) }),
  );
  await page.route("**/api/user/profile", (route) =>
    route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(MOCK_USER) }),
  );
  await page.route("**/api/location/current", (route) =>
    route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(MOCK_LOCATION) }),
  );
  await page.route("**/api/marine/demo-scenarios", (route) =>
    route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(MOCK_DEMO_SCENARIOS) }),
  );
  await page.route("**/api/marine/snapshot**", (route) =>
    route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(MOCK_SNAPSHOT) }),
  );
  await page.route("**/api/marine/tide/lunar-estimate**", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        status: "available",
        is_authoritative: false,
        reliability_tier: "estimate",
        source: "Astronomical calculation",
        date_ist: "2026-11-29",
        lunar_age_days: 19.2,
        illumination_pct: 74,
        moon_phase: "Waning Gibbous",
        tidal_regime: "moderate",
        regime_note: "Moderate tidal range.",
        estimated_high_tide_windows_ist: ["06:30", "18:45"],
        estimated_low_tide_windows_ist: ["00:20", "12:40"],
        disclaimer: "Astronomical estimate only.",
      }),
    }),
  );
  await page.route("**/api/marine/trip-economics", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        reliability_tier: "heuristic",
        is_navigation_clearance: false,
        vessel_class: "motorized_gillnetter",
        vessel_label: "Motorized Gillnetter",
        fuel_price_inr: 95,
        one_way_distance_km: 18,
        round_trip_distance_km: 36,
        effective_speed_kmh: 14,
        sea_state_drag_factor: 1.05,
        estimated_transit_hours: 2.6,
        estimated_fuel_liters: 14.5,
        estimated_fuel_cost_inr: 1378,
        estimated_co2_kg: 38.9,
        pfz_guided_savings_vs_blind_search: {
          assumed_search_overhead_pct: 35,
          estimated_saved_liters: 5.1,
          estimated_saved_inr: 482,
        },
        ranked_pfz_options: [],
        disclaimer: "Heuristic estimate.",
      }),
    }),
  );
  await page.route("**/api/auth/sessions", (route) =>
    route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify([]) }),
  );
  await page.route("**/api/notifications/preferences", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        product_emails_enabled: true,
        browser_chat_notifications_enabled: true,
        security_emails_enabled: true,
        transactional_emails_enabled: true,
        security_locked: true,
        transactional_locked: true,
      }),
    }),
  );
  await page.route("**/api/notifications/push/config", (route) =>
    route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ configured: false, vapid_public_key: null }) }),
  );
  await page.route("**/api/notifications", (route) =>
    route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ unread_count: 0, notifications: [] }) }),
  );
  await page.route("**/api/conversations", (route) =>
    route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify([]) }),
  );
  await page.route("https://geocoding-api.open-meteo.com/**", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        results: [
          { name: "Mumbai", admin1: "Maharashtra", country_code: "IN", latitude: 19.076, longitude: 72.8777 },
          { name: "Mumbra", admin1: "Maharashtra", country_code: "IN", latitude: 19.175, longitude: 73.022 },
        ],
      }),
    }),
  );
  // Avoid external tile latency in headless test runs
  await page.route("https://tile.openstreetmap.org/**", (route) => route.abort());
}

async function assertNoHorizontalOverflow(page: Page, routeLabel: string) {
  const metrics = await page.evaluate(() => {
    const innerWidth = window.innerWidth;
    const docScrollWidth = document.documentElement.scrollWidth;
    const bodyScrollWidth = document.body.scrollWidth;
    const offenders: Array<{ tag: string; cls: string; right: number; left: number }> = [];
    for (const el of Array.from(document.querySelectorAll<HTMLElement>("section, article, select, input, button, nav, footer, header, table, pre"))) {
      const style = window.getComputedStyle(el);
      if (style.display === "none" || style.visibility === "hidden") continue;
      // Ignore elements intentionally inside a horizontal scroll container
      let insideScroller = false;
      let parent = el.parentElement;
      while (parent && parent !== document.body) {
        const ox = window.getComputedStyle(parent).overflowX;
        if (ox === "auto" || ox === "scroll" || ox === "hidden" || ox === "clip") {
          insideScroller = true;
          break;
        }
        parent = parent.parentElement;
      }
      if (insideScroller) continue;
      const rect = el.getBoundingClientRect();
      if (rect.width > 0 && rect.right > innerWidth + 1) {
        offenders.push({
          tag: el.tagName.toLowerCase(),
          cls: String(el.className || "").slice(0, 60),
          right: Math.round(rect.right),
          left: Math.round(rect.left),
        });
      }
    }
    return { innerWidth, docScrollWidth, bodyScrollWidth, offenders: offenders.slice(0, 8) };
  });

  expect(
    metrics.docScrollWidth,
    `${routeLabel}: documentElement.scrollWidth (${metrics.docScrollWidth}) > innerWidth (${metrics.innerWidth}); offenders=${JSON.stringify(metrics.offenders)}`,
  ).toBeLessThanOrEqual(metrics.innerWidth);
  expect(
    metrics.bodyScrollWidth,
    `${routeLabel}: body.scrollWidth (${metrics.bodyScrollWidth}) > innerWidth (${metrics.innerWidth})`,
  ).toBeLessThanOrEqual(metrics.innerWidth);
  expect(
    metrics.offenders,
    `${routeLabel}: elements extend past viewport width ${metrics.innerWidth}: ${JSON.stringify(metrics.offenders)}`,
  ).toEqual([]);
}

for (const vp of VIEWPORTS) {
  test.describe(`Mobile layout integrity at ${vp.label}`, () => {
    test.use({ viewport: { width: vp.width, height: vp.height } });

    test("public landing and login pages have zero horizontal overflow", async ({ page }) => {
      await page.addInitScript(() => {
        localStorage.setItem(
          "orca_cookie_consent",
          JSON.stringify({ essential: true, telemetry: false, analytics: false, savedAt: "2026-11-29T00:00:00Z" }),
        );
      });
      await page.route("**/health", (route) =>
        route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ status: "healthy" }) }),
      );

      for (const path of ["/", "/login", "/faq", "/privacy", "/terms"]) {
        await page.goto(path, { waitUntil: "networkidle" });
        await assertNoHorizontalOverflow(page, `${path} @ ${vp.width}px`);
      }
    });

    test("authenticated dashboard, DemoControls select, location, map, services, alerts, and settings fit viewport", async ({
      page,
    }) => {
      await setupAuthenticatedMocks(page);

      // 1. Dashboard + DemoControls <select> inside its card
      await page.goto("/dashboard", { waitUntil: "networkidle" });
      await expect(page.getByText("Demonstration controls")).toBeVisible();
      const selectContained = await page.evaluate(() => {
        const select = document.querySelector<HTMLSelectElement>("select");
        const card = select?.closest("section");
        if (!select || !card) return null;
        const sr = select.getBoundingClientRect();
        const cr = card.getBoundingClientRect();
        return { selectRight: sr.right, cardRight: cr.right, innerWidth: window.innerWidth };
      });
      expect(selectContained).not.toBeNull();
      expect(selectContained!.selectRight).toBeLessThanOrEqual(selectContained!.cardRight + 1);
      expect(selectContained!.selectRight).toBeLessThanOrEqual(selectContained!.innerWidth);
      await assertNoHorizontalOverflow(page, `/dashboard @ ${vp.width}px`);

      // 2. Remaining core routes
      for (const path of ["/location", "/map", "/assistant", "/alerts", "/services", "/settings", "/faq"]) {
        await page.goto(path, { waitUntil: "networkidle" });
        await assertNoHorizontalOverflow(page, `${path} @ ${vp.width}px`);
      }
    });
  });
}

test("A3 end-to-end: typing MUM and clicking Mumbai selects it immediately without pressing Search", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await setupAuthenticatedMocks(page);
  await page.goto("/location", { waitUntil: "networkidle" });

  const input = page.getByRole("combobox");
  await input.click();
  await input.fill("MUM");

  const mumbaiOption = page.getByRole("button", { name: /Mumbai/i });
  await expect(mumbaiOption).toBeVisible({ timeout: 5000 });
  await mumbaiOption.click();

  await expect(input).toHaveValue("Mumbai, Maharashtra");
  await expect(page.getByRole("listbox")).toHaveCount(0);
  await expect(page.getByRole("button", { name: /Confirm this location/i })).toBeEnabled();
});

test("F3 end-to-end: first-visit guided tour opens, advances, skips with memory, and replays from Settings", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await setupAuthenticatedMocks(page, { tourCompleted: false });

  await page.goto("/dashboard", { waitUntil: "networkidle" });
  const popover = page.locator(".driver-popover.matsya-tour-popover");
  await expect(popover).toBeVisible({ timeout: 5000 });
  await assertNoHorizontalOverflow(page, "/dashboard (with guided tour) @ 390px");

  // Advance step with Next
  await popover.getByRole("button", { name: /^Next$/i }).click();
  await expect(popover.locator(".driver-popover-progress-text")).toContainText(/^2 of /i);

  // Skip closes tour and remembers completion
  await popover.getByRole("button", { name: /^Skip$/i }).click();
  await expect(popover).toHaveCount(0);
  const completed = await page.evaluate(() => localStorage.getItem("matsya.guided_tour.completed.v1"));
  expect(completed).toBe("1");

  // Replay tour from Settings returns to /dashboard and opens popover again
  await page.goto("/settings", { waitUntil: "networkidle" });
  await page.getByRole("button", { name: /Replay tour/i }).click();
  await expect(page).toHaveURL(/\/dashboard$/);
  await expect(popover).toBeVisible({ timeout: 5000 });
});

test("H5 end-to-end: notification bell shows unread SOS, alert, and system items and persists read state", async ({
  page,
}) => {
  await page.setViewportSize({ width: 360, height: 800 });
  await setupAuthenticatedMocks(page);

  const store = [
    {
      id: "e2e-sos-1",
      user_id: MOCK_USER.id,
      title: "SOS desk responding (SOS-E2E01)",
      message: "Your SOS status changed to RESPONDING (MRCC Mumbai).",
      severity: "HIGH",
      category: "SOS",
      source: "Matsya SOS Desk",
      timestamp: "2026-12-02T11:00:00Z",
      is_read: false,
      action_link: "/services",
    },
    {
      id: "e2e-alert-1",
      user_id: MOCK_USER.id,
      title: "High swell advisory",
      message: "Wave heights above 2.6 m forecast off Maharashtra.",
      severity: "CRITICAL",
      category: "WEATHER",
      source: "Matsya Safety Engine",
      timestamp: "2026-12-02T10:00:00Z",
      is_read: false,
      action_link: "/alerts",
    },
    {
      id: "e2e-sys-1",
      user_id: "global",
      title: "System notice: Coastal bulletins updated",
      message: "New INCOIS bulletins are now active in all 11 languages.",
      severity: "INFO",
      category: "SYSTEM",
      source: "Matsya System",
      timestamp: "2026-12-02T09:00:00Z",
      is_read: false,
      action_link: null,
    },
  ];

  await page.unroute("**/api/notifications");
  await page.route("**/api/notifications/read-all**", (route) => {
    let count = 0;
    for (const row of store) {
      if (!row.is_read) {
        row.is_read = true;
        count += 1;
      }
    }
    return route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ status: "ok", marked_read_count: count }),
    });
  });
  await page.route("**/api/notifications/*/read", (route) => {
    const url = route.request().url();
    const match = url.match(/\/api\/notifications\/([^/]+)\/read/);
    const target = store.find((row) => row.id === match?.[1]);
    if (target) target.is_read = true;
    return route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(target ?? {}),
    });
  });
  await page.route("**/api/notifications", (route) => {
    const unread = store.filter((row) => !row.is_read).length;
    return route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ unread_count: unread, notifications: store }),
    });
  });

  await page.goto("/dashboard", { waitUntil: "networkidle" });
  const badge = page.getByTestId("notification-bell-badge");
  await expect(badge).toHaveText("3");

  // Open bell panel at 360px and verify zero horizontal overflow
  await page.getByTestId("notification-bell-trigger").click();
  const panel = page.getByTestId("notification-bell-panel");
  await expect(panel).toBeVisible();
  await expect(panel).toContainText("SOS desk responding");
  await expect(panel).toContainText("High swell advisory");
  await expect(panel).toContainText("System notice: Coastal bulletins updated");
  await assertNoHorizontalOverflow(page, "/dashboard (with notification bell open) @ 360px");

  // Filter to SOS only
  await panel.getByRole("tab", { name: /^SOS$/i }).click();
  await expect(panel.getByTestId("notification-item")).toHaveCount(1);
  await panel.getByRole("tab", { name: /^All$/i }).click();
  await expect(panel.getByTestId("notification-item")).toHaveCount(3);

  // Mark one read -> badge drops to 2
  await panel.getByTestId("notification-mark-read").first().click();
  await expect(badge).toHaveText("2");

  // Reload page to confirm server-persisted read state
  await page.reload({ waitUntil: "networkidle" });
  await expect(page.getByTestId("notification-bell-badge")).toHaveText("2");

  // Mark all read -> badge disappears
  await page.getByTestId("notification-bell-trigger").click();
  await page.getByTestId("notification-mark-all-read").click();
  await expect(page.getByTestId("notification-bell-badge")).toHaveCount(0);
});
