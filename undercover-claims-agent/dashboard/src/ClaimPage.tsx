import { type Claim, useApi } from "./api";
import { ClaimRecord } from "./ClaimRecord";
import { dayAndTime, money, OUTCOME_LABELS, words } from "./format";
import { SignOffPanel } from "./SignOffPanel";
import { StatusBadge } from "./StatusBadge";
import { StepsPanel } from "./StepsPanel";

function paymentText({ payment, status }: Claim): string {
  if (payment) {
    const by = payment.signed_off_by;
    const signed = by ? `Signed off by ${by} and paid` : "Paid";
    return `${signed} on ${dayAndTime(payment.paid_at)}`;
  }
  return status === "waiting_for_signoff"
    ? "Not paid. Waiting for a handler's sign-off"
    : "Not paid yet";
}

function DecisionPanel({ claim }: Readonly<{ claim: Claim }>) {
  const { decision } = claim;
  if (!decision) return null;
  return (
    <section className="panel" aria-labelledby="decision">
      <h2 id="decision">Decision</h2>
      <p className="outcome">
        {OUTCOME_LABELS[decision.decision]}
        {decision.decision === "approve" && (
          <span className="mono"> {money(decision.payout)}</span>
        )}
      </p>
      <p>{decision.reason}</p>
      <dl className="facts">
        <div>
          <dt>Section relied on</dt>
          <dd>{decision.policy_section}</dd>
        </div>
        {decision.decision === "approve" && (
          <div>
            <dt>Payment</dt>
            <dd>{paymentText(claim)}</dd>
          </div>
        )}
      </dl>
    </section>
  );
}

export function ClaimPage({ claimId }: Readonly<{ claimId: string }>) {
  const { data: claim, error, reload } = useApi<Claim>(`/claims/${claimId}`);
  return (
    <>
      <a href="#/">Back to the queue</a>
      {error && <p role="alert">{error}</p>}
      {claim && (
        <>
          <div className="title">
            <h1>
              <span className="mono">{claim.claim_id}</span>{" "}
              {claim.customer_name}
            </h1>
            <StatusBadge status={claim.status} />
          </div>
          <p>
            {words(claim.claim_type)}: {claim.summary}
          </p>
          <DecisionPanel claim={claim} />
          {claim.status === "waiting_for_signoff" && claim.decision && (
            <SignOffPanel
              claimId={claimId}
              payout={claim.decision.payout}
              onDone={reload}
            />
          )}
          <StepsPanel claimId={claimId} />
          <ClaimRecord claim={claim} />
        </>
      )}
    </>
  );
}
