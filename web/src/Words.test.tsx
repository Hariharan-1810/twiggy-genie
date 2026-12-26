import { renderToStaticMarkup } from "react-dom/server";
import { expect, test } from "vitest";
import { Words } from "./Words";

const shown = (text: string) => renderToStaticMarkup(<Words text={text} />);

test("stars around words become bold", () => {
  expect(shown("1. **Rogan Josh** at **Hub 1**: ₹343")).toBe(
    "1. <strong>Rogan Josh</strong> at <strong>Hub 1</strong>: ₹343",
  );
});

test("a bold word that is still arriving shows no stars", () => {
  expect(shown("Try **Rogan")).toBe("Try <strong>Rogan</strong>");
});

test("other text stays as it is, and can't add code to the page", () => {
  expect(shown("2 * 3 dosas\n<script>")).toBe("2 * 3 dosas\n&lt;script&gt;");
});

test("a star or a dash at the start of a line becomes a bullet", () => {
  expect(shown("Two:\n* **Dosa**\n  - Idli\n2 * 3")).toBe(
    "Two:\n• <strong>Dosa</strong>\n  • Idli\n2 * 3",
  );
});
