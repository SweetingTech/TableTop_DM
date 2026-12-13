import { useState } from "react";
import { useAppContext } from "../../app/AppContext";
import { useAsyncResource } from "../../core/hooks/useAsyncResource";
import { answerInvitation, listInvitations, type TableInvitation } from "../player/api";
import { listSessions } from "./api";

export function TableInvitations({ role, onChange }: {
  role: TableInvitation["membership_role"];
  onChange: () => Promise<void>;
}) {
  const { worlds } = useAppContext();
  const invites = useAsyncResource(listInvitations, []);
  const [pending, setPending] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  async function respond(invite: TableInvitation, accept: boolean) {
    setPending(true);
    setError("");
    setMessage("");
    try {
      await answerInvitation(invite, accept);
      setMessage(accept
        ? role === "PLAYER" ? "Joined. The DM can now assign your character." : "Joined as co-DM."
        : "Invitation declined.");
      invites.reload();
      await onChange();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Response failed");
    } finally {
      setPending(false);
    }
  }
  return <div className="table-invitations">
    <button type="button" className="button" disabled={pending || invites.loading} onClick={() => {
      setError(""); setMessage(""); invites.reload();
    }}>Check invitations</button>
    {invites.loading && <span role="status">Checking invitations…</span>}
    {(invites.error || error) && <p role="alert">{invites.error || error}</p>}
    {message && <p role="status">{message}</p>}
    {invites.data?.filter(row => row.membership_role === role).map(invite =>
      <article key={invite.game_id}>
        <strong>{invite.name}</strong>
        <p>{worlds.find(world => world.world_id === invite.world_id)?.name} · {role === "PLAYER" ? "Player" : "Co-DM"}
          {invite.character_name && " · Suggested character: " + invite.character_name}</p>
        <div className="game-status-actions">
          <button type="button" className="button primary" disabled={pending} onClick={() => void respond(invite, true)}>Accept invitation</button>
          <button type="button" className="button" disabled={pending} onClick={() => void respond(invite, false)}>Decline</button>
        </div>
      </article>)}
  </div>;
}

export function PublicSessions({ gameId }: { gameId: string }) {
  const [open, setOpen] = useState(false);
  const sessions = useAsyncResource(() => open ? listSessions(gameId, "player") : Promise.resolve([]), [gameId, open]);
  return <>
    <button type="button" className="button" aria-expanded={open} onClick={() => setOpen(!open)}>Session notes</button>
    {open && (sessions.loading ? <p role="status">Loading sessions…</p> :
      sessions.error ? <p role="alert">{sessions.error}</p> :
      sessions.data?.length ? sessions.data.map(row => <div className="table-note" key={row.session_id}>
        <strong>{row.title} · {row.status}</strong>
        <small>{row.scheduled_for ? new Date(row.scheduled_for).toLocaleString() : "Unscheduled"}</small>
        <p>{row.public_notes || "No public notes yet."}</p>
      </div>) : <p>No sessions yet.</p>)}
  </>;
}
