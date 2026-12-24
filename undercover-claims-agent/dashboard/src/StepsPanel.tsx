import { type Step, useApi } from "./api";
import { time } from "./format";

export function StepsPanel({ claimId }: Readonly<{ claimId: string }>) {
  const { data: steps } = useApi<Step[]>(`/claims/${claimId}/steps`);
  return (
    <section className="panel" aria-labelledby="steps">
      <h2 id="steps">What the agent did</h2>
      {steps?.length === 0 && (
        <p>The agent has not worked on this claim yet.</p>
      )}
      <ol className="steps" aria-live="polite">
        {steps?.map((step) => (
          <li key={step.step_id} className={step.kind}>
            <time className="mono" dateTime={step.created_at}>
              {time(step.created_at)}
            </time>
            <span>{step.text}</span>
          </li>
        ))}
      </ol>
    </section>
  );
}
