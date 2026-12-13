import { Bot, Plus, RefreshCw } from "lucide-react";
import { useRef, useState, type FormEvent } from "react";
import { Status } from "../../components/ui/Primitives";
import type { AsyncState } from "../../core/hooks/useAsyncResource";
import { addAgentSeat, removeMember, type AgentRequest, type AgentRoster, type AgentSeat } from "./api";

type SeatKey = { userId: string; name: string; origin: string; token: string };

function PeerKey({ grant, onDismiss }: { grant: SeatKey; onDismiss: () => void }) {
  const [feedback, setFeedback] = useState("");
  async function copy() {
    try {
      await navigator.clipboard.writeText(grant.token);
      setFeedback("Key copied.");
    } catch {
      setFeedback("Copy failed. Use a secure browser connection and try again.");
    }
  }
  return <section aria-label="A2A connection" className="live-sheet">
    <div className="sheet-recovery">
      <strong>Connect {grant.name}</strong>
      <p>Use <code>{grant.origin}</code> as the peer URL. Save this key in the agent’s private
        configuration. Keep it out of chat. You cannot retrieve it after dismissal, leaving this
        game or reloading the page.</p>
      <label>AI player bearer key<input type="password" readOnly autoComplete="off" value={grant.token} /></label>
      <div className="game-status-actions">
        <button type="button" className="button primary" onClick={() => void copy()}>Copy key</button>
        <button type="button" className="button" onClick={onDismiss}>Dismiss key</button>
      </div>
      {feedback && <p role="status">{feedback}</p>}
    </div>
  </section>;
}

function StartingSheet({ character }: { character: NonNullable<AgentSeat["character"]> }) {
  return <details className="character-sheet">
    <summary><strong>{character.name}</strong> · Level {character.level} {character.species} {character.class_name}</summary>
    <div className="live-sheet">
      <div className="sheet-hero">
        <div><span>Max HP</span><strong>{character.maximum_hit_points}</strong></div>
        <div><span>HP roll</span><strong>{character.rolls.hp_die}</strong></div>
        <div><span>Armor class</span><strong>{character.armor_class}</strong></div>
        <div><span>Armor roll</span><strong>{character.rolls.armor_die}</strong></div>
      </div>
      <div className="ability-grid" role="group" aria-label="Starting abilities">
        {Object.entries(character.ability_scores).map(([ability, score]) =>
          <div key={ability}><span title={ability}>{ability.slice(0, 3).toUpperCase()}</span><strong>{score}</strong></div>)}
      </div>
      <p><strong>{character.background}</strong> · {character.backstory}</p>
      <p><strong>Motive</strong> · {character.motive}</p>
      <p><strong>Bond</strong> · {character.bond}</p>
    </div>
  </details>;
}

