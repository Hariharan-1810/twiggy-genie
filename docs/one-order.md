# One order, step by step

We follow one message through every part of the product. The user is vegetarian, allergic to peanuts, in Bengaluru, with a budget of ₹500. The dish, prices and answers are real.

> **User:** order me something spicy under 300

## Part 1: from the message to the question

**1. The page sends the message** to `POST /api/chat`, with the number of the last chat turn that it shows. *(`web/src/Chat.tsx`)*

**2. The server checks** who is calling, whether they have calls left, and whether their screen is up to date. Then it loads the last turns of the chat. *(`app/genie/api.py`, `chat.py`)*

**3. Genie connects to `/mcp`** with the user's own key, and gets the list of 8 tools. *(`app/genie/tools.py`)*

**4. The model reads the message** and decides: this is clear enough, so search. It asks for:

```
search_restaurants(min_spice=4, max_price=300)
```

"Spicy" became 4 or more because the tool's description says so. The diet and the allergy aren't in the call. The server knows them already.

**5. The shop searches.** It takes the dishes in Bengaluru that fit, and leaves out everything that isn't vegetarian or contains peanuts. The answer says how many were left out, and why. *(`app/catalogue.py`, `app/safety.py`)*

**6. The model picks one** and asks for `add_to_cart(dish_id="D2114")`. The shop checks the dish again, and puts it in the cart. *(`app/cart.py`)*

**7. The model asks for `preview_order()`.** The shop checks the whole cart once more, takes a fingerprint of it, and creates the confirmation id. *(`app/orders.py`)*

**8. The page shows the order card.** The dish, the total and the address come from the shop, not from the model's words. Genie asks:

> **Genie:** 1 Mysore Masala Dosa for ₹272, in about 20 minutes. Shall I place this order?

All of this appears live. The panel on the left shows each tool call, with what was sent and what came back.

## Part 2: from the yes to the order

> **User:** yes

**9. The model asks for `place_order`** with the confirmation id.

**10. Our code stops for a moment.** Is this id from the preview in Genie's last reply? Is the message a yes and nothing more? Both are true, so the call goes through. *(`app/genie/yes_check.py`)*

**11. The shop trusts nobody and checks everything again:**

- Does the id exist, belong to this user, and is it unused and younger than 10 minutes?
- Is the cart still exactly the previewed one, with the same prices and address?
- Is the restaurant still open, and every dish still safe?
- Is the total above ₹2,000? Then it would ask a second time.

**12. The order is saved,** the id is used up, and the cart is empty. All of that happens together or not at all.

> **Genie:** Your order is placed!

## Part 3: until it arrives

**13. The page looks for news every 10 seconds.** The server works out the status from the clock: accepted, preparing, out for delivery, delivered. When it changes, a line appears in the chat.

Until the food is out for delivery, the user can still cancel it.

## The same order, when something goes wrong

| What happens | What the user sees |
|---|---|
| The model picks lemon rice, which has peanuts | The shop refuses. The model reads why, and picks something else |
| The user says "yes, but make it two" | No order. The cart changes, and there is a new preview |
| The user says yes on a second phone with an old chat | No order. The page loads the newer chat |
| The user double-clicks the yes button | One order |
| The restaurant closes before the yes | No order, and the reason |
| The main AI model is down | The backup model answers, and the page says so |
| The user closes the page halfway | The server finishes the turn, and the chat is there later |

## With Claude instead of Genie

Steps 5, 6, 7, 11 and 12 are exactly the same, because Claude calls the same tools. Only step 10 is missing: we can't see the chat in another app. There, the app itself can ask its user before it runs `place_order`. More about this: [mcp.md](mcp.md) and [safety.md](safety.md#what-we-cant-promise).
