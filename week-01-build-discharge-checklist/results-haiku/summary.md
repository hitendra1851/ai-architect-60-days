Provider: anthropic   Main model: claude-sonnet-5-5   Small model: claude-haiku-5-5

| Pattern | Notes | Recall | Critical misses | Avg lines | Avg calls | Avg input tok | Avg output tok | Cost (USD) total | Avg time (s) | Errors |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| chain | 10 | 100.0% | 0 | 13.9 | 2.0 | 1774 | 1095 | 0.0000 | 7.1 | 0 |
| router | 10 | 100.0% | 0 | 15.0 | 2.0 | 1629 | 510 | 0.0000 | 4.3 | 0 |
| orchestrator | 10 | 99.0% | 0 | 18.5 | 3.0 | 3877 | 3559 | 0.0000 | 14.1 | 0 |

Router picked the expected category for 10 of 10 notes.

Missed items by note:
- note-06 / orchestrator: Albuterol as needed
