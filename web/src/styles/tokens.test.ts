import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

// web/src/styles/tokens.css is a copy of docs/design/tokens.css, the design
// handoff's single source of theme values. Change both together.
describe("tokens.css", () => {
  it("matches the design handoff copy", () => {
    const read = (rel: string) =>
      readFileSync(fileURLToPath(new URL(rel, import.meta.url)), "utf8");
    expect(read("./tokens.css")).toBe(read("../../../docs/design/tokens.css"));
  });
});
