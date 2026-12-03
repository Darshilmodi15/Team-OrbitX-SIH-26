# Matsya Frontend

The **Matsya Frontend** (powered by **ORCA**) is a responsive single-page coastal safety and marine decision-support web app built with **React 19**, **TypeScript**, **Vite**, **Tailwind CSS v4**, **TanStack Query**, and **Leaflet**.

## Highlights

- **11 Indian Languages:** English, Hindi, Gujarati, Marathi, Tamil, Telugu, Malayalam, Bengali, Kannada, Odia, and Punjabi.
- **Sagar Mitra Assistant:** Localized persona names (*Nakhuda*, *Daryasarang*, *Kadal Thunai*, *Kappithan*, *Majhi*, *Ambiga*, *Sagar Mitra*), snapshot-grounded answers, reasoning trace, voice input/output, and optional hidden-tab browser notifications.
- **Interactive Coast Map:** Leaflet map with dark/light basemap support, coastal place search, wave/wind telemetry, maritime boundary overlays, and offline AES-GCM trip packs.
- **Accessible Controls:** Dedicated top-bar light/dark theme toggle, text-size control (`T`), language switcher, keyboard focus support, and high-contrast themes.

## Commands

```bash
npm install
npm run dev        # Start local dev server (http://localhost:5173)
npm run lint       # Run Oxlint (--deny-warnings)
npm run build      # Typecheck + production Vite build
npm test           # Run Vitest unit & component tests
npm run test:e2e   # Run Playwright mobile E2E suite
```

See the root [README.md](../README.md) and [docs/SETUP.md](../docs/SETUP.md) for full-stack setup instructions.
