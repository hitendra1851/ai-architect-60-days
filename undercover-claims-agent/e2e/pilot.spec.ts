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
  await expect(page.getByText("You are the UnderCover Agent.")).toBeVisible();
  await expect(page.getByRole("textbox")).toHaveCount(0);
});
