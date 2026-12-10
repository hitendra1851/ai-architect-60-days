# Prices in USD per 1M tokens (standard API rates). Checked on: 2026-12-10
# Source: https://claude.com/pricing
# Haiku 5.5 price applies to prompts up to 100K tokens.
PRICES = {
    "claude-haiku-5-5":  {"input": 0.10, "output": 0.50},
    "claude-sonnet-5-5": {"input": 2.00, "output": 10.00},
    "claude-opus-5-5":   {"input": 4.00, "output": 20.00},
}

def cost_per_request(model, in_tokens, out_tokens):
    p = PRICES[model]
    return (in_tokens * p["input"] + out_tokens * p["output"]) / 1_000_000

def monthly_cost(model, requests_per_day, in_tokens, out_tokens, days=30):
    return cost_per_request(model, in_tokens, out_tokens) * requests_per_day * days

# Scenario: 10,000 requests/day, 1,500 tokens in, 300 out
REQ, IN, OUT = 10_000, 1_500, 300

print(f"Scenario: {REQ:,} req/day, {IN} in, {OUT} out, 30 days\n")
print(f"{'model':20} {'per request':>12} {'per month':>12}")
results = {m: monthly_cost(m, REQ, IN, OUT) for m in PRICES}
for m, monthly in sorted(results.items(), key=lambda x: x[1]):
    print(f"{m:20} ${cost_per_request(m, IN, OUT):>11.5f} ${monthly:>11,.2f}")

priced = {m: c for m, c in results.items() if c > 0}   # guard against $0 rows
cheapest, priciest = min(priced.values()), max(priced.values())
print(f"\nGap: {priciest / cheapest:.0f}x  (${priciest - cheapest:,.0f}/month)")
