import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { App } from "./App";
import { CLAIM, stubApi } from "./fixtures";

beforeEach(() => {
  vi.stubGlobal("scrollTo", vi.fn());
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

function open(hash: string) {
  window.location.hash = hash;
  render(<App />);
}

it("shows the queue with a count for each status", async () => {
  const decided = {
    ...CLAIM,
    claim_id: "CLM-1001",
    status: "decided",
    decision: "approve",
    payout: 1250,
  };
  const waiting = { ...CLAIM, decision: null, payout: null };
  stubApi({ "/api/claims": [decided, waiting] });
  open("#/");
  const row = (await screen.findByText("CLM-1001")).closest("tr");
  expect(row?.textContent).toContain("Approved$1,250.00");
  expect(screen.getAllByRole("definition").map((d) => d.textContent)).toEqual([
    "1",
    "0",
    "0",
    "1",
  ]);
  expect(screen.getByRole("link", { name: "CLM-1003" })).toHaveProperty(
    "hash",
    "#/claims/CLM-1003",
  );
});

it("shows a claim in full", async () => {
  stubApi({ "/api/claims/CLM-1003": CLAIM });
  open("#/claims/CLM-1003");
  expect(await screen.findByText(CLAIM.story)).toBeDefined();
  for (const text of [
    "Hospital visit",
    "Paid by card.",
    "Fracture.",
    "Premium",
    "Electronics plus",
    "No earlier claims.",
  ])
    expect(screen.getByText(text)).toBeDefined();
  expect(screen.queryByText("Decision")).toBeNull();
});

it("shows the decision, its reason and the payment", async () => {
  stubApi({
    "/api/claims/CLM-1003": {
      ...CLAIM,
      status: "decided",
      previous_claims: [
        {
          claim_id: "CLM-0412",
          filed_on: "2024-08-19",
          incident_date: "2024-08-09",
          claim_type: "baggage_delay",
          summary: "Bag arrived late",
          outcome: "approved",
          amount_paid: 140,
        },
      ],
      decision: {
        decision: "approve",
        payout: 370,
        reason: "The delay is covered.",
        policy_section: "3. Trip Delay",
        decided_at: "2026-07-07T10:00:00+00:00",
      },
      payment: {
        amount: 370,
        paid_at: "2026-07-07T10:00:00+00:00",
        signed_off_by: null,
      },
    },
  });
  open("#/claims/CLM-1003");
  const panel = within(await screen.findByRole("region", { name: "Decision" }));
  expect(panel.getByText("$370.00")).toBeDefined();
  expect(panel.getByText("The delay is covered.")).toBeDefined();
  expect(panel.getByText("3. Trip Delay")).toBeDefined();
  expect(panel.getByText(/^Paid on Jul 7, 2026/)).toBeDefined();
  expect(screen.getByText("CLM-0412")).toBeDefined();
});

it("shows the instructions, read only", async () => {
  stubApi({ "/api/instructions": { text: "You are the UnderCover Agent." } });
  open("#/instructions");
  expect(
    await screen.findByText("You are the UnderCover Agent."),
  ).toBeDefined();
  expect(screen.queryByRole("textbox")).toBeNull();
  expect(screen.queryByRole("button")).toBeNull();
});

it("says when a claim does not exist", async () => {
  stubApi({});
  open("#/claims/CLM-1");
  expect((await screen.findByRole("alert")).textContent).toBe("Not found.");
});

it("says when the backend is down", async () => {
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("offline")));
  open("#/");
  expect((await screen.findByRole("alert")).textContent).toBe(
    "The backend is not responding.",
  );
});
