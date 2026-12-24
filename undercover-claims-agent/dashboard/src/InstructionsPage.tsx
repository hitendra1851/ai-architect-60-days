import { useApi } from "./api";

export function InstructionsPage() {
  const { data, error } = useApi<{ text: string }>("/instructions");
  return (
    <>
      <h1>Agent instructions</h1>
      <p>
        What the UnderCover Agent is told before it works a claim. Read only.
      </p>
      {error && <p role="alert">{error}</p>}
      {data && <pre className="panel instructions">{data.text}</pre>}
    </>
  );
}
