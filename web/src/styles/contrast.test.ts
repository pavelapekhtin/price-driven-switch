import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

// Contrast of the design tokens, computed from tokens.css itself. jsdom does no
// layout or cascade, so axe's color-contrast rule cannot run in the component
// tests; this covers it at the source instead (docs/design/README.md,
// "Accessibility": 4.5:1 text in both themes, including 11-12px labels).

const css = readFileSync(join(dirname(fileURLToPath(import.meta.url)), "tokens.css"), "utf8");

function block(selector: string): Record<string, string> {
  const start = css.indexOf(`${selector} {`);
  if (start < 0) throw new Error(`no ${selector} block`);
  const body = css.slice(start, css.indexOf("}", start));
  const vars: Record<string, string> = {};
  for (const m of body.matchAll(/--([\w-]+):\s*(#[0-9a-f]{6})\b/gi)) vars[m[1]] = m[2].toLowerCase();
  return vars;
}

const light = block(":root");
const dark = { ...light, ...block(':root[data-theme="dark"]') };

function luminance(hex: string): number {
  const [r, g, b] = [1, 3, 5].map((i) => {
    const c = parseInt(hex.slice(i, i + 2), 16) / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

// [foreground, background, where it is used]
const surfaces = ["bg", "card", "z1", "z2", "n1", "n2"];
const text: [string, string, string][] = [
  ...surfaces.map((bg): [string, string, string] => ["ink", bg, "body text and chart labels"]),
  ...surfaces.map((bg): [string, string, string] => ["mut", bg, "muted 11-12px labels"]),
  ["warn", "card", "warning tag, held-off pill"],
  ["warn", "bg", "warning text on the page"],
  ["onink", "on", "on pill and run"],
  ["tier-on-cheap", "cheap", "cheap tier chip"],
  ["tier-on-norm", "norm", "normal tier chip"],
  ["tier-on-exp", "exp", "expensive tier chip"],
  ["card", "ink", "checked segmented option"],
  // Usage heatmap and monthly bars (PDS-097): the number printed on each bin's
  // fill, and the dashed few-readings border drawn in the same colour.
  ...[1, 2, 3, 4, 5].map((n): [string, string, string] => [`heat-on-${n}`, `heat-${n}`, `heatmap bin ${n} value`]),
];
// WCAG 1.4.11: outlines that identify a control (inputs, stepper and toggle
// track, off pill) need 3:1 against what they sit on.
const nonText: [string, string, string][] = [
  ...["bg", "card", "z1", "z2"].map((bg): [string, string, string] => ["offl", bg, "control outlines"]),
  ["on", "card", "on track"],
  ["ink", "card", "focus ring, forced marks"],
  // Chart graphics (PDS-089): the normal-tier bar and the thin off line sit on
  // the alternating day and night hour-column tints.
  ...["z1", "z2", "n1", "n2"].map((bg): [string, string, string] => ["norm", bg, "normal-tier bar"]),
  ...["z1", "z2", "n1", "n2"].map((bg): [string, string, string] => ["offl", bg, "off line"]),
];

describe.each([
  ["light", light],
  ["dark", dark],
])("%s tokens", (_theme, t) => {
  it.each(text)("%s on %s is at least 4.5:1 (%s)", (fg, bg, use) => {
    const ratio = contrast(t[fg], t[bg]);
    if (process.env.PDS_PRINT_CONTRAST) console.log(`${_theme} ${fg} on ${bg} (${use}): ${ratio.toFixed(2)}`);
    expect(ratio).toBeGreaterThanOrEqual(4.5);
  });

  it.each(nonText)("%s on %s is at least 3:1 (%s)", (fg, bg, use) => {
    const ratio = contrast(t[fg], t[bg]);
    if (process.env.PDS_PRINT_CONTRAST) console.log(`${_theme} ${fg} on ${bg} (${use}): ${ratio.toFixed(2)}`);
    expect(ratio).toBeGreaterThanOrEqual(3);
  });
});

// The heat ramp is sequential: each bin differs in lightness from the next,
// lighter = lower in light, brighter = higher in dark.
describe("heat ramp", () => {
  const ramp = (t: Record<string, string>) => [1, 2, 3, 4, 5].map((n) => luminance(t[`heat-${n}`]));

  it("darkens bin by bin in light", () => {
    const l = ramp(light);
    expect(l.every((v, i) => i === 0 || v < l[i - 1])).toBe(true);
  });

  it("brightens bin by bin in dark", () => {
    const l = ramp(dark);
    expect(l.every((v, i) => i === 0 || v > l[i - 1])).toBe(true);
  });
});

describe("dark theme", () => {
  it("is the same under prefers-color-scheme as under data-theme", () => {
    expect(block(':root:not([data-theme="light"])')).toEqual(block(':root[data-theme="dark"]'));
  });
});
