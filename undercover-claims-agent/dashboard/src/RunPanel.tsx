import { type Run, useApi } from "./api";
import { dayAndTime, TODO_LABELS } from "./format";

export function RunPanel() {
  const { data: run } = useApi<Run | null>("/runs/current");
  if (!run) return null;
  const finished = run.todos.filter(
    ({ status }) => status === "done" || status === "left_for_handler",
  ).length;
  return (
    <section className="panel" aria-labelledby="run">
      <h2 id="run">The agent's to-do list</h2>
      <p className="quiet">
        {run.finished_at
          ? `Run finished ${dayAndTime(run.finished_at)}`
          : `Run started ${dayAndTime(run.started_at)}`}
        {run.todos.length > 0 &&
          `, ${String(finished)} of ${String(run.todos.length)} items finished`}
      </p>
      {run.todos.length === 0 && !run.finished_at && (
        <p>The agent is planning its work.</p>
      )}
      <ol className="todos" aria-live="polite">
        {run.todos.map((todo, position) => (
          <li key={position}>
            <span className={`badge ${todo.status}`}>
              {TODO_LABELS[todo.status]}
            </span>
            <span>{todo.text}</span>
          </li>
        ))}
      </ol>
      {run.summary && (
        <>
          <h3>Summary</h3>
          <p className="summary">{run.summary}</p>
        </>
      )}
    </section>
  );
}
