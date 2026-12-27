# The MCP server

How any AI assistant can order food from Twiggy. The code is `app/mcp_server.py`.

## What MCP is

MCP (Model Context Protocol) is a common language between AI assistants and services. Think of a USB plug: one shape, and any device fits.

- **Without MCP,** every AI app would need its own code for our shop.
- **With MCP,** Claude, Genie or any other AI asks our server "what can you do?", gets a list of tools with descriptions, and uses them.

A **tool** is a function that an AI may call, like `add_to_cart`. The AI picks the tool and fills in the inputs. Our server does the work, and it can say no.

## The address and the key

```
https://twiggy-genie-w4hd.onrender.com/mcp
Authorization: Bearer <your key>
```

- It uses Streamable HTTP: normal web requests, no program to install.
- Each request stands alone. If the server restarts between two calls, nothing is lost, because the cart is in the database.
- The key says who is calling. So **no tool takes a user id**, and an AI can't ask for someone else's cart.
- Without a working key the answer is `401`, and no tool runs.

How to get a key and connect Claude: [README](../README.md#mcp-server).

## The 8 tools

| Tool | Inputs | What it does |
|---|---|---|
| `search_restaurants` | All optional: `query`, `cuisine`, `restaurant_name`, `veg_only`, `max_price`, `min_rating`, `max_eta_minutes`, `min_spice`, `max_spice`, `without_allergens` | Finds dishes that are safe for this user, in their city |
| `get_menu` | `restaurant_id`, `without_allergens` (optional) | Shows every dish of one restaurant, each marked safe or unsafe with the reason |
| `add_to_cart` | `dish_id`, `quantity` (1 if left out), `replace_cart` | Sets how many of a dish are in the cart. 0 removes it |
| `view_cart` | None | Shows the cart |
| `preview_order` | None | Shows the final cart, total and address, and returns a `confirmation_id` |
| `place_order` | `confirmation_id` | Orders exactly the previewed cart |
| `track_order` | `order_id` (optional) | Shows the status and the minutes left |
| `cancel_order` | `order_id` | Cancels, until the order is out for delivery |

Each tool also tells the AI app what kind it is. Four only read. `place_order` and `cancel_order` are marked as having a real effect, so an app like Claude can ask its user before running them.

## A real example

These are real answers, shortened. The user is vegetarian, allergic to peanuts, and in Bengaluru.

**1. Search:** `search_restaurants(query="masala dosa", max_price=300, min_spice=4)`

```json
{
  "restaurants": [{
    "id": "R085", "name": "Sweet Corner 85", "accepting_orders": true,
    "dishes": [{ "id": "D2114", "name": "Mysore Masala Dosa (Regular)",
                 "price_rupees": 272, "spice_level": 4, "allergens": [], "eta_minutes": 20 }]
  }],
  "hidden_dishes": 0, "hidden_because": []
}
```

**2. A dish with peanuts is refused:** `add_to_cart(dish_id="D0010")`

```
Not added. Lemon Rice (Regular) contains peanut, one of your allergens.
```

**3. A safe dish goes in:** `add_to_cart(dish_id="D2114")`, total ₹272.

**4. Preview:** `preview_order()`

```json
{
  "total_rupees": 272, "eta_minutes": 20,
  "delivery_address": "City centre, Bengaluru",
  "confirmation_id": "cnzrlnuGlZ7SJEIjwCAZ6Q",
  "warning": null,
  "next_step": "Show the user this cart, total and address, and wait for a clear yes. Then call place_order with this confirmation_id."
}
```

**5. Order:** `place_order(confirmation_id="cnzrlnuGlZ7SJEIjwCAZ6Q")` returns `"order_placed": true`.

**6. The same id again:**

```
Nothing new was ordered. This confirmation was already used, for order 398cff12-…
```

## What we did so that an AI uses it well

- **Refusals are sentences, not codes.** The AI reads the reason, and can explain it or try something else.
- **The answers say what comes next.** `next_step` tells the AI to show the preview and wait.
- **An empty search explains itself.** `hidden_dishes` and `hidden_because` say how many dishes were left out and why, so the AI doesn't say "there is nothing" when the truth is "nothing safe for you".
- **Misspelt inputs are refused.** If an AI sends `max_prise: 300`, ignoring it would show dishes that are too expensive. It gets an error instead.
- **Short answers.** A search returns at most 10 restaurants with 5 dishes each, and says how many there were in total.

## What an AI can't do here

- Change the diet, the allergies, the address or the budget. No tool does that, and an AI's key is refused by the website's profile page too.
- Order without a preview, or change the cart after it.
- See another user's cart or orders.
- Read the text that some restaurants planted in their descriptions. We never store it.
- Make more than 120 tool calls a minute for one user.

The reasons and the checks behind this: [safety.md](safety.md).

## Common questions

**Is it only another API?** The web API and the MCP tools call the same functions. The difference is the reader: the API is for our web pages, and MCP is for an AI that has never seen our shop and learns it from the tool descriptions.

**Why does Genie use MCP too, when it runs on the same server?** So that there is one set of rules and no secret shortcut. It also means that our own chat tests the tools every day.

**Why a key, and not "log in with Twiggy"?** A key works in the Claude app and in Claude Code, and it is what the contest's test token needs. The price is that the user has to paste it once.
