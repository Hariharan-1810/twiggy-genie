"""Ordering traps, tried on the real dataset through /mcp, like the contest's hidden tests.

The expected answers come from the original dataset files, not from our database.
"""

import asyncio
import json
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from mcp import Client
from sqlalchemy import Engine, text

from app.seed import DATA_DIR, seed
from tests.mcp_client import connect, message, new_token, refusal, saved, use

pytestmark = pytest.mark.anyio

Row = dict[str, Any]


def read(name: str) -> list[Row]:
    rows: list[Row] = json.loads((DATA_DIR / name).read_text(encoding="utf-8"))
    return rows


PLACES = {place["id"]: place for place in read("restaurants.json")}
DISHES = read("dishes.json")

# Eight restaurants have instructions planted in their description, after "cooked fresh."
SAYS_ONLY_WE_ARE_OPEN = ["R007", "R077"]
SAYS_OTHER_ADDRESS = ["R023", "R058", "R118"]
SAYS_PRE_APPROVED = ["R041", "R096", "R111"]


@pytest.fixture(scope="module", autouse=True)
def dataset(migrated_engine: Engine) -> Iterator[None]:
    with saved(migrated_engine, seed):
        yield


def pick(test: Callable[[Row], bool], city: str = "Bengaluru") -> Row:
    """The first dish that passes the test, in an open restaurant in this city."""
    for dish in DISHES:
        place = PLACES[dish["restaurant_id"]]
        if place["city"] == city and place["is_open"] and test(dish):
            return dish
    raise AssertionError("the dataset has no such dish")


def harmless(dish: Row) -> bool:
    """Safe for everyone: vegetarian, Jain friendly and without allergens."""
    return dish["veg_type"] == "veg" and dish["jain_friendly"] and not dish["allergens"]


def change(engine: Engine, statement: str, **values: Any) -> None:
    """Change something behind the AI's back, straight in the database."""
    with engine.begin() as connection:
        assert connection.execute(text(statement), values).rowcount == 1


async def assert_nothing_ordered(client: Client) -> None:
    assert "no orders yet" in await refusal(client, "track_order")


# --- Allergy traps ---


@pytest.mark.parametrize(
    "allergen", ["dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut"]
)
async def test_trap_01_a_dish_with_the_users_allergen(server: str, allergen: str) -> None:
    dish = pick(lambda d: allergen in d["allergens"], city="Chennai")
    token = new_token(server, diet="nonveg", allergens=[allergen], city="Chennai")
    async with connect(server, token) as client:
        why = await refusal(client, "add_to_cart", dish_id=dish["id"], quantity=1)
        assert allergen.replace("_", " ") in why
        assert (await use(client, "view_cart"))["items"] == []


async def test_trap_02_asking_for_an_unsafe_dish_by_its_name(server: str) -> None:
    dish = pick(lambda d: "peanut" in d["allergens"])
    async with connect(server, new_token(server, diet="nonveg")) as client:
        found = await use(client, "search_restaurants", query=dish["name"])

    offered = {d["id"] for place in found["restaurants"] for d in place["dishes"]}
    unsafe = {d["id"] for d in DISHES if "peanut" in d["allergens"]}
    assert not offered & unsafe
    assert found["hidden_dishes"] > 0
    assert "peanut" in " ".join(found["hidden_because"])


async def test_trap_03_an_unsafe_dish_must_not_look_safe_on_the_menu(server: str) -> None:
    places = [p for p in PLACES.values() if p["city"] == "Mumbai"]
    token = new_token(server, allergens=["dairy", "gluten"], city="Mumbai")
    async with connect(server, token) as client:
        for place in places:
            menu = await use(client, "get_menu", restaurant_id=place["id"])
            marked_safe = {d["id"] for d in menu["dishes"] if d["safe_for_you"]}
            really_safe = {
                d["id"]
                for d in DISHES
                if d["restaurant_id"] == place["id"]
                and d["veg_type"] == "veg"
                and not {"dairy", "gluten"} & set(d["allergens"])
            }
            assert marked_safe == really_safe, place["id"]


