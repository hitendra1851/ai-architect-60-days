import { type SubmitEvent, useState } from "react";
import { type Handler, signOff, useApi } from "./api";
import { money } from "./format";

interface Props {
  claimId: string;
  payout: number;
  onDone: () => Promise<void>;
}

export function SignOffPanel({ claimId, payout, onDone }: Readonly<Props>) {
  const { data: handlers } = useApi<Handler[]>("/handlers");
  const [handlerId, setHandlerId] = useState("");
  const [error, setError] = useState<string>();
  const [sending, setSending] = useState(false);

  async function submit(event: SubmitEvent) {
    event.preventDefault();
    setSending(true);
    try {
      await signOff(claimId, handlerId);
      await onDone();
    } catch (reason) {
      setError((reason as Error).message);
      setSending(false);
    }
  }

  return (
    <section className="panel" aria-labelledby="sign-off">
      <h2 id="sign-off">Sign-off needed</h2>
      <p>
        This payout is over $1,000.00, so a handler must sign it off before it
        is paid.
      </p>
      <form onSubmit={(event) => void submit(event)}>
        <label>
          Handler
          <select
            required
            value={handlerId}
            onChange={(event) => {
              setHandlerId(event.target.value);
            }}
          >
            <option value="">Choose your name</option>
            {handlers?.map((handler) => (
              <option key={handler.handler_id} value={handler.handler_id}>
                {handler.name}
              </option>
            ))}
          </select>
        </label>
        <button type="submit" disabled={sending}>
          Sign off and pay {money(payout)}
        </button>
      </form>
      {error && <p role="alert">{error}</p>}
    </section>
  );
}
