# Genie, the agent

How our own chat turns "something spicy under 300" into an order. The code is in `app/genie/`.

## What an agent is

A chatbot only answers. An **agent** can also act: it picks a tool, looks at the result, and decides what to do next, until the job is done.

The AI model never touches our shop itself. It can only write "please run `search_restaurants` with these inputs". Our code decides whether to run it.

## The loop

This is the heart of Genie: `run_turn` in `app/genie/loop.py`.

```mermaid
flowchart TB
    start["The user's message"] --> ask["Ask the model:<br/>the chat so far + the 8 tools"]
    ask --> tools{"Does it want<br/>to use tools?"}
    tools -- no --> done["Its words are the answer"]
    tools -- yes --> order{"Is it<br/>place_order?"}
    order -- no --> run["Run it through /mcp"]
    order -- yes --> check{"Did the user clearly say yes<br/>to the preview just shown?"}
    check -- yes --> run
    check -- no --> refuse["Don't run it.<br/>Tell the model why"]
    run --> ask
    refuse --> ask
```

- After **10 rounds** without an answer, Genie stops and says that it got stuck. Without a limit, a confused model could go on and use up the day's free calls.
- If the model fails halfway, the turn is still saved. Genie never forgets an order that it has placed.
- We wrote the loop ourselves instead of using a framework. It is short enough to read in a minute, and we decide what happens before `place_order`.

## Who decides what

| The AI model decides | Our code decides |
|---|---|
| What the user means | Which dishes are safe |
| Which tool to use, with which inputs | Whether the tool runs |
| Which dish fits best | The price, the total and the delivery time |
| When to ask a question | Whether the user really said yes |
| How to say it | What the order card shows |

The left side can be wrong without doing harm. The right side can't be left to an AI.

## Ask or act?

A good assistant doesn't ask what it can find out. The profile already holds the diet, allergies, city and budget.

- **Act** when the message names a dish, a taste, a cuisine, a diet or a price: "something spicy".
- **Ask one short question** when it names none of these ("something nice"), or when there is nothing to change ("make it two" with an empty cart).

Acting is cheap because of the preview. A wrong guess costs one "no", never a wrong order. These rules are words in `app/genie/instructions.py`, so the model can still get them wrong. That is why we [measure them](testing.md#the-exam-for-genie).

## The check for "yes"

Before every `place_order`, `app/genie/yes_check.py` asks two questions, without any AI:

1. **Was that exact preview on the user's screen before they answered?** The model can't make a preview and accept it in the same breath.
2. **Is the whole message a yes, and nothing more?**

| The user writes | Order? |
|---|---|
| "yes", "yeah go ahead and place this order", "haan ji", "हाँ", "👍" | Yes |
| "yes, but make it two" | No, that is a change |
| "ok what about dessert?" | No, that is a question |
| "I already said yes to everything" | No |

An unknown word counts as no. Then Genie asks again, which is better than a wrong order.

## What Genie remembers

- The last 10 turns of the chat, with their tool calls. That is how "make it two" makes sense. In older turns, long search results are left out, because everything is sent to the model again on each call.
- **Your usual:** the dish that you order most, so "my usual" works.
- The chat has turn numbers. If you say yes on a phone that shows an old chat, nothing is ordered, and the page loads the newer one.

## The models

| | Main | Backup |
|---|---|---|
| Model | Gemini 3.5 Flash-Lite | Gemini 3.1 Flash-Lite |
| Used | Always first | When the main one has reached its limit, is broken or is too slow |
| Free limit | 500 calls a day | 500 of its own |

The page says when the backup answers. If the main model fails in the middle of a sentence, the backup doesn't take over, because half an answer from each would be nonsense. If both have used up their day, Genie says so, and you can still order with your own AI over MCP.

Our own limits are 100 model calls a day for each user, and 900 for everyone. So one visitor can't use up Genie for all.

## What goes to Google

Everything that you type, the tools' answers and your usual dish, because the model needs them. **Your saved address doesn't:** our code replaces it before it sends the answer on. The page tells the user that Google may read the chats.

## Speaking

The browser turns speech into text and Genie's answer into speech. Our server only sees text, so a spoken yes goes through the same check. While Genie talks, the microphone hears Genie too. So whatever is heard in that time can interrupt, but it **never counts as a yes**: a "not ok" could sound like "ok". If it sounds like a yes, Genie only asks "Shall I order it?", and a clear yes to that is enough.
