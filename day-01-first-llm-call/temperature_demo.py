"""Same creative prompt, 3 runs at temperature 0 and 3 runs at temperature 1.

Why Ollama and not Claude? Current Claude models no longer accept `temperature`
(the API returns 400 "Extra inputs are not permitted", and anthropic SDK 2.x
removed the argument). Sampling is now steered with `effort` and prompting.
Local models still expose it, so the demo runs on llama3.2:3b via Ollama.

Prereq:  ollama pull llama3.2:3b
Run from the repo root:
    $env:PYTHONPATH="."; uv run python day-01-first-llm-call/temperature_demo.py
"""

from pathlib import Path

import ollama

MODEL = "llama3.2:3b"
PROMPT = "Write a one-sentence opening line for a short story about a lighthouse keeper."
RUNS = 3
OUT = Path(__file__).parent / "results.md"


def generate(temperature: float) -> str:
    response = ollama.chat(
        model=MODEL,
        messages=[{"role": "user", "content": PROMPT}],
        options={"temperature": temperature, "num_predict": 80},
    )
    return response["message"]["content"].strip().replace("\n", " ")


results = {t: [] for t in (0.0, 1.0)}
for temperature in results:
    for i in range(1, RUNS + 1):
        text = generate(temperature)
        results[temperature].append(text)
        print(f"[temp {temperature}] run {i}: {text}\n")

lines = [
    "# Temperature demo results",
    "",
    f"Model: `{MODEL}` (local, via Ollama)  ",
    f"Prompt: *{PROMPT}*",
    "",
]
for temperature, outputs in results.items():
    unique = len(set(outputs))
    lines += [f"## Temperature {temperature:g}  ({unique} unique of {RUNS})", ""]
    lines += [f"{i}. {text}" for i, text in enumerate(outputs, 1)]
    lines.append("")

OUT.write_text("\n".join(lines), encoding="utf-8")
print(f"Saved to {OUT}")
