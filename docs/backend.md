# The backend

The part that nobody sees: the shop, the accounts and the database. It is Python with FastAPI, and Postgres as the database.

## The layers

Each layer only talks to the one below it. Think of a restaurant: two doors, one kitchen, one storeroom.

```mermaid
flowchart TB
    web["Web API<br/>app/api.py"] --> shop
    mcp["MCP tools<br/>app/mcp_server.py"] --> shop
    shop["The shop: catalogue, cart, orders, safety<br/>every rule is here"] --> db[("Postgres")]
```

- **The doors are thin.** They check who is calling, call one shop function, and save. They have no rules of their own.
- **The shop has every rule.** A new door, like a phone app, would get all of them for free.
- **The database checks again.** Even with a bug in our code, it refuses an unknown allergen, a price of zero, or a second order for the same confirmation.

## The tables

| Tables | What they hold |
|---|---|
| `restaurants`, `dishes` | The contest's dataset: 120 restaurants and 3,000 dishes |
| `users`, `profiles` | Accounts, and each one's diet, allergens, city, address and budget |
| `api_tokens` | Logins and keys for AI apps, as hashes |
| `carts`, `cart_items` | One cart for each user, from one restaurant |
| `order_confirmations` | Each preview: whose it is, the cart's fingerprint, when it expires, and whether it is used |
| `orders`, `order_items` | Orders, with the names and prices copied |
| `chat_turns`, `model_calls` | Genie's memory, and a count of the AI calls |

How they connect: [the drawing in ARCHITECTURE.md](../ARCHITECTURE.md#data).

## Four details worth knowing

**Two requests at the same moment.** A double click, or two phones, could mix up a cart. So each request first locks the user's cart row, and the next one waits its turn. For ordering, one database step checks the confirmation and marks it as used. Five identical orders sent at once give one order, and a test proves it.

**The order status is worked out, not stored.** We save when the order was placed, and how long cooking and travel take. The status is then simple arithmetic with the clock:

| Status | When |
|---|---|
| PLACED | At once |
| ACCEPTED | After 20 seconds |
| PREPARING | After 1 minute |
| OUT_FOR_DELIVERY | When the cooking time is over |
| DELIVERED | After the travel time |

There is no background job that could crash, and the status is still right after a restart.

**Orders copy names and prices.** If a dish becomes more expensive tomorrow, yesterday's order still shows what was paid.

**Search checks safety in Python, not in SQL.** The database filters by city, price, spice and rating. Then the same `why_not_safe` function that the cart uses checks each dish. So there is one safety rule and not two that could disagree. With about 500 dishes in a city, it takes 24 ms.

## Logins and keys

There is one system for both: a long random key that says who is calling.

| | Browser login | Key for an AI app |
|---|---|---|
| Where it is kept | In a cookie that page scripts can't read | In the AI app's settings |
| How long it lasts | 30 days | Until a new key is made or the password changes |
| Can change the profile | Yes | **No** |
| Ends with "log out" | Yes, on every device | No |

A cookie is a small note that the browser sends back with every request. Guests get a login too, without an email. They are deleted after about 2 days.

## The web API

The pages use it, and the README lists every address: [accounts](../README.md#accounts-and-keys), [search](../README.md#search-and-menus), [cart and orders](../README.md#cart-and-orders). FastAPI also makes a page where you can try them: [/docs](https://twiggy-genie-w4hd.onrender.com/docs).

Wrong input gets a clear answer that names the field. It leaves out the rest of what was sent, because that could hold a password.

## From a change to the live site

1. A push to GitHub starts all checks: style, types, and every test with a real Postgres.
2. Only if they pass does Render build the new version and switch to it.
3. `/healthz` says which version is live.

This has already helped: on 27 December one test failed on GitHub, and the old version simply stayed online until it was fixed.

## What we kept simple

There is one server, no queue and no cache service. The request limits are kept in memory, so they reset on a restart. For a demo this is enough. With many users, the limits would move to a shared store first. All our choices, and what they cost: [ARCHITECTURE.md](../ARCHITECTURE.md#choices-and-what-they-cost).
