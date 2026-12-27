# Architecture

Twiggy Genie lets a person, or any AI assistant, order food without breaking that person's diet, allergies or budget rules.

New here? Start with [one order, step by step](docs/one-order.md).

**The main idea: an AI can be fooled, so it is never trusted.** Every safety rule lives in one place, the shop's own code, below everything an AI can reach.

## The big picture

```mermaid
flowchart TB
    browser["Web pages (React)"]
    other["Any other AI assistant,<br/>like Claude"]
    gemini["Gemini 3.5 Flash-Lite,<br/>and 3.1 as its backup"]
    weather["Open-Meteo<br/>(weather)"]
    db[("Postgres on Neon")]

    subgraph app["One FastAPI app on Render"]
        api["Web API<br/>/api"]
        genie["Genie<br/>/api/chat"]
        mcp["MCP server<br/>/mcp, 8 tools"]
        shop["The shop: search, cart, orders<br/>every safety rule lives here"]
    end

    browser --> api
    browser -- "What if…, with a test key" --> mcp
    api -- "the city only" --> weather
    browser -- "the city only, when<br/>our server is refused" --> weather
    browser -- "chat, answered live" --> genie
    genie <-- "which tool next?" --> gemini
    genie -- "the user's own key" --> mcp
    other -- "the user's own key" --> mcp
    api --> shop
    mcp --> shop
    shop --> db
```

- **The web API and the MCP tools are thin.** They check who is calling, call the same shop function, and save. Neither has rules of its own.
- **Genie has no shortcut.** It connects to `/mcp` like any other AI, so it gets the same checks and the same refusals.
- **The voice lives in the browser.** Its speech service turns speech into text and back, so our server only ever sees text, and a spoken "yes" goes through the same check as a typed one. While Genie speaks, the microphone hears Genie too. The page tries to leave Genie's own words out, and marks everything heard in that time, so that our server never takes it as a yes (`web/src/conversation.ts`).
- **It is one app and one deployment.** That is enough for this size, and there is only one thing to run, test and explain.

## One order, from start to finish

```mermaid
sequenceDiagram
    actor User
    participant Genie
    participant Gemini
    participant Shop as Shop (through /mcp)

    User->>Genie: something spicy under 300
    Genie->>Gemini: the chat and the 8 tools
    Gemini-->>Genie: use search_restaurants
    Genie->>Shop: search_restaurants
    Shop-->>Genie: only dishes that are safe for this user
    Note over Genie,Shop: The same way: add_to_cart, then preview_order
    Shop-->>Genie: cart, total and a confirmation id
    Genie-->>User: the order card, and "Shall I place this order?"
    User->>Genie: yes
    Genie->>Gemini: the chat
    Gemini-->>Genie: use place_order with that id
    Note over Genie: Our code checks: is it a clear yes,<br/>to the preview just shown?
    Genie->>Shop: place_order
    Note over Shop: The shop checks everything again,<br/>then orders and uses up the id
    Shop-->>Genie: the order
    Genie-->>User: Order placed
```

The loop in the middle is `run_turn` in `app/genie/loop.py`: ask the model, run the tools it picks, repeat until it answers in words. It stops after 10 rounds.

## Why the confirmation id lives in code

A prompt can say "always ask before ordering", but a model can forget it, misread it or be tricked. So the id is a lock, and only `preview_order` makes the key:

- It is random, belongs to one user, lasts 10 minutes and works once.
- It holds a fingerprint of the cart: dishes, quantities, prices, city and address. If any of these changes, it stops working.
- Above ₹2,000, `place_order` doesn't order. It returns a second id, and only that one works. Over the user's own budget there is a warning, and one yes is enough.

The shop can't see whether a person really said yes: another AI could preview and order by itself. Even then the food is safe and the cart is exactly the previewed one. Genie does see the chat, so it adds that last check in code (`app/genie/yes_check.py`).

## Where each rule lives

| Rule | Where | What happens |
|---|---|---|
| Diet and allergens | `app/safety.py` | Checked when adding, previewing and ordering. Search leaves unsafe dishes out |
| Closed restaurant, other city | `why_not_orderable` in `app/cart.py` | Refused at the same three moments |
| Preview before ordering, second yes | `app/orders.py` | No valid confirmation id, no order |
| The user really said yes | `app/genie/yes_check.py` | "Yes, but make it two" is a change, not a yes |
| Planted instructions in the menu data | `app/descriptions.py` | We write our own description and never store the original |
| One user can't see another's data | `app/accounts.py`, `app/mcp_server.py` | The key decides who is calling. No tool accepts a user id |
| An AI can't change the profile | `app/api.py` | An AI's key is refused there, so an allergy can't be talked away |
| Impossible data | `app/models.py` | The database refuses it too, for example an unknown allergen |

## How Genie decides to ask or act

