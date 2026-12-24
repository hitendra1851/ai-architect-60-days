import type { ReactNode } from "react";
import type { Claim, Policy, PreviousClaim } from "./api";
import { day, money, words } from "./format";

function Fact({
  label,
  children,
}: Readonly<{ label: string; children: ReactNode }>) {
  return (
    <div>
      <dt>{label}</dt>
      <dd>{children}</dd>
    </div>
  );
}

function PolicyPanel({ policy }: Readonly<{ policy: Policy }>) {
  const { trip } = policy;
  return (
    <section className="panel">
      <h2>Policy</h2>
      <dl className="facts">
        <Fact label="Policy">
          <span className="mono">{policy.policy_id}</span>
        </Fact>
        <Fact label="Plan">{words(policy.plan)}</Fact>
        <Fact label="Add-ons">
          {policy.add_ons.map(words).join(", ") || "None"}
        </Fact>
        <Fact label="Bought">
          {day(policy.purchased_on)}, {policy.sold_through}
        </Fact>
        <Fact label="Trip">
          {trip.destination}, {day(trip.departs_on)} to {day(trip.returns_on)}
        </Fact>
        <Fact label="Trip cost">
          <span className="mono">{money(trip.trip_cost)}</span>
        </Fact>
        <Fact label="Travelers">{policy.travelers.join(", ")}</Fact>
      </dl>
    </section>
  );
}

function HistoryPanel({ claims }: Readonly<{ claims: PreviousClaim[] }>) {
  return (
    <section className="panel">
      <h2>Claim history</h2>
      {claims.length === 0 && <p>No earlier claims.</p>}
      <ul className="history">
        {claims.map((claim) => (
          <li key={claim.claim_id}>
            <span className="mono">{claim.claim_id}</span>{" "}
            {day(claim.incident_date)}: {claim.summary}. {words(claim.outcome)},{" "}
            <span className="mono">{money(claim.amount_paid)}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function ClaimRecord({ claim }: Readonly<{ claim: Claim }>) {
  return (
    <div className="columns">
      <div>
        <section className="panel">
          <h2>Customer&apos;s story</h2>
          <p>{claim.story}</p>
          <dl className="facts">
            <Fact label="Incident">
              {day(claim.incident_date)}, {claim.incident_location}
            </Fact>
            <Fact label="Submitted">{day(claim.submitted_on)}</Fact>
          </dl>
        </section>
        <section className="panel">
          <h2>Documents</h2>
          {claim.documents.length === 0 && <p>No documents attached.</p>}
          {claim.documents.map((document) => (
            <article key={document.name}>
              <h3>{document.name}</h3>
              <p>{document.content}</p>
            </article>
          ))}
        </section>
      </div>
      <div>
        <section className="panel">
          <h2>Items claimed</h2>
          <table>
            <tbody>
              {claim.items.map((item) => (
                <tr key={item.description}>
                  <td>
                    {item.description}
                    <span className="detail">{words(item.category)}</span>
                  </td>
                  <td className="mono number">{money(item.amount)}</td>
                </tr>
              ))}
            </tbody>
            <tfoot>
              <tr>
                <th scope="row">Total claimed</th>
                <td className="mono number">{money(claim.amount_claimed)}</td>
              </tr>
            </tfoot>
          </table>
        </section>
        <PolicyPanel policy={claim.policy} />
        <HistoryPanel claims={claim.previous_claims} />
      </div>
    </div>
  );
}
