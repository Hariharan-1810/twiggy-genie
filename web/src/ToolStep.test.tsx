import { renderToStaticMarkup } from "react-dom/server";
import { expect, test } from "vitest";
import { ToolStep } from "./ToolStep";

function shown(notInProfile: string[]): string {
  const answer = { restaurants: [], total_restaurants: 3, not_in_your_profile: notInProfile };
  return renderToStaticMarkup(
    <ToolStep line={{ kind: "tool", text: "search_restaurants", answer }} />,
  );
}

test("an allergy said only in the chat shows a note, even if Genie forgets to say it", () => {
  expect(shown(["peanut", "tree_nut"])).toContain("Not in your profile: peanut, tree nut.");
});

test("there is no note when the profile has every allergy", () => {
  expect(shown([])).not.toContain("Not in your profile");
});
