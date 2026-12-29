import type { Outcome, Status, TodoStatus } from "./api";

export const STATUS_LABELS: Record<Status, string> = {
  waiting: "Waiting",
  in_progress: "In progress",
  waiting_for_signoff: "Waiting for sign-off",
  decided: "Decided",
  left_for_handler: "Left for a handler",
};

export const TODO_LABELS: Record<TodoStatus, string> = {
  to_do: "To do",
  in_progress: "In progress",
  done: "Done",
  left_for_handler: "Left for a handler",
};

export const OUTCOME_LABELS: Record<Outcome, string> = {
  approve: "Approved",
  decline: "Declined",
  refer: "Referred",
};

const dollars = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
});

export function money(amount: number): string {
  return dollars.format(amount);
}

/** "2026-06-24" as "Jun 24, 2026". */
export function day(date: string): string {
  return new Date(`${date}T00:00:00`).toLocaleDateString("en-US", {
    dateStyle: "medium",
  });
}

export function time(moment: string): string {
  return new Date(moment).toLocaleTimeString("en-US");
}

export function dayAndTime(moment: string): string {
  return new Date(moment).toLocaleString("en-US", {
    dateStyle: "medium",
    timeStyle: "short",
  });
}

/** "baggage_delay" as "Baggage delay". */
export function words(name: string): string {
  const text = name.replaceAll("_", " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}
