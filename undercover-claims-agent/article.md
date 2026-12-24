---
title: "AI Agent Harness: How I Built a Claims Agent With a Hard Payment Limit"
seo_title: "AI Agent Harness: Building an Insurance Claims Agent"
meta_description: "How I built an AI agent for insurance claims: four tools, a hard payment limit, human sign-off, and what broke in the first real runs."
slug: ai-agent-harness-insurance-claims-agent
primary_keyword: ai agent harness
secondary_keywords:
  - human in the loop ai
  - ai agent guardrails
  - langchain agent example
  - harness engineering
  - insurance claims ai agent
tags: [AI Architecture, AI Agents, Harness Engineering, LangChain, Human in the Loop]
series: "AI Architect in 60 Days"
reading_time: "5 min"
---

# AI Agent Harness: How I Built a Claims Agent With a Hard Payment Limit

*The model decides. The harness holds the money.*

*A project from **AI Architect in 60 Days**, a hands-on series where an engineer with 15+ years of building production systems learns AI architecture in public.*

![An insurance claim approved by the agent and waiting for a handler's sign-off](images/hero.png)

An insurance agent that can read a claim is a nice demo. An insurance agent that can *pay* a claim is an engineering problem.

I just built one, for a fictional travel insurer called UnderCover. It works through a queue of 25 claims: a fractured wrist in Lisbon, a suitcase lost in Frankfurt, a passport eaten by a giraffe. For each one it reads the customer's story, the documents and the policy wording. Then it approves, declines or refers the claim, works out the payout and explains why.

The model was the easy part. What I learned most from was everything around it: the **AI agent harness**.

## What is an AI agent harness?

A useful shorthand is **agent = model + harness**. The model reasons. The harness decides what it can see, what it can do, what gets recorded and what it can never do.

![One claim going through the harness](images/agent-run.gif)

Mine is built on LangChain's `create_agent`, with a FastAPI backend, and has five parts.

## AI agent guardrails: limits in code, not in prompts

**1. Four tools, and no more.** Read the claim, read the policy wording, decide, pay. Each run is tied to one claim, so the agent has no way to touch another customer's.

**2. A limit the model can't talk its way past.** Any payout over $1,000 needs a person. That rule is in the prompt, but the prompt isn't what enforces it. The backend refuses the payment. One of my tests uses a scripted model that tries to pay $3,750 anyway, and nothing gets paid.

**3. Refusals the model can use.** When the backend says no, it says why: "The approved payout is $370.00. Pay that amount." That goes back to the model, so it can correct itself.

## Human in the loop: who signs off the big payouts

**4. A person at the right moment.** Large approvals wait on a dashboard, with the reasons and the policy section beside a "Sign off and pay" button.

**5. A record of every step.** Each tool call shows up on the claim's page while the agent works, so a handler can follow along.

## Results: what the agent did with 25 insurance claims

| Outcome | Claims |
|---|---:|
| Approved and paid by the agent | 11 |
| Approved, held for sign-off | 3 |
| Declined | 5 |
| Referred to a person | 6 |

All my testing with the real model, including failed runs, cost less than three cents.

The most interesting one was a stolen phone. The paperwork was fine and the payout came to $250. But the agent had also read the claim history, saw that $250 had already been paid for the same phone, and referred the claim to a person.

**What these numbers don't show is accuracy.** They show that the agent finishes its work and stays inside its limits. Whether it agrees with experienced handlers is a separate question, and I haven't measured it yet.

## The learning curve: what broke in the first real runs

**Plan first, then build.** I worked with a coding agent, Claude Code. I set the direction and reviewed the plan, and it wrote the code. The plan had six phases, each with success criteria that could be checked. That meant the payment rules, and what was left out, were on the page for review before any code existed.

**I'd seen this lesson before, with numbers.** In Week 3 of this series I built a [prior authorization reviewer](https://github.com/hitendra1851/ai-architect-60-days/tree/main/week-03-prior-auth-agent) for healthcare and ran it two ways with the same model on 30 synthetic cases. As a fixed workflow, where code owned the steps, it got all 30 right. As a single free agent, it got 14, mostly because it was allowed to deny cases that should have gone to a clinician. The model read the records well both times. What changed was the system around it.

That comparison raises a question about this build. My Week 3 reviewer could never deny a request. This agent can decline a claim, and it declined 5 of the 25 with nobody signing off. The $1,000 limit protects the insurer's money. It does nothing for a customer who is wrongly declined, and a real system would need an answer for that.

**Build the guardrail before the agent.** The $1,000 block was finished and tested before a model was connected. When the agent arrived, the model was the only new unknown.

**Passing tests is not the same as running.** The tests use a scripted model, so they're fast and free. The first real runs still broke in ways no test had shown:

- The provider refused requests because of my credit limit, until I capped the length of each reply.
- With three claims running at once, I hit a limit of 20 requests a minute and 14 claims stopped. The agent now waits and retries.
- One special character in a model's reply crashed a test script on Windows. The agent's own output had the same weakness, so I fixed that too.

None of these were about intelligence. All of them would have stopped the work.

**Be honest about "done".** An approved claim that hasn't been paid isn't finished, so the system never shows it as finished. Small definitions like that did more for reliability than clever prompting.

## Five tips for building your own AI agent harness

1. Put hard limits in code, not in the prompt.
2. Give the agent the fewest tools that do the job.
3. Write error messages for the model as well as for people.
4. Decide where a person steps in before you write the agent, for the decisions that hurt customers as well as the ones that cost money.
5. Run it for real early. Rate limits don't show up in unit tests.

## FAQ

**What is an AI agent harness?**
It's everything around the model that turns it into a working agent: the tools it can use, the limits on them, the points where a person steps in, and the record of what it did.

**What's the difference between a prompt and a guardrail?**
A prompt asks the model to behave. A guardrail in code stops the action even if the model doesn't. Use the prompt to guide decisions and code to enforce limits.

**What does human in the loop mean for AI agents?**
A person has to approve certain actions before they happen. Here, the agent can approve a payout over $1,000, but nothing is paid until a handler signs it off.

**Can an AI agent process insurance claims on its own?**
This one finished 25 fictional claims, and passed 9 of them to a person for sign-off or judgment. Before using one on real claims, you'd need to measure its accuracy against experienced handlers, which I haven't done yet.

## What's next

Next, I want to score the agent against the human handlers' decisions, then improve the harness based on what it gets wrong.

**The code:** https://github.com/hitendra1851/ai-architect-60-days/tree/main/undercover-claims-agent

*UnderCover is the project in Ed Donner's course on AI engineering and forward deployed engineering. The brief, the starting skeleton and the data are from the course. All the customers and claims are fictional.*

**Where do you draw the line between what an agent can do alone and what needs a person?**
