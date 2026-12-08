// Theme choice: "system" follows prefers-color-scheme through tokens.css;
// "light" and "dark" set data-theme on <html> and persist in localStorage.
// index.html applies a stored choice before first paint with the same key.

export type ThemeChoice = "system" | "light" | "dark";

export const THEME_KEY = "pds-theme";

export function loadTheme(storage: Storage): ThemeChoice {
  try {
    const value = storage.getItem(THEME_KEY);
    return value === "light" || value === "dark" ? value : "system";
  } catch {
    return "system";
  }
}

export function saveTheme(storage: Storage, choice: ThemeChoice): void {
  try {
    if (choice === "system") storage.removeItem(THEME_KEY);
    else storage.setItem(THEME_KEY, choice);
  } catch {
    // Storage can be unavailable (private mode); the choice then lasts the session.
  }
}

export function applyTheme(root: HTMLElement, choice: ThemeChoice): void {
  if (choice === "system") delete root.dataset.theme;
  else root.dataset.theme = choice;
}

export function nextTheme(choice: ThemeChoice): ThemeChoice {
  return choice === "system" ? "light" : choice === "light" ? "dark" : "system";
}
