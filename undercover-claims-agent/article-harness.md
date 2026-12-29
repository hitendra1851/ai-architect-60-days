---
title: "Every Test Passed. One Lost Reply Still Stopped My AI Agent."
seo_title: "Making a Long-Running AI Agent Reliable: Retries, State and Subagents"
meta_description: "I let an AI agent run a whole claims queue on its own. The tests were green, and it still broke in ways that had nothing to do with the model."
slug: long-running-ai-agent-reliability
primary_keyword: ai agent reliability
tags: [AI Agents, LangChain, Software Architecture, Python, Harness Engineering]
series: "AI Architect in 60 Days"
reading_time: "8 min"
---

# Every Test Passed. One Lost Reply Still Stopped My AI Agent.

*What it took to let an agent work a claims queue without someone watching it.*

![The claims dashboard after a run of five claims](images/harness-hero.png)

I had 80 passing Python tests and a five-claim run that had finished without a hitch. So before calling it done, I had the code reviewed with one question in mind: what happens if a single HTTP reply goes missing?

The run died. The claim it was working on sat there marked "in progress", with nobody working on it.

The model had done nothing wrong. This article is about the kind of failure that has nothing to do with the model, and what it took to fix.

## Where I left off

In [part one](https://github.com/hitendra1851/ai-architect-60-days/blob/main/undercover-claims-agent/article.md) I built an agent that decides travel insurance claims for a fictional insurer called UnderCover. It reads a claim, checks the policy, and approves, declines or refers it. It can pay up to $1,000. Anything larger waits for a person, and the backend enforces that, not the prompt.

That version had a plain Python loop feeding it one claim at a time. If a claim failed halfway, it stayed stuck.

The next brief asked for more. Start the agent once and it works the whole queue. It chooses the order, shows its plan, looks rules up in a claims manual, and recovers when something breaks.

I work with a coding agent, Claude Code. I set the direction and approve the plans, and it writes the code. That matters later, because the most useful thing it did was review its own work and find it wanting.

## Two agents, and a clean start for every claim

If one agent works 25 claims in a single conversation, claim 25 drags along everything it read for the other 24. Every step costs more than the last, and the tuxedo from one claim is still in the context when it reads about a dental bill.

So there are two agents. One runs the queue and never decides anything. For each claim it calls a tool, `work_claim`, and that tool builds a second agent with an empty context.

![A queue agent hands claim ids to fresh claim agents, and both work through the backend](images/harness-architecture.png)

The queue agent gets one line back, such as `CLM-1011: approve $1,150.00, waiting for sign-off`. The subagent isn't a framework feature here. It's a function that calls LangChain's `create_agent` inside a tool.

This is a real run of five claims, sped up:

![Five claims worked in one run, with the to-do list ticked off](images/harness-run.gif)

The first live trial took 142 seconds, made 54 model calls and cost 1.3 cents on DeepSeek V4.1 Flash.

The claim I liked best was a leather jacket. A man on a scooter snatched it in Florence, twenty minutes after the customer bought it for cash at a market stall with no receipt. The agent worked out that the theft was covered. It then found the rule that anything over $100 needs proof of value, and referred the claim instead of refusing it. It even gave the amount that would be payable if the proof turned up: $330.

![The jacket claim, with the agent's reasoning and every section it read](images/harness-claim.png)

## The lost reply

Now the bug. The agent tells the backend "I'm starting CLM-1001". The backend saves that and replies. The reply gets lost.

![Before and after: what happens when the reply to a request is lost](images/harness-lost-reply.gif)

From the agent's side, a lost request and a lost reply look identical. Both are a timeout. But in one case nothing happened, and in the other the claim is already marked as started.

Retrying blindly is fine for a read. For "pay this customer $420", it's how you pay twice. The rule I ended up with is boring, and it works: **when you don't know what happened, ask before you act.**

Every attempt at a claim now ends in one function. Trimmed a little, it looks like this:

```python
def _settle(client, claim_id, reason, ending):
    claim = client.get(url).raise_for_status().json()
    if claim["status"] != "in_progress":
        return claim                      # already settled, nothing to do
    if claim["decision"]:                 # approved, but never paid
        payout = claim["decision"]["payout"]
        return client.post(f"{url}/payment", json={"amount": payout}).json()
    return client.post(f"{url}/{ending}", json={"reason": reason}).json()
```

It reads the claim first, every time. That makes it safe to run again. If the payment went through and only the reply was lost, the second try sees a decided claim and stops. So the whole function can sit inside a simple retry with waits of one, two and four seconds.

The backend is the second line of defense. It refuses a second payment on the same claim, whoever asks.

## Whose fault was it?

The brief had a sensible rule: a claim that fails twice goes to a person. My code applied it to every failure.

Then the review tried running with no API key. The agent failed the claim, tried again, failed again and handed it to a person. It then exited with code 0, which means success. The claim was perfectly good. My setup wasn't.

It got worse. Models can ask for several tools in one message. With no credit left, three `work_claim` calls in the same message gave three claims a strike each.

So failures now come in two kinds. If the claim's own attempt broke, that's a strike. If the account is the problem, meaning a bad key, no credit or a model that doesn't exist, the claim goes back untouched and the run stops.

![The states a claim can move between](images/harness-lifecycle.png)

If you have a retry limit anywhere, it's worth asking what counts toward it.

## Don't let the agent mark its own homework

The queue agent keeps a to-do list, and the claims team watches it on a dashboard. It looked great in the demo. The review found that the agent could skip the list completely, or mark a claim "done" when it had really been left for a person. The run still reported success.

A model saying it has finished is a claim, not a fact. So when the queue agent tries to stop, code compares the list with the database. If they disagree, it goes back to work with a specific complaint:

```python
@after_model(can_jump_to=["model"])
def finish_only_when_done(state, runtime):
    last = state["messages"][-1]
    if last.tool_calls:
        return None
    if reminders == MAX_REMINDERS or not (problems := check(last.text)):
        return None
    reminders += 1
    reminder = HumanMessage(f"You are not finished. {problems}")
    return {"messages": [reminder], "jump_to": "model"}
```

(That's simplified. The real one is in the repo.)

It gets three reminders. If the list is still wrong after that, the run ends with an error that names the items.

The claim agent uses the same check. It used to lose a whole attempt if it sent one malformed tool call or replied before deciding. Now it gets a nudge.

There's a catch if you build this yourself. A tool call with broken JSON still needs a tool message in reply, because many chat APIs reject a conversation with an unanswered call. LangChain puts those calls in `invalid_tool_calls`, which is easy to miss.

## Ctrl+C, and a test that lied

Stopping a run by hand also left a claim stuck. Catching `KeyboardInterrupt` sounds like the fix, but LangChain runs tools in a worker thread, and on Windows the main thread didn't see the interrupt until the tool had finished. With a subagent inside that tool, "finished" can mean half a minute.

The fix was to run the work in a background thread while the main thread checks five times a second. When Ctrl+C arrives, it sets a flag, and both agents look at the flag after every model call. In a test with a slow stub model, the run stopped in about two and a half seconds, with the claim settled.

The embarrassing part is the first test of this. It seemed to show the interrupt being held back, and that was taken as proof. It wasn't. The test had been launched from a shell that ignores Ctrl+C, so the signal had never arrived at all. The conclusion turned out to be right, but the evidence for it was worthless until the test was fixed and run again.

## The improvement that wasn't

The agent reads between 8 and 13 of the 26 rule sections for each claim. That looked wasteful. The review blamed the instructions, which spelled out every step, and suggested shorter ones that described the goal.

We ran both versions on the same five claims. The decisions and payouts were identical. The old instructions read 51 sections and the new ones read 54.

So the old instructions stayed. Looking at which sections were read explained it: about eight of them, such as plan limits, exclusions and required documents, matter to almost every claim. The agent wasn't being wasteful. I just hadn't checked what a normal claim needs.

One run of each is a small sample, and I wouldn't read much into 51 against 54. But the bar was set before the test, "fewer sections, same decisions", and that made it easy to drop an idea that sounded right.

## What I still don't know

- **Accuracy.** I haven't compared the decisions with those of experienced handlers. The agent finishes and stays within its limits. That isn't the same as being right.
- **Scale.** The longest live run of this version is five claims.
- **Unfair declines.** The $1,000 limit protects the insurer. Nothing yet protects a customer who is wrongly declined.

## What I'd tell someone building one

1. Lose a request in a test. Then lose only the reply. They're different bugs.
2. Make your cleanup read the current state first, so that running it twice does no harm.
3. Decide which failures count against the work, and which are your own fault.
4. Check "I'm done" against the database.
5. Write down what would change your mind before you run the experiment.

The test count went from 80 to 120. Hardly any of the new ones are about intelligence. They're about timeouts, half-finished work and someone pressing Ctrl+C, which is most of what a long-running agent has to survive.

**The code:** https://github.com/hitendra1851/ai-architect-60-days/tree/main/undercover-claims-agent

*UnderCover is the project in Ed Donner's course on AI engineering and forward deployed engineering. The brief and the data come from the course. All customers and claims are fictional.*

**What's the least intelligent thing that ever took down your agent?**
