import csv
from shared.llm_client import ask

CATEGORIES = {
    "billing":    "insurance claims, denials, invoices, copays, payments, refunds",
    "clinical":   "symptoms, wound care, medications, lab results, referrals",
    "scheduling": "booking, rescheduling, cancelling appointments, waitlists, reminders",
    "it_support": "passwords, logins, printers, EHR software errors, network issues",
}

rows = []
for cat, topics in CATEGORIES.items():
    prompt = (
        f"Write 50 short, varied sentences that a patient or clinic staff member "
        f"might say about {cat.replace('_', ' ')} ({topics}). "
        f"Use different wording and vocabulary in each one: avoid repeating the same key words. "
        f"Fictional only: no real names or patient data. "
        f"Output exactly one sentence per line, with no numbering, bullets or extra text."
    )
    reply = ask(prompt, max_tokens=4000)
    lines = [l.strip() for l in reply.text.splitlines() if l.strip()]
    print(f"{cat:11} got {len(lines)} sentences  "
        f"(in={reply.input_tokens}, out={reply.output_tokens})")
    rows += [{"text": l, "category": cat} for l in lines[:50]]

with open("day-03-embeddings/sentences.csv", "w", newline="", encoding="utf-8") as f:
    writer = csv.DictWriter(f, fieldnames=["text", "category"])
    writer.writeheader()
    writer.writerows(rows)

print(f"\nSaved {len(rows)} rows to day-03-embeddings/sentences.csv")