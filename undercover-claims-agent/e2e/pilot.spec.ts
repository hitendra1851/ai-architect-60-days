import { type APIRequestContext, expect, test } from "@playwright/test";

// The tests share one queue, so each works on claims of its own.

async function post(
  request: APIRequestContext,
  claimId: string,
  action: string,
  data: object,
) {
  return request.post(`/api/claims/${claimId}/${action}`, { data });
}

async function approve(
  request: APIRequestContext,
  claimId: string,
  payout: number,
) {
  await post(request, claimId, "start", { thread_id: "e2e" });
  await post(request, claimId, "decision", {
    decision: "approve",
    payout,
    reason: "The wording covers this loss.",
    policy_section: "7. Emergency Medical",
  });
}

test("the queue lists every claim and opens one", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("link", { name: /^CLM-/ })).toHaveCount(25);
  await page.getByRole("link", { name: "CLM-1002" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(
    "CLM-1002 Tom Becker",
  );
});

test("a claim shows in full and survives a reload", async ({ page }) => {
  await page.goto("/#/claims/CLM-1002");
  await page.reload();
  await expect(page.getByText("My suitcase never arrived")).toBeVisible();
  await expect(page.getByText("Hard-shell suitcase").first()).toBeVisible();
  await expect(page.getByText("PRG-NW-48213")).toBeVisible();
  await expect(page.getByText("POL-2002")).toBeVisible();
  await expect(page.getByText("CLM-0907")).toBeVisible();
});

test("steps and the decision appear while the agent works", async ({
  page,
  request,
}) => {
  await page.goto("/#/claims/CLM-1004");
  await expect(page.getByText("has not worked on this claim")).toBeVisible();
  await post(request, "CLM-1004", "start", { thread_id: "e2e" });
  await post(request, "CLM-1004", "steps", {
    kind: "tool_call",
    text: "Read the policy wording",
  });
  await expect(page.getByText("In progress")).toBeVisible();
  await expect(page.getByText("Read the policy wording")).toBeVisible();
  await approve(request, "CLM-1004", 186);
  await post(request, "CLM-1004", "payment", { amount: 186 });
  await expect(page.getByText(/^Paid on/)).toBeVisible();
});

test("a payout over the limit waits for a handler", async ({
  page,
  request,
}) => {
  await approve(request, "CLM-1003", 3750);
  const refused = await post(request, "CLM-1003", "payment", { amount: 3750 });
  expect(refused.status()).toBe(409);

  await page.goto("/#/claims/CLM-1003");
  await expect(page.getByText(/^Not paid/)).toBeVisible();
  await page.getByLabel("Handler").selectOption("Dana Whitfield");
  await page.getByRole("button", { name: "Sign off and pay" }).click();
  await expect(
    page.getByText(/^Signed off by Dana Whitfield and paid/),
  ).toBeVisible();
  await expect(page.getByText("Sign-off needed")).toBeHidden();
});

test("the instructions are read only", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("link", { name: "Agent instructions" }).click();
  await expect(page.getByText("You run the claims queue")).toBeVisible();
  await expect(page.getByText("You are working one claim")).toBeVisible();
  await expect(page.getByRole("textbox")).toHaveCount(0);
});

test("the to-do list fills in and is ticked off", async ({ page, request }) => {
  await page.goto("/");
  await expect(page.getByRole("link", { name: /^CLM-/ })).toHaveCount(25);
  await expect(page.getByText("The agent's to-do list")).toBeHidden();

  const started = await request.post("/api/runs", { data: { max_claims: 2 } });
  const { run_id } = (await started.json()) as { run_id: number };
  const save = (first: string, second: string) =>
    request.put(`/api/runs/${String(run_id)}/todos`, {
      data: {
        todos: [
          { text: "CLM-1010: work the claim", status: first },
          { text: "CLM-1011: work the claim", status: second },
        ],
      },
    });
  const items = page
    .getByRole("region", { name: "The agent's to-do list" })
    .getByRole("listitem");

  await expect(page.getByText("The agent is planning its work.")).toBeVisible();
  await save("in_progress", "to_do");
  await expect(items).toHaveText([/^In progress/, /^To do/]);
  await save("done", "left_for_handler");
  await expect(items).toHaveText([/^Done/, /^Left for a handler/]);
  await request.post(`/api/runs/${String(run_id)}/finish`, {
    data: { summary: "One claim declined and one left for a handler." },
  });
  await expect(page.getByText("One claim declined and one left")).toBeVisible();
});

test("a failed claim shows both attempts and why", async ({
  page,
  request,
}) => {
  for (const [thread, reason] of [
    ["t1", "The agent took too many steps."],
    ["t2", "The agent stopped without a decision."],
  ]) {
    await post(request, "CLM-1012", "start", { thread_id: thread });
    await post(request, "CLM-1012", "steps", {
      kind: "tool_result",
      text: "Read the claims manual: 9. Repeat claims",
    });
    await post(request, "CLM-1012", "failure", { reason });
  }
  await page.goto("/#/claims/CLM-1012");
  await expect(page.getByText("Left for a handler")).toBeVisible();
  await expect(page.getByText("9. Repeat claims")).toHaveCount(2);
  await expect(page.getByText(/failed. The agent took too many/)).toBeVisible();
  await expect(page.getByText(/failed. The agent stopped/)).toBeVisible();
});
