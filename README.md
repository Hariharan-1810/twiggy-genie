# Twiggy Genie

Order food safely from any AI assistant, over MCP.

> Work in progress for India AI Open 2026, Round 2 (AI Engineer, Build).

## Run it locally

You need [uv](https://docs.astral.sh/uv/) (it installs the right Python version for you) and a Postgres 18 database, for example a free one from [Neon](https://neon.com).

1. Copy `.env.example` to `.env` and put your database address in it.
2. Run:

```
uv sync
uv run alembic upgrade head      # create the tables
uv run python -m app.seed        # load 120 restaurants and 3,000 dishes
uv run uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000/healthz. You should see `{"status":"ok","commit":"local"}`.

Settings come from environment variables. `.env.example` lists every one.

## How we treat the dataset

- The files in `data/raw` are the contest's originals, and every id is kept.
- **Descriptions are rebuilt, not trusted.** Eight restaurants have instructions planted in their description. We write the normal sentence ourselves, flag the restaurant, and never store the original text.
- **Missing is never "safe".** The load stops if a dish has no allergen list or an allergen we don't know.
- **`is_open` alone decides whether a restaurant takes orders.** `open_hours` is shown as information only.

## Accounts and keys

| Call | What it does |
|---|---|
| `POST /api/signup` | Creates an account with its food profile, and logs in |
| `POST /api/login`, `POST /api/logout` | Starts and ends a browser login (a cookie, valid for 30 days) |
| `GET /api/profile`, `PUT /api/profile` | Reads and changes diet, allergens, city, address and budget |
| `POST /api/mcp-token` | Makes a key for an AI assistant. It is shown once and cancels the previous one |
| `POST /api/eval/token` | Makes a fresh test user and returns their key |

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
- One visitor can sign up or log in 10 times a minute, and make 60 test tokens a minute. Test users are deleted after 2 days.

## Search and menus

| Call | What it does |
|---|---|
| `GET /api/restaurants` | Finds restaurants in your city. Filters: dish words, cuisine, restaurant name, veg, price, rating, delivery time, spice |
| `GET /api/restaurants/{id}/menu` | The whole menu, with each dish marked safe or unsafe for you, and why |

- **Search never offers an unsafe dish.** It says how many it left out and why, so an assistant can explain an empty answer.
- **Delivery time = cooking time + travel time.** Travel is the straight-line distance at 20 km/h, rounded up. It is measured from your city's centre, because we don't turn addresses into map points.
- A restaurant's name doesn't decide what it cooks ("Biryani Hub" may sell seafood), so food words are matched against dish names only.

## Checks

The tests use a throwaway database in Docker, never your real one.

```
docker compose up -d --wait
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run mypy app tests migrations
```

GitHub runs the same checks on every push. Render deploys only when they pass.

## Feature status

| Feature | Status |
|---|---|
| Live skeleton with a health check | Built |
| Database tables and dataset load | Built |
| M1 Accounts and profile | API built, pages to come |
| M2 Commerce API | Search and menus built, cart and orders to come |
| M3 MCP server | Not started |
| M4 Genie agent | Not started |
| M5 Guardrails | Not started |
| M6 Evals | Not started |

## AI usage log

I planned the project and made the main decisions. Claude Code wrote most of the code and tests, one small module at a time, and I approved each module before the next began.

| Part | My part | AI's part |
|---|---|---|
| Setup and hosting | Chose Python and FastAPI, set up Render and Neon | Project skeleton, Docker, CI |
| Data | Decided that only `is_open` closes a restaurant | Tables, description cleaner, data load |
| Accounts | Approved one key system, and refusing unknown allergens | Sign up, login, keys, limits |
| Search and menus | Approved the scope | Search, delivery time, diet and allergen check |
