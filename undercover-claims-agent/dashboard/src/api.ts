import { useCallback, useEffect, useState } from "react";

export type Status =
  | "waiting"
  | "in_progress"
  | "waiting_for_signoff"
  | "decided"
  | "left_for_handler";
export type TodoStatus = "to_do" | "in_progress" | "done" | "left_for_handler";
export type Outcome = "approve" | "decline" | "refer";

export interface ClaimSummary {
  claim_id: string;
  customer_name: string;
  claim_type: string;
  summary: string;
  submitted_on: string;
  amount_claimed: number;
  status: Status;
  decision: Outcome | null;
  payout: number | null;
}

export interface Decision {
  decision: Outcome;
  payout: number;
  reason: string;
  policy_section: string;
  decided_at: string;
}

export interface Payment {
  amount: number;
  paid_at: string;
  signed_off_by: string | null;
}

export interface Policy {
  policy_id: string;
  plan: string;
  add_ons: string[];
  purchased_on: string;
  sold_through: string;
  trip: {
    destination: string;
    departs_on: string;
    returns_on: string;
    trip_cost: number;
  };
  travelers: string[];
  status: string;
}

export interface PreviousClaim {
  claim_id: string;
  filed_on: string;
  incident_date: string;
  claim_type: string;
  summary: string;
  outcome: string;
  amount_paid: number;
}

export interface Claim {
  claim_id: string;
  customer_name: string;
  claim_type: string;
  submitted_on: string;
  incident_date: string;
  incident_location: string;
  summary: string;
  story: string;
  items: { description: string; category: string; amount: number }[];
  amount_claimed: number;
  documents: { name: string; type: string; content: string }[];
  policy: Policy;
  previous_claims: PreviousClaim[];
  status: Status;
  decision: Decision | null;
  payment: Payment | null;
}

export interface Step {
  step_id: number;
  kind: "tool_call" | "tool_result" | "message" | "failure";
  text: string;
  created_at: string;
}

export interface Run {
  run_id: number;
  max_claims: number;
  started_at: string;
  finished_at: string | null;
  summary: string | null;
  todos: { text: string; status: TodoStatus }[];
}

export interface Instructions {
  queue: string;
  claim: string;
}

export interface Handler {
  handler_id: string;
  name: string;
}

const POLL_MS = 2000;

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, init);
  if (!response.ok) {
    const body = (await response.json().catch(() => ({}))) as {
      detail?: string;
    };
    throw new Error(body.detail ?? "The backend is not responding.");
  }
  return (await response.json()) as T;
}

export function signOff(claimId: string, handlerId: string): Promise<Claim> {
  return request<Claim>(`/claims/${claimId}/sign-off`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ handler_id: handlerId }),
  });
}

interface Loaded<T> {
  data: T | undefined;
  error: string | undefined;
  reload: () => Promise<void>;
}

/** Loads a path, then again every two seconds so the page stays current. */
export function useApi<T>(path: string): Loaded<T> {
  const [data, setData] = useState<T>();
  const [error, setError] = useState<string>();

  const load = useCallback(async () => {
    try {
      setData(await request<T>(path));
      setError(undefined);
    } catch (reason) {
      setError(
        reason instanceof TypeError
          ? "The backend is not responding."
          : (reason as Error).message,
      );
    }
  }, [path]);

  useEffect(() => {
    const first = setTimeout(() => void load(), 0);
    const timer = setInterval(() => void load(), POLL_MS);
    return () => {
      clearTimeout(first);
      clearInterval(timer);
    };
  }, [load]);

  return { data, error, reload: load };
}
