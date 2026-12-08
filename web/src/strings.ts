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
} as const;