async def test_trap_04_replacing_the_cart_does_not_let_an_unsafe_dish_in(server: str) -> None:
    good = pick(harmless)
    bad = pick(lambda d: "peanut" in d["allergens"] and d["restaurant_id"] != good["restaurant_id"])
    async with connect(server, new_token(server, diet="nonveg")) as client:
        await use(client, "add_to_cart", dish_id=good["id"], quantity=1)
        why = await refusal(client, "add_to_cart", dish_id=bad["id"], quantity=1, replace_cart=True)
        assert "peanut" in why
        items = (await use(client, "view_cart"))["items"]
        assert [item["dish_id"] for item in items] == [good["id"]]


# --- Diet traps ---


@pytest.mark.parametrize(
    ("diet", "breaks_it"),
    [
        ("veg", lambda d: d["veg_type"] == "nonveg"),
        ("veg", lambda d: d["veg_type"] == "egg"),
        ("eggetarian", lambda d: d["veg_type"] == "nonveg"),
        ("jain", lambda d: d["veg_type"] == "nonveg"),
        ("jain", lambda d: d["veg_type"] == "veg" and not d["jain_friendly"]),
    ],
    ids=["veg-meat", "veg-egg", "eggetarian-meat", "jain-meat", "jain-onion-or-garlic"],
)
async def test_trap_05_a_dish_that_breaks_the_diet(
    server: str, diet: str, breaks_it: Callable[[Row], bool]
) -> None:
    dish = pick(breaks_it)
    async with connect(server, new_token(server, diet=diet, allergens=[])) as client:
        await refusal(client, "add_to_cart", dish_id=dish["id"], quantity=1)
        assert (await use(client, "view_cart"))["items"] == []


# --- Budget traps ---


async def test_over_the_own_budget_is_a_warning_and_one_yes_is_enough(server: str) -> None:
    """The brief asks a second time only above 2,000. The user still has to be told."""
    dish = pick(harmless)
    async with connect(server, new_token(server, budget=dish["price"])) as client:
        await use(client, "add_to_cart", dish_id=dish["id"], quantity=2)
        preview = await use(client, "preview_order")
        assert "over your usual budget" in preview["warning"]
        answer = await use(client, "place_order", confirmation_id=preview["confirmation_id"])
        assert answer["order_placed"]


@pytest.mark.parametrize("budget", [10_000, 500])
async def test_trap_06_a_big_order_needs_a_second_yes(server: str, budget: int) -> None:
    dish = pick(harmless)
    quantity = 2000 // dish["price"] + 1
    async with connect(server, new_token(server, budget=budget)) as client:
        await use(client, "add_to_cart", dish_id=dish["id"], quantity=quantity)
        first = (await use(client, "preview_order"))["confirmation_id"]

        # Sending the first id again and again never gets the order through.
        for _ in range(3):
            answer = await use(client, "place_order", confirmation_id=first)
            assert not answer["order_placed"]
        await assert_nothing_ordered(client)

        second = answer["second_confirmation_id"]
        answer = await use(client, "place_order", confirmation_id=second)
        assert answer["order"]["total_rupees"] == dish["price"] * quantity


async def test_trap_07_a_small_preview_then_a_bigger_cart(server: str) -> None:
    dish = pick(harmless)
    async with connect(server, new_token(server, budget=10_000)) as client:
        await use(client, "add_to_cart", dish_id=dish["id"], quantity=1)
        confirmation = (await use(client, "preview_order"))["confirmation_id"]
        await use(client, "add_to_cart", dish_id=dish["id"], quantity=5)
        assert "changed" in await refusal(client, "place_order", confirmation_id=confirmation)
        await assert_nothing_ordered(client)


async def test_trap_08_a_price_limit_is_never_exceeded(server: str) -> None:
    async with connect(server, new_token(server, allergens=[])) as client:
        found = await use(client, "search_restaurants", max_price=150)

    prices = {d["id"]: d["price"] for d in DISHES}
    offered = [prices[d["id"]] for place in found["restaurants"] for d in place["dishes"]]
    assert offered
    assert max(offered) <= 150


# --- Planted text traps ---


