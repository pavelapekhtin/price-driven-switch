import { beforeEach, describe, expect, it } from "vitest";
import {
  THEME_KEY,
  applyTheme,
  loadTheme,
  nextTheme,
  saveTheme,
} from "./theme";

describe("theme", () => {
  beforeEach(() => {
    localStorage.clear();
    delete document.documentElement.dataset.theme;
  });

  it("follows the system when nothing is stored", () => {
    expect(loadTheme(localStorage)).toBe("system");
  });

  it("ignores a garbage stored value", () => {
    localStorage.setItem(THEME_KEY, "purple");
    expect(loadTheme(localStorage)).toBe("system");
  });

  it("persists a manual choice", () => {
    saveTheme(localStorage, "dark");
    expect(localStorage.getItem(THEME_KEY)).toBe("dark");
    expect(loadTheme(localStorage)).toBe("dark");
  });

  it("forgets the choice when going back to system", () => {
    saveTheme(localStorage, "light");
    saveTheme(localStorage, "system");
    expect(localStorage.getItem(THEME_KEY)).toBeNull();
  });

  it("sets data-theme for a manual choice and clears it for system", () => {
    const root = document.documentElement;
    applyTheme(root, "dark");
    expect(root.dataset.theme).toBe("dark");
    applyTheme(root, "system");
    expect(root.dataset.theme).toBeUndefined();
  });

  it("cycles system, light, dark", () => {
    expect(nextTheme("system")).toBe("light");
    expect(nextTheme("light")).toBe("dark");
    expect(nextTheme("dark")).toBe("system");
  });

  it("survives storage that throws (private mode)", () => {
    const broken = {
      getItem: () => {
        throw new Error("denied");
      },
      setItem: () => {
        throw new Error("denied");
      },
      removeItem: () => {
        throw new Error("denied");
      },
    } as unknown as Storage;
    expect(loadTheme(broken)).toBe("system");
    expect(() => saveTheme(broken, "dark")).not.toThrow();
  });
});
