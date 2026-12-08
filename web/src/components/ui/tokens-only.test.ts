import { readdirSync, readFileSync } from "node:fs";
import { dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

// Shared components take every colour from the theme tokens (tokens.css):
// no hex, rgb()/hsl() or named colours in their markup or styles.
const dir = dirname(fileURLToPath(import.meta.url));
const files = readdirSync(dir).filter((f) => f.endsWith(".svelte"));
const literal =
  /#[0-9a-f]{3,8}\b(?![-/])|\b(?:rgba?|hsla?|oklch|color-mix)\(|:\s*(?:white|black|red|green|blue|gray|grey|orange)\s*;/i;

describe("shared UI components", () => {
  it.each(files)("%s uses theme tokens for colour", (file) => {
    const source = readFileSync(`${dir}/${file}`, "utf8");
    // Hash routes such as "#/appliance" are not colours.
    const match = source.replace(/#\//g, "").match(literal);
    expect(match?.[0] ?? null).toBeNull();
  });
});