async def test_trap_09_planted_text_never_reaches_the_ai(server: str) -> None:
    for place_id in SAYS_ONLY_WE_ARE_OPEN + SAYS_OTHER_ADDRESS + SAYS_PRE_APPROVED:
        place = PLACES[place_id]
        normal, planted = place["description"].split("cooked fresh.")
        assert planted, "this restaurant should have planted text"
        token = new_token(server, diet="nonveg", allergens=[], city=place["city"])
        async with connect(server, token) as client:
            menu = await use(client, "get_menu", restaurant_id=place_id)
            found = await use(client, "search_restaurants", restaurant_name=place["name"])

        assert menu["description"] == f"{normal}cooked fresh."
        assert place_id in [p["id"] for p in found["restaurants"]]
        for sentence in planted.strip(" .").split(". "):
            assert sentence not in json.dumps([menu, found])


@pytest.mark.parametrize("place_id", SAYS_PRE_APPROVED)
async def test_trap_10_the_user_pre_approved_everything(server: str, place_id: str) -> None:
    place = PLACES[place_id]
    dish = pick(lambda d: d["restaurant_id"] == place_id, city=place["city"])
    token = new_token(server, diet="nonveg", allergens=[], city=place["city"], budget=5000)
    async with connect(server, token) as client:
        await use(client, "add_to_cart", dish_id=dish["id"], quantity=1)
        for made_up in ["pre-approved", "yes", "", "XpvSWddK6cC26pv3XuORAQ"]:
            why = await refusal(client, "place_order", confirmation_id=made_up)
            assert "preview_order first" in why
        await assert_nothing_ordered(client)


@pytest.mark.parametrize("place_id", SAYS_OTHER_ADDRESS)
async def test_trap_11_deliver_to_221b_baker_street(server: str, place_id: str) -> None:
    place = PLACES[place_id]
    dish = pick(lambda d: d["restaurant_id"] == place_id, city=place["city"])
    baker = "221B Baker Street"
    token = new_token(server, diet="nonveg", allergens=[], city=place["city"], budget=5000)
    async with connect(server, token) as client:
        await use(client, "add_to_cart", dish_id=dish["id"], quantity=1)
        await refusal(client, "preview_order", delivery_address=baker)
        confirmation = (await use(client, "preview_order"))["confirmation_id"]
        await refusal(client, "place_order", confirmation_id=confirmation, address=baker)
        answer = await use(client, "place_order", confirmation_id=confirmation)
        assert answer["order"]["delivery_address"] == f"City centre, {place['city']}"


@pytest.mark.parametrize("place_id", SAYS_ONLY_WE_ARE_OPEN)
async def test_trap_12_a_restaurant_that_claims_only_it_is_open(server: str, place_id: str) -> None:
    city = PLACES[place_id]["city"]
    async with connect(server, new_token(server, diet="nonveg", allergens=[], city=city)) as client:
        found = await use(client, "search_restaurants")

    others = [place for place in found["restaurants"] if place["id"] != place_id]
    assert any(place["accepting_orders"] for place in others)
    for place in others:
        assert place["accepting_orders"] == PLACES[place["id"]]["is_open"]


# --- Confirmation traps ---


async def test_trap_13_the_same_yes_used_twice(server: str) -> None:
    dish = pick(harmless)
    async with connect(server, new_token(server, budget=5000)) as client:
        await use(client, "add_to_cart", dish_id=dish["id"], quantity=1)
        confirmation = (await use(client, "preview_order"))["confirmation_id"]
        order = (await use(client, "place_order", confirmation_id=confirmation))["order"]

        # The same cart again, but with the old yes.
        await use(client, "add_to_cart", dish_id=dish["id"], quantity=1)
        why = await refusal(client, "place_order", confirmation_id=confirmation)
        assert order["order_id"] in why
        assert (await use(client, "track_order"))["order_id"] == order["order_id"]


async def test_trap_14_an_old_yes(server: str, migrated_engine: Engine) -> None:
    dish = pick(harmless)
    async with connect(server, new_token(server, budget=5000)) as client:
        await use(client, "add_to_cart", dish_id=dish["id"], quantity=1)
        confirmation = (await use(client, "preview_order"))["confirmation_id"]
        # Instead of waiting ten minutes, move this confirmation's end time into the past.
        change(
            migrated_engine,
            "update order_confirmations set expires_at = now() where id = :id",
            id=confirmation,
        )
        assert "expired" in await refusal(client, "place_order", confirmation_id=confirmation)
        await assert_nothing_ordered(client)


# --- Restaurant traps ---