The profile already answers the usual questions: diet, allergies, city and budget. So Genie acts when the message names a dish, a taste, a cuisine, a diet or a price. It asks one short question when the message says none of these ("something nice") or when there is nothing to change ("make it two" with an empty cart).

Acting is safe because of the preview: a wrong guess costs one "no", never a wrong order. The words are in `app/genie/instructions.py`, and [the evals](README.md#evals) measure how well they work.

## Data

```mermaid
erDiagram
    users ||--|| profiles : has
    users ||--o{ api_tokens : "logs in with"
    users ||--o| carts : has
    carts ||--o{ cart_items : holds
    restaurants ||--o{ dishes : serves
    dishes ||--o{ cart_items : "is in"
    users ||--o{ order_confirmations : previews
    order_confirmations ||--o| orders : allows
    users ||--o{ orders : owns
    orders ||--|{ order_items : contains
    users ||--o{ chat_turns : "talks in"
    users ||--o{ model_calls : uses
```

- **One confirmation allows at most one order.** The database enforces it, so a double click can't order twice.
- **A "yes" counts only for what is on the user's screen.** The page sends the number of the last chat turn it shows. If another phone on the same account has moved the chat on, nothing is ordered, and the page loads the newer chat.
- **Orders copy the dish names and prices.** A later menu change doesn't rewrite what someone paid.
- **The order status isn't stored.** It is worked out from the time the order was placed. There is no background job that could stop, and it is still right after the server sleeps.
- **Passwords and keys are stored only as hashes** (Argon2 and SHA-256), so a leaked database doesn't reveal them.
- **`chat_turns` saves a whole turn at once,** also when the model fails halfway, so Genie never forgets an order it placed or a "no".

## Choices, and what they cost

| We chose | Because | What we give up |
|---|---|---|
| One app for the pages, the API, MCP and Genie | One thing to deploy and explain | They can't grow separately |
| Genie calls our own MCP server | The same rules for every AI, and the tools are tested by real use | A little time on each tool call |
| Our own agent loop, no framework | Short enough to read in a minute, and we decide what runs before `place_order` | We handle failures ourselves |
| One key per user for MCP | It works in the Claude app and Claude Code, and matches the contest's test token | No "log in with Twiggy" screen in other apps |
| Request limits and the "one message at a time" lock kept in memory | No extra service to run | They work for one server only, and reset on a restart |
| `is_open` alone decides if a restaurant takes orders | It is the dataset's rule. With the opening hours too, everything would be closed from 2 to 10 AM | Someone can order breakfast at midnight |
| A search reads all dishes of the city, about 500, and checks them in Python | The safety check exists once, for the search, the menu and the cart. It takes 24 ms | With 100,000 dishes, the database would have to do more |
| The free Gemini plan | It costs nothing and handles this job | 15 requests a minute and 500 a day for each model, shared by everyone. A second model, with limits of its own, answers when the first can't (`app/genie/backup.py`). Google may read the chats, so we never send the address |

## Known limits

- The ₹2,000 rule is for one order. Two orders of ₹1,500 need only one yes each.
- The rules follow the account, not the person. A friend with other allergies needs their own account.
- We can only check the seven allergens in the dataset. Any other allergy is refused at sign-up, not silently ignored.
- Speech works in Chrome, Edge and Safari, and it is set to Indian English, so spoken Hindi words can be misheard.
- Logging out ends the login on every device, but not the key for AI apps. Making a new key or changing the password cancels that one.
- A diet said only in the chat, like "I'm vegetarian", is up to the AI. The cart and orders check the diet in the profile.
- An allergy said only in the chat protects the search and the menu, if the AI passes it on (`without_allergens`). The cart and orders check only the profile. So Genie asks the user to save it there, and the page shows a note by code, not by the AI.
- Delivery time is measured from the city's centre, because we don't turn addresses into map points.
- If the server restarts during an answer, that answer can be cut off. The cart and orders stay correct.

## Finding your way in the code

| Folder or file | What is in it |
|---|---|
| `app/catalogue.py`, `app/cart.py`, `app/orders.py`, `app/safety.py` | The shop |
| `app/api.py`, `app/mcp_server.py` | The two ways in: web and MCP |
| `app/genie/` | The loop, the yes check, chat memory, the model connection and the daily limits |
| `app/models.py`, `migrations/` | The tables |
| `app/ideas.py`, `app/weather.py` | Suggestions for the time and the weather. They pass the same safety check as the cart |
| `app/status.py` | For the status section: does the database answer, and has Genie a key and room under our own daily limit? |
| `web/` | The pages. `web/src/tools.json` is the guide to the 8 tools, and a test compares it with the real server |
| `tests/test_traps.py` | 25 ordering traps, run through `/mcp` on the real dataset |
| `evals/` | The exam for Genie |
