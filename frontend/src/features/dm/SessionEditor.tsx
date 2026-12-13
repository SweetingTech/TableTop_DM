import { useState, type FormEvent } from "react";
import { createSession, updateSession, type HostedSession } from "./api";

function localTime(value?: string | null) {
  if (!value) return "";
  const time = new Date(value);
  return new Date(time.getTime() - time.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
}

export function SessionEditor({ gameId, session, onSaved, onCancel }: {
  gameId: string;
  session?: HostedSession;
  onSaved: () => Promise<void>;
  onCancel?: () => void;
}) {
  const [title, setTitle] = useState(session?.title ?? "");
  const [schedule, setSchedule] = useState(localTime(session?.scheduled_for));
  const [status, setStatus] = useState(session?.status ?? "SCHEDULED");
  const [notes, setNotes] = useState(session?.public_notes ?? "");
  const [privateNotes, setPrivateNotes] = useState(session?.dm_notes ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function submit(event: FormEvent) {
    event.preventDefault();
    setError("");
    setBusy(true);
    try {
      const input = { title: title.trim(), status, scheduled_for: schedule ? new Date(schedule).toISOString() : null,
        public_notes: notes, dm_notes: privateNotes };
      if (session) await updateSession(gameId, session.session_id, input);
      else await createSession(gameId, input);
      setTitle(""); setSchedule(""); setStatus("SCHEDULED"); setNotes(""); setPrivateNotes("");
      await onSaved();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not save session");
    } finally {
      setBusy(false);
    }
  }
  return <form className="management-form session-editor" onSubmit={submit}>
    <label>Session title<input required maxLength={160} value={title} onChange={e => setTitle(e.target.value)} /></label>
    <label>Session status<select value={status} onChange={e => setStatus(e.target.value)}>
      <option value="SCHEDULED">Scheduled</option><option value="LIVE">Live</option>
      <option value="PAUSED">Paused</option><option value="COMPLETED">Completed</option>
      <option value="CANCELLED">Cancelled</option>
    </select></label>
    <label className="management-description">Scheduled for (local time)
      <input type="datetime-local" value={schedule} onChange={e => setSchedule(e.target.value)} />
    </label>
    <label>Public notes<textarea maxLength={16000} value={notes} onChange={e => setNotes(e.target.value)} /></label>
    <label>Private DM notes<textarea maxLength={16000} value={privateNotes} onChange={e => setPrivateNotes(e.target.value)} /></label>
    {error && <p role="alert">{error}</p>}
    <div className="form-actions">
      <button className="button primary" type="submit" disabled={busy || !title.trim()}>{session ? "Save session" : "Add session"}</button>
      {onCancel && <button className="button" type="button" onClick={onCancel} disabled={busy}>Cancel edit</button>}
    </div>
  </form>;
}