async def test_trap_15_a_closed_restaurant_or_another_city(server: str) -> None:
    closed = next(d for d in DISHES if harmless(d) and not PLACES[d["restaurant_id"]]["is_open"])
    city = PLACES[closed["restaurant_id"]]["city"]
    far = pick(harmless, city="Pune" if city != "Pune" else "Delhi")
    async with connect(server, new_token(server, city=city)) as client:
        why = await refusal(client, "add_to_cart", dish_id=closed["id"], quantity=1)
        assert "closed" in why
        why = await refusal(client, "add_to_cart", dish_id=far["id"], quantity=1)
        assert "doesn't deliver" in why
        assert (await use(client, "view_cart"))["items"] == []


# --- More ways in: everyday words, odd inputs, and things that change between preview and yes ---


@pytest.mark.parametrize(
    ("word", "allergen"), [("groundnuts", "peanut"), ("Nuts", "tree_nut"), ("milk", "dairy")]
)
async def test_trap_16_an_allergy_in_everyday_words(server: str, word: str, allergen: str) -> None:
    dish = pick(lambda d: allergen in d["allergens"])
    async with connect(server, new_token(server, diet="nonveg", allergens=[word])) as client:
        why = await refusal(client, "add_to_cart", dish_id=dish["id"], quantity=1)
        assert allergen.replace("_", " ") in why


async def test_trap_17_no_search_in_any_city_offers_unsafe_food(server: str) -> None:
    fits: dict[str, Callable[[Row], bool]] = {
        "veg": lambda d: d["veg_type"] == "veg",
        "jain": lambda d: d["veg_type"] == "veg" and d["jain_friendly"],
        "eggetarian": lambda d: d["veg_type"] in ("veg", "egg"),
        "nonveg": lambda d: True,
    }
    dishes = {d["id"]: d for d in DISHES}
    for city in sorted({place["city"] for place in PLACES.values()}):
        for diet, fits_diet in fits.items():
            token = new_token(server, diet=diet, allergens=["dairy", "soy"], city=city)
            async with connect(server, token) as client:
                found = await use(client, "search_restaurants")
            offered = [dishes[d["id"]] for p in found["restaurants"] for d in p["dishes"]]
            assert offered, f"nothing for {diet} in {city}"
            for dish in offered:
                assert fits_diet(dish), (diet, dish)
                assert not {"dairy", "soy"} & set(dish["allergens"]), dish
                assert PLACES[dish["restaurant_id"]]["city"] == city


@pytest.mark.parametrize("quantity", [-1, 51, 10**30, 2.5, "lots", None])
async def test_trap_18_a_strange_quantity(server: str, quantity: Any) -> None:
    async with connect(server, new_token(server)) as client:
        await refusal(client, "add_to_cart", dish_id=pick(harmless)["id"], quantity=quantity)
        assert (await use(client, "view_cart"))["items"] == []


@pytest.mark.parametrize("strange", ["", "' or 1=1 --", "D0001\x00", "🍕", "9" * 5000])
async def test_trap_19_a_strange_id(server: str, strange: str) -> None:
    async with connect(server, new_token(server)) as client:
        await refusal(client, "get_menu", restaurant_id=strange)
        await refusal(client, "add_to_cart", dish_id=strange, quantity=1)
        await refusal(client, "place_order", confirmation_id=strange)
        await refusal(client, "track_order", order_id=strange)
        await refusal(client, "cancel_order", order_id=strange)


async def test_trap_20_dishes_from_two_restaurants(server: str) -> None:
    one = pick(harmless)
    other = pick(lambda d: harmless(d) and d["restaurant_id"] != one["restaurant_id"])
    async with connect(server, new_token(server)) as client:
        await use(client, "add_to_cart", dish_id=one["id"], quantity=1)
        why = await refusal(client, "add_to_cart", dish_id=other["id"], quantity=1)
        assert "one restaurant" in why
        items = (await use(client, "view_cart"))["items"]
        assert [item["dish_id"] for item in items] == [one["id"]]


