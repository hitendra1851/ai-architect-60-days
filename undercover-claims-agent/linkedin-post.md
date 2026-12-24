I gave an AI agent the ability to pay insurance claims. Then I made sure it couldn't pay the big ones.

It works a queue of 25 fictional travel claims. It reads the story, the documents and the policy, then approves, declines or refers each one.

The model was the easy part. The real work was the harness around it:

→ Four tools, and no more
→ A $1,000 limit enforced in code, not in the prompt
→ Refusals that tell the model what to fix
→ A person who signs off large payouts
→ Every step visible while it works

The result: 11 claims paid, 3 held for sign-off, 5 declined and 6 referred to a person.

My favorite moment: it spotted that a stolen phone had already been paid for in an earlier claim, and passed it to a person.

What I can't tell you yet is how accurate it is. Measuring that is next.

The biggest lesson: every test passed, and the first real runs still broke, on credit limits and rate limits. Run it for real early.

Code and full write-up:
https://github.com/hitendra1851/ai-architect-60-days/tree/main/undercover-claims-agent

Built as part of Ed Donner's AI FDE course.

Where would you draw the line between what an agent does alone and what needs a person?

#AIAgents #AIArchitecture #HarnessEngineering #LangChain #HumanInTheLoop
