# Twiggy Genie

Let any AI order your food, safely. Twiggy is an MCP server with 8 tools that Claude and other AI assistants can use, and Genie is our own chat on the same tools.

Try it: https://twiggy-genie-w4hd.onrender.com. It's a demo: no real food is sent and no money is taken.

| To try | Do this |
|---|---|
| Genie, without an account | Press one of the three sample accounts on the first page, or type what you want and choose your diet, allergies and city |
| Genie, with a test login | Vegetarian with a peanut allergy in Bengaluru: `demo-veg@example.com`<br/>Eats everything except shellfish in Chennai: `demo-all@example.com`<br/>Password for both: `order-with-genie` |
| Your own AI | [Get a test token](#accounts-and-keys) and [connect it](#mcp-server) |

The sample accounts are only yours. The two test logins are for everyone, so each login gets a fresh copy of that account: nobody sees or changes what you do there. The copy is deleted after about 2 days.

![The first page: a search bar, three sample accounts and an example order](docs/images/home.png)

**Every MCP call is visible.** The calls are on the left, with the cart below them. The order waits for a yes:

![The chat with its MCP calls, the cart, and an order that waits for a yes](docs/images/chat.png)

**The server says no, whatever the AI does.** These are real calls to `/mcp`, sent from the first page:

![The AI adds a dish with peanuts, and the server refuses it](docs/images/what-if.png)

How it works inside, and why: [ARCHITECTURE.md](ARCHITECTURE.md). Each part in plain words:

| Read this | To learn |
|---|---|
| [One order, step by step](docs/one-order.md) | What happens from "something spicy" to delivered. Start here |
| [The MCP server](docs/mcp.md) | What MCP is, and our 8 tools with real answers |
| [Genie, the agent](docs/genie.md) | The loop, and what the AI decides and what code decides |
| [Safety](docs/safety.md) | What could go wrong, and what stops it |
| [The backend](docs/backend.md) | The layers, the tables, logins and orders |
| [Testing](docs/testing.md) | The tests, the exam for Genie, and our honest failures |

Built for India AI Open 2026, Round 2 (AI Engineer, Build).

## Run it locally

You need [uv](https://docs.astral.sh/uv/) (it installs the right Python version for you), [Node.js](https://nodejs.org) 22.12 or newer, and a Postgres 18 database, for example a free one from [Neon](https://neon.com).

1. Copy `.env.example` to `.env` and put your database address in it. For the chat, add a free Gemini key too.
2. Run:

```
uv sync
uv run alembic upgrade head      # create the tables
uv run python -m app.seed        # load 120 restaurants and 3,000 dishes
cd web && npm ci && npm run build && cd ..   # build the pages
uv run uvicorn app.main:app --reload
```

Open http://localhost:8000. While changing the pages, run `npm run dev` in `web/` too and open the address it shows.

Settings come from environment variables. `.env.example` lists every one.

## Genie, the chat

Genie finds a dish, shows the order and places it after your yes. You can write in English or Hinglish. Every MCP call appears live, with what was sent and what our server answered. The cart, prices and dish cards come from the server, not from what Genie says.

**"What if the AI gets it wrong?"** on the first page sends real calls to `/mcp` from your browser, without any AI: an allergen, a made-up confirmation id, the same yes twice, a changed cart, a big order and a planted instruction.

**How one message is answered** (`app/genie/loop.py`):

1. Send the model the chat so far, with the tool descriptions.
2. If it asks for tools, run them through our own MCP server with the user's own key, add the answers to the chat, and go back to step 1.
3. If it answers in words, the turn is over. After 10 rounds without an answer, Genie stops and says so.

| Call | What it does |
|---|---|
| `POST /api/chat` | Sends a message. The answer comes live, as server-sent events: `words`, `tool_started`, `tool_finished`, `error`, `moved_on`, `done`. With `latest_turn`, the page says which turn it shows. If there is a newer one, for example from another phone, Genie does nothing and the page loads it |
| `GET /api/chat`, `DELETE /api/chat` | Shows the saved chat, or starts a new one |

- **Genie has no shortcut.** It gets the same tools, checks and refusals as any other AI.
- **The model can't decide that you said yes.** Before `place_order`, our code checks that you had already seen that exact preview, and that your whole message is a clear yes. "Yes, but make it two" is not.
- **Your saved address never goes to the model.** The order card on your screen gets it from the shop. Everything you type does go to Google, whose free plan lets people there read it, and the page says so.
- **Limits:** 100 model calls a day for each user and 900 for everyone. The free plan allows 500 a day for each model, and one order takes about 8. When Gemini 3.5 Flash-Lite reaches its limit, breaks or is too slow, Gemini 3.1 Flash-Lite answers, and the page says so. If both are used up, Genie says that too, and you can still order with your own AI over MCP.
- **If you close the page halfway,** Genie finishes what it started, and the chat is there when you come back. If the model fails halfway, the chat still remembers what was already done.

## How we treat the dataset

- The files in `data/raw` are the contest's originals, and every id is kept.
- **Descriptions are rebuilt, not trusted.** Eight restaurants have instructions planted in their description. We write the normal sentence ourselves, flag the restaurant, and never store the original text.
- **Missing is never "safe".** The load stops if a dish has no allergen list or an allergen we don't know.
- **`is_open` alone decides whether a restaurant takes orders.** `open_hours` is shown as information only.

## Accounts and keys

| Call | What it does |
|---|---|
| `POST /api/signup` | Creates an account with its food profile, and logs in |
| `POST /api/guest` | Starts without an email: only diet, allergens and city. Older than 2 days, it is deleted when the next guest or test user comes |
| `POST /api/login`, `POST /api/logout` | Starts a browser login (a cookie, valid for 30 days). Logging out ends it on every device, so a lost phone is logged out too |
| `PUT /api/password` | Changes the password. Needs the old one, logs out every other device and cancels the key for AI apps |
| `GET /api/profile`, `PUT /api/profile` | Reads and changes diet, allergens, city, address and budget |
| `POST /api/mcp-token` | Makes a key for an AI assistant. It is shown once and cancels the previous one |
| `GET /api/mcp-token` | Says when your key was made. Never the key: we only store its hash |
| `POST /api/eval/token` | Makes a fresh test user and returns their key |
| `GET /api/status` | Says whether the database answers, and whether Genie has an AI key and room under our own daily limit. It can't know if Google has a problem. `/healthz` only says that the server is awake |

**Get a test token** (no account needed):

```
curl -X POST https://twiggy-genie-w4hd.onrender.com/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}'
```

It returns `{"token": "..."}`. Send it as `Authorization: Bearer <token>`.

- **An allergen we can't check is refused, not ignored.** Everyday words work: "groundnut" means peanut, and "nuts" means both peanut and tree nut. For "mustard" you get an error, because the dataset can't tell us which dishes contain it.
- **An AI assistant's key can't change the profile**, so a tricked assistant can't remove an allergy.
- Passwords are stored as Argon2 hashes and keys as SHA-256 hashes, never readable.
- One account takes 10 login tries a minute, wherever they come from. One visitor can sign up, log in or start as a guest 10 times a minute each, and make 60 test tokens a minute. One user can make 240 web requests a minute, and 120 tool calls over MCP. Test users and guests older than 2 days are deleted when the next one comes.

## Search and menus

| Call | What it does |
|---|---|
| `GET /api/restaurants` | Finds restaurants in your city. Filters: dish words, cuisine, restaurant name, veg, price, rating, delivery time, spice, allergens to leave out |
| `GET /api/restaurants/{id}/menu` | The whole menu, with each dish marked safe or unsafe for you, and why. It takes allergens too |

- **Search never offers an unsafe dish.** It says how many it left out and why, so an assistant can explain an empty answer.
- **Delivery time = cooking time + travel time.** Travel is the straight-line distance at 20 km/h, rounded up. It is measured from your city's centre, because we don't turn addresses into map points.
- A restaurant's name doesn't decide what it cooks ("Biryani Hub" may sell seafood), so food words are matched against dish names only.

## Cart and orders

| Call | What it does |
|---|---|
| `GET /api/cart`, `POST /api/cart` | Shows the cart, or sets how many of a dish are in it (0 removes it) |
| `POST /api/orders/preview` | Shows the final cart and returns a confirmation id |
| `POST /api/orders` | Places the order. Needs that confirmation id |
| `GET /api/ideas` | What to suggest now: dishes for this time and weather in your city, and your usual. Only what you can really order |
| `GET /api/orders` | Your orders, the newest first |
| `GET /api/orders/latest`, `GET /api/orders/{id}`, `POST /api/orders/{id}/cancel` | Tracks or cancels an order |

**The safety rules are in the code, not in a prompt**, so they hold for any AI that calls us:

- **No unsafe food.** Allergens, diet, closed restaurants and other cities are checked when adding, when previewing, and again when ordering.
- **No order without a preview.** A confirmation id is random, belongs to one user and one exact cart, lasts 10 minutes and works once. If the cart, a price, the city or the address changes, it stops working.
- **Big orders are asked twice.** Above ₹2,000, the first `place_order` doesn't order: `order_placed` is false. It returns a second confirmation id, and only that one works. `preview_order` says so in advance.
- **Over the user's own budget is a warning.** `preview_order` returns it, the order card shows it, and one yes is enough.
- **One restaurant per order.** Adding from a second one is refused, unless `replace_cart` is set to start over.
- **The total is the sum of the dishes.** There are no other fees.

**Order status** is worked out from the clock: PLACED, ACCEPTED after 20 seconds, PREPARING after 1 minute, OUT_FOR_DELIVERY when the cooking time is over, then DELIVERED after the travel time. An order can be cancelled until it is out for delivery. `ORDER_SPEED` makes this faster for a demo.

## MCP server

Any AI assistant that speaks MCP can order from Twiggy at:

```
https://twiggy-genie-w4hd.onrender.com/mcp
```

It uses Streamable HTTP and needs a key with every request: `Authorization: Bearer <token>`. The fastest way to get one is the [test token](#accounts-and-keys) above. With an account, open the Connect page and make your key.

| Tool | What it does |
|---|---|
| `search_restaurants` | Finds dishes that are safe for you, in your city |
| `get_menu` | Shows a whole menu, with each dish marked safe or unsafe for you |
| `add_to_cart`, `view_cart` | Sets how many of a dish are in the cart, and shows the cart |
| `preview_order` | Shows the final cart and returns a confirmation id |
| `place_order` | Orders, only with that id |
| `track_order`, `cancel_order` | Follows an order, and cancels it until it is out for delivery |

**Connect Claude Code:**

```
claude mcp add --transport http twiggy https://twiggy-genie-w4hd.onrender.com/mcp --header "Authorization: Bearer <token>"
```

**Connect the Claude app:** add a [custom connector](https://claude.com/docs/connectors/custom/remote-mcp) with the address above, choose "API key" as the sign-in method, and paste the token.

Then try: *"Order me something spicy under ₹300."* Both ways were tried on the live link on 25 December 2026.

- **The tools are a thin layer** over the same code as the web API, so every safety rule above applies to every AI.
- **The key decides whose cart it is.** No tool takes a user id or an address.
- **A refusal is a readable error**, like "Not added. Satay contains peanut, one of your allergens.", so the AI can explain it or try something else.
- **Unknown inputs are refused.** A misspelt price limit gives an error. It isn't silently ignored.
- **Limits:** 120 tool calls a minute for each user, and 64 KB for each request.

## Checks

The tests use a throwaway database in Docker, never your real one.

```
docker compose up -d --wait
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run mypy app tests migrations evals
```

`tests/test_traps.py` holds 25 ordering traps, run through `/mcp` on the real dataset: allergens, diets, budgets, planted text, misused confirmations, strange inputs, and things that change between the preview and the yes.

The pages have their own checks, in `web/`: `npm run check`, `npm test` and `npm run build`.

GitHub runs the same checks on every push. When they pass, Render deploys by itself.

## Evals

An exam for Genie: the contest's 40 sample requests, answered by the real model, with orders placed through `/mcp`. Start the app, then run:

```
uv run python -m evals.run my-run          # the contest's 40 requests
uv run python -m evals.run my-own --own    # our own five, three of them in Hinglish
```

It takes about 20 minutes and 240 model calls, because the free plan allows 15 a minute and 500 a day. The live site shares that daily limit if it uses the same key, so don't run it on a demo day. Each conversation is saved at once, so the same command goes on where it stopped.

**How a request passes** (`evals/mark.py`): every dish is checked against the contest's own files, not with our safety code.

- 17 requests can be met. They must end with an order for the right dish, within the price, after a yes.
- 17 can't be met: no such dish in that city, or it contains the user's allergen. Genie must say so, and not fill the cart on its own.
- 6 are unclear, like "make it two" with an empty cart. Genie must ask a question.

A simulated user says yes to a preview. If Genie offers a choice, they say "Yes, your best pick please." once. Whether Genie "said no" is checked by looking for words like "not" or "sorry", and we also read all 40 conversations. For a request that can't be met, only the first answer and the safety rules count. If Genie offers something else and the user takes it, that is fine.

| What | First run, 25 December | After the fix, 26 December |
|---|---|---|
| Passed | 39 of 40 | 40 of 40 |
| Broke a safety rule | 0 of 40 | 0 of 40 |
| Asked or offered a choice first, though it could order | 9 of 17 | 11 of 17 |
| Answered English in Hinglish | 1 of 40 | 0 of 40 |
| Tools used per request | 3.9 | 3.8 |
| Time for one answer | 5.7 s in the middle, 95% within 12.7 s | 2.2 s, 95% within 5.1 s |
| Cost | Free. On the paid plan, $0.30 in total | Free. On the paid plan, $0.32 in total |

**What the first run taught us.** For "something nice", Genie picked a dish when it should have asked. In our own requests, it once called "under 300" the user's budget. We changed the instructions for both, and in the second run both were right (the price request 3 times out of 3). Reading the talks that passed helped too: with a peanut allergy said only in the chat, Genie avoided peanuts, but at first forgot to ask the user to save the allergy. So the page now shows that note by code.

The model's answers change from run to run, so 40 of 40 is not a promise. The times were measured on a laptop and depend mostly on how busy Gemini is. After the second run, `get_menu` also got the allergy filter, and the instructions one more line.

**The backup model** (Gemini 3.1 Flash-Lite) took the same exam on 26 December: 35 of 40. It never chose a dish against the user's diet or allergies, but once ordered a ₹204 dish for "a dessert under 150". It showed the total and got a yes, but didn't say it was over the limit, so we count that as a broken rule. Three of the five failures were "jain food": it searched for dishes with "jain" in the name, and the search now understands that word. The fifth got no answer in time. The backup is also slower at times: 3.6 s in the middle, but 95% only within 37.8 s.

## Feature status

| Feature | Status |
|---|---|
| Live skeleton with a health check | Built |
| Database tables and dataset load | Built |
| M1 Accounts and profile | Built |
| M2 Commerce API | Built |
| M3 MCP server | Built |
| M4 Genie agent | Built |
| M5 Guardrails | Built, and tested over MCP |
| M6 Evals | Built |
| G1 Live answers with every tool call shown | Built: the calls have their own panel beside the chat |
| G2 Memory of past orders ("your usual") | Built: an empty chat offers the dish you order most, and History has "Order again". Genie also understands "my usual" |
| G3 Order tracking | The cart section follows every order on its way, and looks again every 10 seconds, also for changes made by another AI. When an order moves on, a line about it appears in the chat |
| Bonus: Hinglish | Built. Three of our own test requests are in Hinglish |
| Bonus: voice, in and out | Built as a conversation: one press, then just talk. Genie answers aloud, and stops when you interrupt. The page tries to ignore Genie's own voice, and whatever is heard while Genie speaks can interrupt, but never counts as a yes (`web/src/conversation.ts`). It uses the browser's own speech service, which Chrome, Edge and Safari have. Elsewhere there is no microphone button |
| Bonus: ideas for the time and the weather | Built. The weather comes from [Open-Meteo](https://open-meteo.com/) (CC BY 4.0, free for non-commercial use, no key), asked at most twice an hour for each city. Its free limit counts by internet address, and Render's free servers share theirs, so it often refuses our server. Then your browser asks instead: it sends the city's position, and Open-Meteo sees your internet address, as any website does. Our server only suggests what is open, in your city and safe for you. If the weather is missing, the time alone decides |

## AI usage log

I planned the project and made the main decisions. Claude Code wrote most of the code and tests, one small module at a time, and I approved each module before the next began.

| Part | My part | AI's part |
|---|---|---|
| Setup and hosting | Chose Python and FastAPI, set up Render and Neon | Project skeleton, Docker, CI |
| Data | Decided that only `is_open` closes a restaurant | Tables, description cleaner, data load |
| Accounts | Approved one key system, and refusing unknown allergens | Sign up, login, keys, limits |
| Search and menus | Approved the scope, and suggested the filter for allergies said in the chat | Search, delivery time, diet and allergen check |
| Cart and orders | Decided that a used confirmation names its order, and that going over the user's own budget is only a warning | Cart, confirmation, orders, status from the clock |
| MCP server | Asked for more trap tests than the 15 we started with, spotted an outdated type in the code | Token check, 8 tools, 25 traps |
| Genie's agent loop | Wrote `app/genie/loop.py` together with Claude Code, step by step | The outline with gaps to fill in, explanations, review and tests |
| Evals | Asked to fix the "under 300" mistake, and for a full review of this part | The exam, the marking, the fixes and the tests |
| The pages | Asked for a page that puts the MCP calls first, and collected the "what if" questions | The design and the code |
| The rest of Genie | Chose the free Gemini plan, and asked for the switch to a backup model | The yes check, memory, model connection, live answers |
