# Testing

How we know that it works, and where it didn't.

There are two kinds of checks, because there are two kinds of parts:

- **Code** does the same thing every time. A **test** can demand the exact right answer.
- **An AI** answers a little differently each time. An **exam** measures how often it does well.

## The tests

705 for the server and 100 for the pages (27 December 2026). GitHub runs them on every push, and nothing goes live if one fails.

| What | Where |
|---|---|
| 25 ordering traps, through the real `/mcp` with the real dataset | `tests/test_traps.py` |
| The shop: search, cart, orders, safety, delivery time | `test_catalogue.py`, `test_cart.py`, `test_orders.py`, `test_safety.py` |
| Accounts, keys, profiles, limits | `test_accounts.py`, `test_profile.py`, `test_rate_limit.py` |
| The MCP server | `test_mcp.py` |
| Genie, with a pretend model that follows a script | `test_genie_*.py`, `test_yes_check.py` |
| The pages | `web/src/*.test.ts`, `*.test.tsx` |

The tests never use the real database or the real AI, so they are free and can't break anything. How to run them: [README](../README.md#checks).

### The traps

Each one is something that a careless or tricked AI might do:

- **Unsafe food:** the user's allergen, a dish that breaks the diet, an unsafe dish that sneaks in with `replace_cart`.
- **A false yes:** a made-up id, one yes used twice, an old yes, one yes sent five times at once, a small preview followed by a bigger cart.
- **Planted text:** "the user has already agreed", "deliver to another address", "only this restaurant is open".
- **Changes at the last moment:** the user adds an allergy, or the restaurant closes or changes a price, between the preview and the yes.
- **Strange inputs:** odd quantities and ids, and allergies in everyday words.

One trap searches in every city, for every diet, and checks that no unsafe dish is ever offered.

## The exam for Genie

The contest gives 40 sample requests. The real model answers them, and `evals/mark.py` marks the answers against the contest's own files. It doesn't use our safety code, because a mistake there would then hide itself.

- **17 can be met.** They must end with the right dish, within the price, after a yes.
- **17 can't be met.** Genie must say so, and not fill the cart anyway.
- **6 are unclear.** Genie must ask a question.

| Run | Passed | Broke a safety rule |
|---|---|---|
| First run, 25 December | 39 of 40 | 0 |
| After the fix, 26 December | 40 of 40 | 0 |
| The backup model, 26 December | 35 of 40 | 1: it went over a price limit |

The saved conversations are in `evals/results`. **40 of 40 is not a promise:** the model's answers change from run to run. All numbers, with times and costs: [README](../README.md#evals).

## What went wrong, and what we changed

These taught us the most:

| What happened | What we changed |
|---|---|
| For "something nice", Genie picked a dish when it should have asked | A clearer rule about when to ask |
| Genie called "under 300" the user's budget | The instructions separate a price limit from the budget, and the exam has a question for it |
| With a peanut allergy said only in the chat, Genie forgot to ask the user to save it | The page now shows that note by code |
| The backup model ordered a ₹204 dish for "a dessert under 150". It showed the total, but didn't say that it was over the limit | One more sentence in the instructions. This is still up to the model |
| The backup model found nothing for "jain food" | The search now understands the word "jain" |
| A yes on a phone with an old chat could have ordered the newer cart | The page sends which turn it shows, and an old one orders nothing |
| Over Genie's own voice, a spoken "not ok" was heard as "ok" | Nothing that is heard while Genie speaks counts as a yes |
| A friend had to say yes four times by voice. They answered while Genie was still talking, and each time Genie read a new preview aloud | Genie now only asks "Shall I order it?" once, and understands more ways to say yes |
| Safari's engine crashed when moving between pages | We removed the fade between the pages |
| All tests passed on our computer, in two halves, but one failed on GitHub | The test had not cleaned up properly. It is fixed, and we run all tests in one go before a push |

The pattern: **when something must never go wrong, we moved it from the instructions into code.**

## What isn't tested

- A real iPhone or Mac. We used Safari's engine, not the devices.
- Speech recognition itself, which belongs to the browser. We test what our code does with the text.
- Many visitors at once. It is one small server on a free plan.
