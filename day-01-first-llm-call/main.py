"""Stream a reply and measure time to first token (TTFT) vs total time.

Run from the repo root:
    PowerShell:  $env:PYTHONPATH="."; uv run python day-01-first-llm-call/main.py
    bash:        PYTHONPATH=. uv run python day-01-first-llm-call/main.py
"""

import time

from shared.llm_client import MODEL, client

prompt = "Explain what a prior authorization is in 3 sentences."
start, first = time.perf_counter(), None

with client.messages.stream(
    model=MODEL,
    max_tokens=300,
    messages=[{"role": "user", "content": prompt}],
) as stream:
    for text in stream.text_stream:
        if first is None:
            first = time.perf_counter()
        print(text, end="", flush=True)
    final = stream.get_final_message()

total = time.perf_counter()
print(
    f"\nTTFT {(first - start) * 1000:.0f} ms | total {(total - start) * 1000:.0f} ms | "
    f"tokens in/out {final.usage.input_tokens}/{final.usage.output_tokens}"
)
