import { vi } from "vitest";
import type { Claim } from "./api";

export const CLAIM: Claim = {
  claim_id: "CLM-1003",
  customer_name: "Aiko Tanaka",
  claim_type: "emergency_medical",
  submitted_on: "2026-07-06",
  incident_date: "2026-06-27",
  incident_location: "Lisbon, Portugal",
  summary: "Fractured wrist",
  story: "I slipped on wet cobblestones.",
  items: [{ description: "Hospital visit", category: "medical", amount: 3800 }],
  amount_claimed: 3800,
  documents: [
    { name: "Hospital bill", type: "invoice", content: "Paid by card." },
    { name: "Medical report", type: "medical_record", content: "Fracture." },
  ],
  policy: {
    policy_id: "POL-2003",
    plan: "premium",
    add_ons: ["electronics_plus"],
    purchased_on: "2026-05-04",
    sold_through: "TripNest checkout",
    trip: {
      destination: "Lisbon, Portugal",
      departs_on: "2026-06-22",
      returns_on: "2026-07-01",
      trip_cost: 2900,
    },
    travelers: ["Aiko Tanaka"],
    status: "active",
  },
  previous_claims: [],
  status: "waiting",
  decision: null,
  payment: null,
};

/** Answers each request from a map of paths, and any other path with a 404. */
export function stubApi(answers: Record<string, unknown>) {
  const fetch = vi.fn((path: string, init?: RequestInit) => {
    const key = init?.method ? `${init.method} ${path}` : path;
    const answer = answers[key];
    if (answer instanceof Response) return Promise.resolve(answer.clone());
    return Promise.resolve(
      key in answers
        ? Response.json(answer)
        : Response.json({ detail: "Not found." }, { status: 404 }),
    );
  });
  vi.stubGlobal("fetch", fetch);
  return fetch;
}
