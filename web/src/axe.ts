// Test helper: run axe-core over rendered markup in jsdom and return readable
// violations (an empty list passes). Only the WCAG 2.x A/AA rules run, so a
// component rendered without the page's landmarks is not flagged for that.
// color-contrast is off: jsdom does no layout or cascade, so axe cannot work
// out colours; src/styles/contrast.test.ts checks the tokens instead.
import axe from "axe-core";

export async function axeViolations(root: Element = document.body): Promise<string[]> {
  const result = await axe.run(root, {
    runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"] },
    rules: { "color-contrast": { enabled: false } },
  });
  return result.violations.map(
    (v) => `${v.id}: ${v.help} at ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`,
  );
}
