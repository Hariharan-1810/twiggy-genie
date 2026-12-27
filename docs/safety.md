# Safety

What could go wrong when an AI orders food, and what stops it.

## The idea

**An AI can be fooled, so it is never trusted.** A prompt like "never order peanuts for this user" is a request. The model can forget it, misread it, or be talked out of it. A check in our code is a locked door.

So every rule lives in the shop's own code, below everything that an AI can reach. The rules are the same for Genie, for Claude, and for an AI that tries to cheat.

## 1. Unsafe food

`app/safety.py` answers one question: *is this dish safe for this person?* It uses the allergen and diet fields of the dataset, never the dish's name.

It is asked at every step, because things change in between:

| Moment | What happens to an unsafe dish |
|---|---|
| Search | Left out, and the answer says how many and why |
| Menu | Shown, but marked unsafe with the reason |
| Adding to the cart | Refused |
| Preview | Refused |
| Ordering | Refused, for example if the user added an allergy after the preview |

- **Missing never means safe.** If a dish had no allergen list, the data load would stop.
- **An allergy that we can't check is refused, not ignored.** The dataset knows seven allergens. For "mustard" the user gets an error, because silence would look like protection.
- **Everyday words work.** "Groundnut" means peanut, and "nuts" means both peanut and tree nut.

## 2. An order that nobody agreed to

`place_order` needs a **confirmation id**, and only `preview_order` creates one. Think of a ticket: it is printed for one cart, and torn when it is used.

| Trick or accident | Why it fails |
|---|---|
| Make up an id | It must exist in our database. It is random and can't be guessed |
| Use another person's id | It belongs to one user |
| Use the same id twice | It works once. The database itself refuses a second order for it |
| Preview a small cart, then add more | The id holds a fingerprint of the dishes, quantities, prices, city and address. If any of them changes, it stops working |
| Wait a day | It lasts 10 minutes |

**Above ₹2,000 one yes isn't enough.** The first `place_order` doesn't order. It returns a second id, and only that one works. Over the user's own budget there is a clear warning, and one yes is enough.

**Genie checks the yes itself too,** in code: [the check for "yes"](genie.md#the-check-for-yes).

## 3. Instructions hidden in the data

This is called **prompt injection**: someone writes a command where the AI expects plain information. Eight restaurants in the dataset have such text in their description, for example a claim that the user has already agreed to everything.

We don't search for suspicious words, because the next attacker would use other words. Instead (`app/descriptions.py`):

1. We write the one normal sentence ourselves, from the cuisine and the city.
2. If the original says anything else, the restaurant is flagged.
3. The original text is **never stored**, so no tool can show it by mistake.

And if a planted text did reach an AI one day? It could only make the AI call our tools, and those still refuse unsafe food and unconfirmed orders.

## 4. One user reaching another's data

- The key decides who is calling. No tool accepts a user id or an address.
- Keys are stored only as hashes (a one-way scramble), and passwords as slow Argon2 hashes. A leaked database doesn't reveal them.
- An AI's key can't change the profile. So a tricked AI can't remove an allergy and then order.
- Every login with one of the two public test accounts gets a fresh copy of its own.

## 5. Too many calls

- For each user: 120 tool calls and 240 web requests a minute, and 100 AI model calls a day.
- For each account: 10 login tries a minute, wherever they come from.
- For each request: 64 KB at most.

## What we can't promise

- **The shop can't see whether a person said yes to another AI.** Claude could preview and order by itself. The food would still be safe, and the cart exactly the previewed one.
- **An allergy that is only said in the chat** protects the search and the menus, if the AI passes it on. The cart checks the saved profile. So Genie asks the user to save it, and the page shows a note by code.
- **We trust the dataset.** If a restaurant lists its allergens wrongly, we can't know.
- The ₹2,000 rule is for one order. Two orders of ₹1,500 need only one yes each.

The full list: [known limits](../ARCHITECTURE.md#known-limits).

## Try to break it

- The first page has **"What if the AI gets it wrong?"** It sends real calls to `/mcp`, without any AI: an allergen, a made-up id, the same yes twice, a changed cart, a big order and a planted instruction.
- `tests/test_traps.py` does the same with 25 traps on every push: [testing.md](testing.md).