export function AgentPlayers({ gameId, roster, busy, onBusy, onChange }: {
  gameId: string;
  roster: AsyncState<AgentRoster> & { reload: () => void };
  busy: boolean;
  onBusy: (busy: boolean) => void;
  onChange: () => Promise<void>;
}) {
  const [name, setName] = useState("");
  const [chosen, setChosen] = useState<AgentRequest["provider"]>("A2A");
  const [grant, setGrant] = useState<SeatKey | null>(null);
  const [error, setError] = useState("");
  const retry = useRef<AgentRequest | null>(null);
  const { data, loading } = roster;
  const configured = data?.local_model || data?.hosted_model;
  const mode = data?.hosted_model ? "HOSTED" : "LOCAL";
  const provider = data?.origin && chosen !== mode ? "A2A" : mode;

  async function save(input: AgentRequest) {
    onBusy(true);
    setError("");
    try {
      const result = await addAgentSeat(gameId, input);
      if (retry.current?.request_id === input.request_id) {
        retry.current = null;
        if (name.trim() === input.display_name && provider === input.provider) setName("");
      }
      if (result.token && input.provider === "A2A") {
        setGrant({ userId: result.seat.user_id, name: result.seat.display_name,
          origin: result.origin, token: result.token });
      }
    } catch {
      // A provider failure may occur after a seat has been reserved.
      setError("Could not finish adding the AI player. Check available seats and the provider, then retry the same request.");
    } finally {
      await onChange();
      onBusy(false);
    }
  }

  function add(event: FormEvent) {
    event.preventDefault();
    const display_name = name.trim();
    if (busy || grant || !display_name || !data || !(configured || data.origin)) return;
    if (retry.current?.display_name !== display_name || retry.current.provider !== provider) {
      if (!crypto.randomUUID) {
        setError("Use localhost or HTTPS to create an AI player.");
        return;
      }
      retry.current = { request_id: crypto.randomUUID(), display_name, provider };
    }
    void save(retry.current);
  }

  async function remove(seat: AgentSeat) {
    onBusy(true);
    setError("");
    try {
      await removeMember(gameId, seat.user_id);
      if (seat.user_id === grant?.userId) setGrant(null);
      if (retry.current?.request_id === seat.request_id) retry.current = null;
      await onChange();
    } catch {
      setError("Could not remove this AI player. Refresh the roster and try again.");
    } finally {
      onBusy(false);
    }
  }

  return <section aria-label="AI players" className="dm-section">
    <div className="section-title">
      <div><span className="section-kicker">Autonomous seats</span><h3>AI players</h3></div>
      <button type="button" className="button" aria-label="Refresh AI players" disabled={loading || busy}
        onClick={() => { setError(""); roster.reload(); }}><RefreshCw size={14} />Refresh</button>
    </div>
    {grant && <PeerKey grant={grant} onDismiss={() => setGrant(null)} />}
    {loading && <p role="status">Loading AI players…</p>}
    {busy && <p role="status">Updating AI players…</p>}
    {roster.error && <p role="alert">Could not load AI players. Refresh to try again.</p>}
    {error && <p role="alert" className="field-error">{error}</p>}
    {data && <>
      {data.items.map(seat => <article className="live-sheet" key={seat.user_id} aria-label={seat.display_name}>
        <div className="stack-row">
          <span className="row-icon"><Bot size={16} /></span>
          <div><strong>{seat.display_name}</strong><small>
            {seat.provider === "A2A" ? "A2A agent" : "Configured model"}
            {seat.model && seat.model !== "A2A" && " · " + seat.model}
          </small></div>
          <Status value={seat.status} />
          <button type="button" className="button" disabled={busy} aria-label={`Remove AI player ${seat.display_name}`}
            onClick={() => void remove(seat)}>Remove</button>
        </div>
        {seat.character && <StartingSheet character={seat.character} />}
        {seat.status === "WAITING" && (seat.provider !== "A2A" ?
          <div className="game-status-actions">
            <button type="button" className="button" disabled={busy || seat.provider !== mode || !configured}
              onClick={() => void save({ display_name: seat.display_name, request_id: seat.request_id,
                provider: seat.provider })}>
              Retry character creation for {seat.display_name}
            </button>
            {(!configured || seat.provider !== mode) && <p>Enable the original character creation model to retry.</p>}
            {seat.provider === "HOSTED" && <p>Retrying sends the character brief to a hosted model and may cost credits.</p>}
          </div> :
          <p>Waiting for the agent to create a character. If the key is lost, remove this unused seat and add it again.</p>
        )}
      </article>)}
      {data.origin || configured ?
        <form className="management-form" onSubmit={add}>
          <label>AI player name<input required maxLength={60} placeholder="Iris" value={name} disabled={busy}
            onChange={event => setName(event.target.value)} /></label>
          <label>AI provider<select value={provider} disabled={busy}
            onChange={event => setChosen(event.target.value === mode ? mode : "A2A")}>
            <option value="A2A" disabled={!data.origin}>Hermes or Iris (A2A)</option>
            <option value={mode} disabled={!configured}>{mode === "HOSTED" ? "Hosted model" : "Configured model"}</option>
          </select></label>
          <button type="submit" className="button primary" disabled={busy || !name.trim() || Boolean(grant)}>
            <Plus size={14} />Add AI player
          </button>
          <div className="management-description">
            {provider === "A2A" ? "The agent connects with a private key, rolls a character and plays it."
              : <><strong>{configured}</strong> creates the character. The game’s autonomous runner plays it.
                {mode === "HOSTED" && " This sends the character brief to a hosted model and may cost credits."}</>}
            {grant && " Save and dismiss the current key before adding another seat."}
          </div>
        </form> :
        <p>Enable A2A or configure a character creation model on the server to add AI players.</p>}
    </>}
  </section>;
}
