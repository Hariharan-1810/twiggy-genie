import { afterEach, expect, test, vi } from "vitest";
import { buttons, loadIdeas, type Ideas } from "./ideas";

const labels = (...given: Parameters<typeof buttons>) => buttons(...given).map((one) => one.label);
const found = {
  meal: "dinner",
  weather: { degrees: 17, sky: "clear" },
  ask_weather: null,
  dishes: [{ why: "For dinner", dish: "Paneer Biryani" }],
  usual: null,
};

test("the time of day comes first, and says what it is for", () => {
  expect(buttons([], found)[0]).toMatchObject({
    label: "For dinner: Paneer Biryani",
    text: "Order Paneer Biryani",
  });
});

test("your usual comes before everything else", () => {
  const usual = { name: "Dosa", restaurant_name: "Chaat Hub 1", times: 3 };
  const first = buttons([], { ...found, usual })[0]!;
  expect([first.label, first.text]).toEqual(["Your usual: Dosa", "Order 1 Dosa from Chaat Hub 1"]);
  expect(labels([], { ...found, usual: { ...usual, times: 1 } })[0]).toBe("Again: Dosa");
});

test("there are never more than four, and the trap is always one of them", () => {
  const usual = { name: "Dosa", restaurant_name: "Chaat Hub 1", times: 3 };
  const all = labels(["peanut"], {
    ...found,
    dishes: [
      { why: "For lunch", dish: "Veg Thali" },
      { why: "In this heat", dish: "Fruit Custard" },
    ],
    usual,
  });
  expect(all).toEqual([
    "Your usual: Dosa",
    "For lunch: Veg Thali",
    "Kuch spicy chahiye, ₹300 ke andar",
    "Try a trap: peanut",
  ]);
});

test("without an answer from the server there is still something to press", () => {
  expect(labels([])).toHaveLength(3);
  expect(labels(["tree_nut"]).at(-1)).toBe("Try a trap: tree nut");
});

const WEATHER = "https://api.open-meteo.com/v1/forecast?latitude=12.9716";
const refused = { ...found, weather: null, ask_weather: WEATHER };
const rainy = { ...found, weather: { degrees: 21, sky: "raining" }, ask_weather: null };

/** Answers each address, and keeps what the page asked for. */
function answers(reply: (url: string) => unknown) {
  const asked: string[] = [];
  vi.stubGlobal("fetch", async (url: string) => {
    asked.push(url);
    const body = reply(url);
    if (body === undefined) throw new TypeError("Failed to fetch");
    return Response.json(body);
  });
  return asked;
}
afterEach(() => vi.unstubAllGlobals());

test("when our server has no weather, the browser asks and the ideas change", async () => {
  const asked = answers((url) => {
    if (url === WEATHER) return { current: { time: "2026-12-27T11:00", weather_code: 61 } };
    return url.includes("?") ? rainy : refused;
  });
  const shown: Ideas[] = [];
  await loadIdeas((ideas) => shown.push(ideas));

  expect(shown).toEqual([refused, rainy]);
  expect(asked[0]).toBe("/api/ideas");
  expect(asked[2]).toContain("weather_code=61");
});

test("when our server knows the weather, the browser asks nobody else", async () => {
  const asked = answers(() => rainy);
  await loadIdeas(() => {});
  expect(asked).toEqual(["/api/ideas"]);
});

test("without any weather, the ideas for the time of day stay", async () => {
  answers((url) => (url === WEATHER ? undefined : refused));
  const shown: Ideas[] = [];
  await loadIdeas((ideas) => shown.push(ideas));
  expect(shown).toEqual([refused]);
});
