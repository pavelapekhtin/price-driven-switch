// Every user-visible string lives here so the UI can be translated later.
// Components import `strings` and never hard-code text.

export const strings = {
  appName: "Price Driven Switch",
  nav: {
    label: "Main",
    dashboard: "Dashboard",
    settings: "Settings",
    status: "Status",
    back: "Back to dashboard",
  },
  pages: {
    dashboard: "Dashboard",
    settings: "Settings",
    status: "Status",
    appliance: "Appliance",
    notFound: "Page not found",
  },
  placeholder: "This page is being built.",
  notFoundBody: "There is no page at this address.",
  theme: {
    label: "Theme",
    system: "Theme: system",
    light: "Theme: light",
    dark: "Theme: dark",
  },
  // Shared UI components (web/src/components/ui/).
  ui: {
    perKwh: "øre per kWh",
    now: "Now",
    nowSpoken: "now",
    chartLabel: "Prices and appliance states by hour",
    tier: { cheap: "cheap", normal: "normal", expensive: "expensive" },
    tierChip: { cheap: "Cheap", normal: "Normal", expensive: "Expensive" },
    // Spoken per-hour appliance state in the chart's column labels.
    hourState: {
      on: "on",
      off: "off",
      forcedOn: "forced on",
      forcedOff: "forced off",
    },
    pill: { on: "On", off: "Off", held: "Held off" },
    toggle: { on: "On", off: "Off" },
    stepper: { decrease: "Decrease", increase: "Increase" },
    warning: "Warning",
    loading: "Loading",
  },
  dev: {
    gallery: "Component gallery",
    light: "Light",
    dark: "Dark",
  },
} as const;
