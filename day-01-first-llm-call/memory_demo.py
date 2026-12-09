"""The "stateless" lesson: the API remembers nothing between calls.

1. Tell the model my name.
2. Ask for my name in a brand-new call (no history) -> it doesn't know.
3. Ask again, this time resending the whole conversation -> it knows.

Run from the repo root:
    $env:PYTHONPATH="."; uv run python day-01-first-llm-call/memory_demo.py
"""

from shared.llm_client import MODEL, client


def reply_text(response) -> str:
    return "".join(b.text for b in response.content if b.type == "text").strip()


def call(messages: list[dict]) -> str:
    response = client.messages.create(model=MODEL, max_tokens=200, messages=messages)
    print(f"   (sent {len(messages)} message(s), {response.usage.input_tokens} input tokens)")
    return reply_text(response)


# Call 1: introduce myself.
first_turn = [{"role": "user", "content": "My name is Hiten."}]
print("Call 1 -> user: My name is Hiten.")
first_reply = call(first_turn)
print(f"   assistant: {first_reply}\n")

# Call 2: a fresh request with no history. The model has never "seen" call 1.
print("Call 2 (no history) -> user: What is my name?")
print(f"   assistant: {call([{'role': 'user', 'content': 'What is my name?'}])}\n")

# Call 3: resend the full conversation so far, then ask again.
full_history = first_turn + [
    {"role": "assistant", "content": first_reply},
    {"role": "user", "content": "What is my name?"},
]
print("Call 3 (full history resent) -> user: What is my name?")
call_3_reply = call(full_history)
print(f"   assistant: {call_3_reply}\n")


# Call 4: resend the full conversation so far, then ask again.
full_history = full_history + [
    {"role": "assistant", "content": call_3_reply},
    {"role": "user", "content": "What did I ask you first?"},
]
print("Call 4 (full history resent) -> user: What did I ask you first?")
print(f"   assistant: {call(full_history)}")
