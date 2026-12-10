import tiktoken
from shared.llm_client import client, MODEL

texts = {
    "english":  "The patient was referred for wound care on 3 December.",
    "hindi":    "मरीज़ को 3 दिसंबर को घाव की देखभाल के लिए भेजा गया था।",
    "gujarati": "દર્દીને 3 ડિસેમ્બરે ઘાની સારવાર માટે મોકલવામાં આવ્યો હતો.",
    "json":     '{"patient_id": 1042, "status": "referred", "service": "wound_care"}',
    "code":     "def total(items): return sum(i.price * i.qty for i in items)",
}
enc = tiktoken.get_encoding("o200k_base")  # OpenAI's tokenizer, for comparison

for name, t in texts.items():
    claude = client.messages.count_tokens(
        model=MODEL, messages=[{"role": "user", "content": t}]).input_tokens
    print(f"{name:9} chars={len(t):3}  claude={claude:3}  openai={len(enc.encode(t)):3}")


  # --- Measure message overhead ---
tiny = client.messages.count_tokens(
    model=MODEL, messages=[{"role": "user", "content": "x"}]).input_tokens
overhead = tiny - 1
print(f"\n'x' alone = {tiny} tokens  ->  message overhead ~ {overhead}")

print("\nAdjusted (text only):")
for name, t in texts.items():
    claude = client.messages.count_tokens(
        model=MODEL, messages=[{"role": "user", "content": t}]).input_tokens
    text_only = claude - overhead
    print(f"{name:9} claude_text={text_only:3}  openai={len(enc.encode(t)):3}  "
        f"ratio={text_only/len(enc.encode(t)):.1f}x")