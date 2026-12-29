import { type ClaimSummary, type Status, useApi } from "./api";
import { money, OUTCOME_LABELS, STATUS_LABELS, words } from "./format";
import { RunPanel } from "./RunPanel";
import { StatusBadge } from "./StatusBadge";

function Row({ claim }: Readonly<{ claim: ClaimSummary }>) {
  return (
    <tr>
      <td>
        <a className="mono" href={`#/claims/${claim.claim_id}`}>
          {claim.claim_id}
        </a>
      </td>
      <td>{claim.customer_name}</td>
      <td>
        {words(claim.claim_type)}
        <span className="detail">{claim.summary}</span>
      </td>
      <td className="mono number">{money(claim.amount_claimed)}</td>
      <td>
        <StatusBadge status={claim.status} />
      </td>
      <td>{claim.decision && OUTCOME_LABELS[claim.decision]}</td>
      <td className="mono number">{claim.payout ? money(claim.payout) : ""}</td>
    </tr>
  );
}

export function QueuePage() {
  const { data: claims, error } = useApi<ClaimSummary[]>("/claims");
  return (
    <>
      <h1>Claims queue</h1>
      {error && <p role="alert">{error}</p>}
      {claims && (
        <>
          <dl className="counts">
            {(Object.keys(STATUS_LABELS) as Status[]).map((status) => (
              <div key={status} className={`panel count ${status}`}>
                <dt>{STATUS_LABELS[status]}</dt>
                <dd>{claims.filter((c) => c.status === status).length}</dd>
              </div>
            ))}
          </dl>
          <RunPanel />
          <div className="panel table">
            <table>
              <thead>
                <tr>
                  <th>Claim</th>
                  <th>Customer</th>
                  <th>What happened</th>
                  <th className="number">Claimed</th>
                  <th>Status</th>
                  <th>Decision</th>
                  <th className="number">Payout</th>
                </tr>
              </thead>
              <tbody>
                {claims.map((claim) => (
                  <Row key={claim.claim_id} claim={claim} />
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </>
  );
}