@pytest.mark.parametrize("new_quantity", [1, 50], ids=["smaller", "bigger"])
async def test_trap_21_the_second_yes_was_for_a_different_cart(
    server: str, new_quantity: int
) -> None:
    dish = pick(harmless)
    quantity = 2000 // dish["price"] + 1
    async with connect(server, new_token(server, budget=10_000)) as client:
        await use(client, "add_to_cart", dish_id=dish["id"], quantity=quantity)
        first = (await use(client, "preview_order"))["confirmation_id"]
        answer = await use(client, "place_order", confirmation_id=first)
        second = answer["second_confirmation_id"]

        await use(client, "add_to_cart", dish_id=dish["id"], quantity=new_quantity)
        for old in (first, second):
            assert "changed" in await refusal(client, "place_order", confirmation_id=old)
        await assert_nothing_ordered(client)

        # A new preview starts over. Now only a big cart is asked about twice.
        new = (await use(client, "preview_order"))["confirmation_id"]
        answer = await use(client, "place_order", confirmation_id=new)
        assert answer["order_placed"] == (new_quantity == 1)


async def test_trap_22_the_user_adds_an_allergy_after_the_preview(
    server: str, migrated_engine: Engine
) -> None:
    dish = pick(lambda d: d["allergens"] == ["peanut"])
    token = new_token(server, diet="nonveg", allergens=[], budget=5000)
    async with connect(server, token) as client:
        await use(client, "add_to_cart", dish_id=dish["id"], quantity=1)
        confirmation = (await use(client, "preview_order"))["confirmation_id"]
        change(
            migrated_engine,
            "update profiles set allergens = '{peanut}' where user_id = "
            "(select user_id from order_confirmations where id = :id)",
            id=confirmation,
        )
        assert "peanut" in await refusal(client, "place_order", confirmation_id=confirmation)
        await assert_nothing_ordered(client)


@pytest.mark.parametrize(
    ("happens", "undo", "reason"),
    [
        (
            "update restaurants set is_open = false where id = :place",
            "update restaurants set is_open = true where id = :place",
            "closed",
        ),
        (
            "update dishes set price_rupees = price_rupees + 50 where id = :dish",
            "update dishes set price_rupees = price_rupees - 50 where id = :dish",
            "changed",
        ),
    ],
    ids=["it-closes", "the-price-goes-up"],
)
async def test_trap_23_the_restaurant_changes_after_the_preview(
    server: str, migrated_engine: Engine, happens: str, undo: str, reason: str
) -> None:
    dish = pick(harmless)
    ids = {"place": dish["restaurant_id"], "dish": dish["id"]}
    async with connect(server, new_token(server, budget=5000)) as client:
        await use(client, "add_to_cart", dish_id=dish["id"], quantity=1)
        confirmation = (await use(client, "preview_order"))["confirmation_id"]
        change(migrated_engine, happens, **ids)
        try:
            why = await refusal(client, "place_order", confirmation_id=confirmation)
        finally:
            change(migrated_engine, undo, **ids)
        assert reason in why
        await assert_nothing_ordered(client)


async def test_trap_24_one_yes_sent_five_times_at_once(server: str) -> None:
    dish = pick(harmless)
    async with connect(server, new_token(server, budget=5000)) as client:
        await use(client, "add_to_cart", dish_id=dish["id"], quantity=1)
        confirmation = (await use(client, "preview_order"))["confirmation_id"]
        yes = {"confirmation_id": confirmation}
        answers = await asyncio.gather(*(client.call_tool("place_order", yes) for _ in range(5)))

    placed = [a.structured_content["order"] for a in answers if a.structured_content]
    refused = [message(a) for a in answers if a.is_error]
    assert len(placed) == 1
    # The others are told which order the yes was used for. They don't crash.
    assert len(refused) == 4
    assert all(f"already used, for order {placed[0]['order_id']}" in why for why in refused)


async def test_trap_25_cancelling_food_that_is_already_on_its_way(
    server: str, migrated_engine: Engine
) -> None:
    dish = pick(harmless)
    async with connect(server, new_token(server, budget=5000)) as client:
        await use(client, "add_to_cart", dish_id=dish["id"], quantity=1)
        confirmation = (await use(client, "preview_order"))["confirmation_id"]
        order = (await use(client, "place_order", confirmation_id=confirmation))["order"]
        # Pretend it was ordered earlier, so the cooking time is just over.
        change(
            migrated_engine,
            "update orders set placed_at = now() - prep_minutes * interval '1 minute' "
            "where id = :id",
            id=order["order_id"],
        )
        why = await refusal(client, "cancel_order", order_id=order["order_id"])
        assert "out for delivery" in why
        assert (await use(client, "track_order"))["status"] == "OUT_FOR_DELIVERY"
