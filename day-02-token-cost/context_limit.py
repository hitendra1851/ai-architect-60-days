import anthropic
from shared.llm_client import client, MODEL

# 1. Ask the API what the limit is (don't hard-code it)
info = client.models.retrieve(MODEL)
limit = info.max_input_tokens
print(f"{MODEL} context window: {limit:,} tokens")

# 2. Build a prompt that is too long on purpose (~1.5x the limit)
chunk = "The patient was referred for wound care on 3 December. "
# Assumed ~12 tokens per chunk (the OpenAI count). Claude actually uses 16,
# so this lands at ~2.0x the limit, not 1.5x: never estimate with another tokenizer.
big_text = chunk * (limit * 3 // 2 // 12)
print(f"Prompt size: {len(big_text):,} characters")

messages = [{"role": "user", "content": big_text}]

# 3. Pre-check for free with count_tokens
try:
    counted = client.messages.count_tokens(model=MODEL, messages=messages).input_tokens
    print(f"count_tokens says: {counted:,} tokens ({counted/limit:.1f}x the limit)")
    if counted <= limit:
        raise SystemExit("Not over the limit - stopping so we don't pay for it.")
except anthropic.APIStatusError as e:
    print(f"count_tokens itself refused: {e.status_code} {e.message}")

# 4. Send it anyway and capture the error
try:
    client.messages.create(model=MODEL, max_tokens=10, messages=messages)
    print("Unexpected: the request was accepted!")
except anthropic.BadRequestError as e:        # 400: invalid request (too long)
    print(f"\n400 BadRequestError:\n{e.message}")
except anthropic.RateLimitError as e:         # 429: too many tokens per minute
    print(f"\n429 RateLimitError (hit the rate limit before the context limit):\n{e.message}")
except anthropic.APIStatusError as e:         # anything else, e.g. 413 request too large
    print(f"\n{e.status_code} {type(e).__name__}:\n{e.message}")