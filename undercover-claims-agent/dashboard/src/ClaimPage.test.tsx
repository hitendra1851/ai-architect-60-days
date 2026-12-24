import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { Claim } from "./api";
import { ClaimPage } from "./ClaimPage";
import { CLAIM, stubApi } from "./fixtures";

const HELD: Claim = {
  ...CLAIM,
  status: "waiting_for_signoff",
  decision: {
    decision: "approve",
    payout: 3750,
    reason: "Sudden injury.",
    policy_section: "7. Emergency Medical",
    decided_at: "2026-07-07T10:00:00+00:00",
  },
};
const SIGNED: Claim = {
  ...HELD,
  status: "decided",
  payment: {
    amount: 3750,
    paid_at: "2026-07-07T11:00:00+00:00",
    signed_off_by: "Dana Whitfield",
  },
};
const URL = "/api/claims/CLM-1003";
const HANDLERS = [{ handler_id: "HND-01", name: "Dana Whitfield" }];

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

async function signOffAsDana() {
  render(<ClaimPage claimId="CLM-1003" />);
  await screen.findByRole("option", { name: "Dana Whitfield" });
  fireEvent.change(screen.getByLabelText("Handler"), {
    target: { value: "HND-01" },
  });
  fireEvent.click(
    screen.getByRole("button", { name: "Sign off and pay $3,750.00" }),
  );
}

it("signs off and shows who did", async () => {
  const answers: Record<string, unknown> = {
    [URL]: HELD,
    [`${URL}/steps`]: [],
    "/api/handlers": HANDLERS,
    [`POST ${URL}/sign-off`]: SIGNED,
  };
  const fetch = stubApi(answers);
  fetch.mockImplementation((path, init) => {
    if (init?.method) answers[URL] = SIGNED;
    return Promise.resolve(Response.json(answers[path] ?? SIGNED));
  });
  await signOffAsDana();
  expect(
    await screen.findByText(/^Signed off by Dana Whitfield and paid on Jul 7/),
  ).toBeDefined();
  expect(screen.queryByText("Sign-off needed")).toBeNull();
  expect(fetch).toHaveBeenCalledWith(
    `${URL}/sign-off`,
    expect.objectContaining({ body: '{"handler_id":"HND-01"}' }),
  );
});

it("shows why the backend refused a sign-off", async () => {
  stubApi({
    [URL]: HELD,
    [`${URL}/steps`]: [],
    "/api/handlers": HANDLERS,
    [`POST ${URL}/sign-off`]: Response.json(
      { detail: "Already decided." },
      { status: 409 },
    ),
  });
  await signOffAsDana();
  expect((await screen.findByRole("alert")).textContent).toBe(
    "Already decided.",
  );
});

it("adds the agent's steps as they arrive", async () => {
  vi.useFakeTimers();
  const step = {
    step_id: 1,
    kind: "tool_call",
    text: "Read the policy wording",
    created_at: "2026-07-07T10:00:00+00:00",
  };
  const answers: Record<string, unknown> = {
    [URL]: CLAIM,
    [`${URL}/steps`]: [],
  };
  stubApi(answers);
  render(<ClaimPage claimId="CLM-1003" />);
  // The steps start loading once the claim has loaded.
  await act(() => vi.advanceTimersByTimeAsync(100));
  await act(() => vi.advanceTimersByTimeAsync(100));
  expect(
    screen.getByText("The agent has not worked on this claim yet."),
  ).toBeDefined();
  expect(screen.queryByText("Sign-off needed")).toBeNull();
  answers[`${URL}/steps`] = [step];
  await act(() => vi.advanceTimersByTimeAsync(2000));
  expect(screen.getByText("Read the policy wording")).toBeDefined();
});
