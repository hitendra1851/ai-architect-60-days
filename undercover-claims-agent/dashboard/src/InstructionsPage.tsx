import { type Instructions, useApi } from "./api";

export function InstructionsPage() {
  const { data, error } = useApi<Instructions>("/instructions");
  return (
    <>
      <h1>Agent instructions</h1>
      <p>What the UnderCover Agent is told before it starts. Read only.</p>
      {error && <p role="alert">{error}</p>}
      {data && (
        <>
          <h2>Running the queue</h2>
          <pre className="panel instructions">{data.queue}</pre>
          <h2>Working a claim</h2>
          <pre className="panel instructions">{data.claim}</pre>
        </>
      )}
    </>
  );
}
