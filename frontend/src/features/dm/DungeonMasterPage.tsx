import {
  BookOpen,
  CalendarClock,
  Crown,
  Eye,
  Play,
  Plus,
  ShieldAlert,
  Swords,
  UserPlus,
  Users,
} from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { useAppContext } from "../../app/AppContext";
import { EmptyState, LoadingState } from "../../components/ui/States";
import { PageHeader, Status } from "../../components/ui/Primitives";
import { ApiError } from "../../core/api/client";
import { useAsyncResource } from "../../core/hooks/useAsyncResource";
import { AgentPlayers } from "./AgentPlayers";
import { SessionEditor } from "./SessionEditor";
import { TableInvitations } from "./TableInvitations";
import type { HostedGame } from "../player/api";
import * as api from "./api";
import type { HostedSession } from "./api";

export default function DungeonMasterPage() {
  const { worlds, activeWorldId } = useAppContext();
  const [games, setGames] = useState<HostedGame[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [sessions, setSessions] = useState<HostedSession[]>([]);
  const [eligible, setEligible] = useState<api.RosterUser[]>([]);
  const latest = useRef(0);
  const [loadedId, setLoadedId] = useState("");
  const [showCreate, setShowCreate] = useState(false);
  const [loading, setLoading] = useState(true);
  const [agentBusy, setAgentBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  async function reload() {
    const request = ++latest.current;
    setLoading(true);
    try {
      const rows = await api.listGames();
      if (request !== latest.current) return;
      setGames(rows);
      const nextId = rows.some((row) => row.game_id === selectedId)
        ? selectedId
        : (rows[0]?.game_id ?? "");
      setSelectedId(nextId);
      const selected = rows.find((row) => row.game_id === nextId);
      if (selected) {
        const [sessionRows, userRows] = await Promise.all([
          api.listSessions(selected.game_id),
          api.eligibleUsers(selected.world_id),
        ]);
        if (request !== latest.current) return;
        setLoadedId(nextId);
        setSessions(sessionRows);
        setEligible(userRows);
      } else {
        setSessions([]);
        setEligible([]);
      }
      setError("");
    } catch (reason) {
      if (request !== latest.current) return;
      // Keep the one-time key and drafts if a refresh loses its connection.
      if (selectedId && selectedId === loadedId && reason instanceof ApiError &&
          (reason.status === 0 || reason.status >= 500)) {
        setError("Unable to refresh the roster. Showing the last loaded game.");
        return;
      }
      setLoadedId("");
      setSessions([]);
      setEligible([]);
      setGames([]);
      setError(
        reason instanceof Error
          ? reason.message
          : "Unable to load DM dashboard",
      );
    } finally {
      if (request === latest.current) setLoading(false);
    }
  }
  useEffect(() => {
    const pending = window.setTimeout(() => void reload(), 0);
    return () => window.clearTimeout(pending);
    // The reload closure intentionally tracks the selected game identifier.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedId]);
  const selected = games.find((row) => row.game_id === selectedId) ?? null;
  async function operation(work: () => Promise<unknown>, success: string) {
    setError("");
    setMessage("");
    try {
      await work();
      setMessage(success);
      await reload();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Operation failed");
    }
  }

  return (
    <div className="page dm-page">
      <PageHeader
        title="Dungeon Master"
        description="Prepare campaigns, host live games, manage players, and run sessions from behind the screen."
        actions={<>
          <Link className="button" to="/dm/campaign"><BookOpen size={15} />Campaign console</Link>
          <button
            className="button primary"
            type="button"
            disabled={agentBusy}
            onClick={() => setShowCreate((value) => !value)}
          >
            <Plus size={15} />
            Host a game
          </button>
        </>}
      />
      {error || message ? (
        <div
          className={`toast ${error ? "error" : "success"}`}
          role={error ? "alert" : "status"}
        >
          {error || message}
        </div>
      ) : null}
      <div className="dm-tool-rail">
        <div>
          <Crown />
          <span>Campaign authority</span>
          <strong>Narrate, adjudicate, and pace</strong>
        </div>
        <div>
          <Swords />
          <span>Encounter control</span>
          <strong>Initiative, monsters, and outcomes</strong>
        </div>
        <div>
          <Eye />
          <span>Hidden information</span>
          <strong>DM notes, secrets, and NPC intent</strong>
        </div>
        <div>
          <ShieldAlert />
          <span>Table safety</span>
          <strong>Boundaries and session expectations</strong>
        </div>
      </div>
      <TableInvitations role="CO_DM" onChange={reload} />
      {showCreate ? (
        <CreateGame
          key={activeWorldId}
          disabled={agentBusy}
          worlds={worlds.filter((world) =>
            activeWorldId ? world.world_id === activeWorldId : true,
          )}
          onCancel={() => setShowCreate(false)}
          onSave={(payload) =>
            operation(async () => {
              const created = await api.createGame(payload);
              setShowCreate(false);
              setSelectedId(created.game_id);
            }, "Game created.")
          }
        />
      ) : null}
      <div className="dm-layout">
        <section className="panel dm-game-list">
          <div className="panel-heading">
            <div>
              <span className="section-kicker">Campaigns</span>
              <h2>Hosted games</h2>
              <button type="button" className="button" disabled={loading || agentBusy} onClick={() => void reload()}>Refresh roster</button>
            </div>
            <BookOpen size={18} />
          </div>
          {loading ? (
            <LoadingState label="Loading hosted games" />
          ) : games.length ? (
            <div className="selection-list">
              {games.map((game) => (
                <button
                  type="button"
                  className={`selection-row ${selectedId === game.game_id ? "selected" : ""}`}
                  key={game.game_id}
                  disabled={agentBusy}
                  onClick={() => { latest.current++; setSelectedId(game.game_id); }}
                >
                  <span className="entity-sigil">
                    <Crown size={15} />
                  </span>
                  <span>
                    <strong>{game.name}</strong>
                    <small>
                      {game.members.filter(m => m.membership_role === "PLAYER" && !["LEFT", "REMOVED"].includes(m.status)).length}/{game.max_players} seats ·{" "}
                      {game.description || "No summary"}
                    </small>
                  </span>
                  <Status value={game.status} />
                </button>
              ))}
            </div>
          ) : (
            <EmptyState
              title="No hosted games"
              detail="Create a game for a world where you have the DM role."
            />
          )}
        </section>
        <section className="panel dm-command">
          {selected && selected.game_id === loadedId ? (
            <GameCommand
              key={selected.game_id}
              game={selected}
              onReload={reload}
              sessions={sessions}
              eligible={eligible}
              agentBusy={agentBusy}
              onAgentBusy={setAgentBusy}
              onOperation={operation}
            />
          ) : (
            <EmptyState
              title="Select a game"
              detail="Game status, roster, and session controls will appear here."
            />
          )}
        </section>
      </div>
    </div>
  );
}

function CreateGame({
  worlds,
  disabled,
  onSave,
  onCancel,
}: {
  worlds: { world_id: string; name: string }[];
  disabled: boolean;
  onSave: (payload: Record<string, unknown>) => Promise<void>;
  onCancel: () => void;
}) {
  const [worldId, setWorldId] = useState(worlds[0]?.world_id ?? "");
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [limit, setLimit] = useState("6");
  async function submit(event: FormEvent) {
    event.preventDefault();
    await onSave({ world_id: worldId, name, description, max_players: Number(limit) });
  }
  return (
    <section className="panel creation-workspace">
      <div className="panel-heading">
        <div>
          <span className="section-kicker">New campaign table</span>
          <h2>Host a game</h2>
        </div>
      </div>
      <form className="management-form" onSubmit={submit}>
        <label>
          World
          <select
            value={worldId}
            onChange={(event) => setWorldId(event.target.value)}
          >
            {worlds.map((world) => (
              <option key={world.world_id} value={world.world_id}>
                {world.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Game name
          <input
            value={name}
            onChange={(event) => setName(event.target.value)}
          />
        </label>
        <label>Player seats
          <input type="number" required min={1} max={20} value={limit} onChange={event => setLimit(event.target.value)} />
        </label>
        <label className="management-description">
          Description
          <textarea
            value={description}
            onChange={(event) => setDescription(event.target.value)}
          />
        </label>
        <div className="form-actions">
          <button
            className="button primary"
            disabled={disabled || !worldId || !name}
            type="submit"
          >
            Create game
          </button>
          <button className="button" type="button" onClick={onCancel}>
            Cancel
          </button>
        </div>
      </form>
    </section>
  );
}

function GameCommand({
  game,
  sessions,
  eligible,
  onOperation,
  onReload,
  agentBusy,
  onAgentBusy,
}: {
  game: HostedGame;
  sessions: HostedSession[];
  eligible: api.RosterUser[];
  onReload: () => Promise<void>;
  agentBusy: boolean;
  onAgentBusy: (busy: boolean) => void;
  onOperation: (work: () => Promise<unknown>, success: string) => Promise<void>;
}) {
  const [editing, setEditing] = useState("");
  const agents = useAsyncResource(() => api.listAgentSeats(game.game_id), [game]);
  const members = game.members.filter(member =>
    !agents.data?.items.some(seat => seat.user_id === member.user_id));
  return (
    <div className="dm-game-command">
      <div className="panel-heading">
        <div>
          <span className="section-kicker">Live table</span>
          <h2>{game.name}</h2>
          <p>{game.description || "No campaign summary yet."}</p>
        </div>
        <Status value={game.status} />
      </div>
      <div className="game-status-actions">
        <button
          className="button primary"
          type="button"
          disabled={game.status === "LIVE"}
          onClick={() =>
            void onOperation(
              () => api.updateGame(game.game_id, { status: "LIVE" }),
              "Game is live.",
            )
          }
        >
          <Play size={14} />
          Start game
        </button>
        <button
          className="button"
          type="button"
          onClick={() =>
            void onOperation(
              () => api.updateGame(game.game_id, { status: "PAUSED" }),
              "Game paused.",
            )
          }
        >
          Pause
        </button>
        <button
          className="button"
          type="button"
          onClick={() =>
            void onOperation(
              () => api.updateGame(game.game_id, { status: "COMPLETED" }),
              "Game completed.",
            )
          }
        >
          Complete
        </button>
      </div>
      <section className="dm-section">
        <div className="section-title">
          <div>
            <span className="section-kicker">Roster</span>
            <h3>Players in game</h3>
          </div>
          <button type="button" className="button" disabled={agentBusy || game.max_players >= 20}
            onClick={() => void onOperation(
              () => api.updateGame(game.game_id, { max_players: game.max_players + 1 }),
              "Player limit increased.",
            )}>
            <Users size={17} /> Add one seat ({game.max_players}/20)
          </button>
        </div>
        {members.length ? (
          <div className="stack-list">
            {members.map((member) => (
              <article className="stack-row" key={member.user_id}>
                <span className="row-icon">
                  <Users size={15} />
                </span>
                <div>
                  <strong>{member.display_name}</strong>
                  <small>
                    {member.membership_role === "CO_DM"
                      ? "Co-DM"
                      : member.character_name || "No character assigned"}
                  </small>
                </div>
                <Status value={member.status === "LEFT" ? "DECLINED" : member.status} />
                {!["LEFT", "REMOVED"].includes(member.status) && <button type="button" className="button"
                  aria-label={`Remove ${member.display_name}`} onClick={() => void onOperation(
                    () => api.removeMember(game.game_id, member.user_id), "Member removed.",
                  )}>Remove</button>}
              </article>
            ))}
          </div>
        ) : (
          <EmptyState
            title={agents.data?.items.length ? "No human players yet" : "No players yet"}
            detail="Invite a player or co-DM with a role in this world."
          />
        )}
        <RosterEditor key={game.game_id} game={game} eligible={eligible} onOperation={onOperation} />
      </section>
      <AgentPlayers gameId={game.game_id} roster={agents} busy={agentBusy}
        onBusy={onAgentBusy} onChange={onReload} />
      <section className="dm-section">
        <div className="section-title">
          <div>
            <span className="section-kicker">Schedule and play</span>
            <h3>Sessions</h3>
          </div>
          <CalendarClock size={17} />
        </div>
        {sessions.length ? (
          <div className="session-list">
            {sessions.map((session) => (
              <article key={session.session_id}>
                <div>
                  <strong>{session.title}</strong>
                  <small>
                    {session.scheduled_for
                      ? new Date(session.scheduled_for).toLocaleString()
                      : "Unscheduled"}
                  </small>
                </div>
                <Status value={session.status} />
                <div className="session-actions">
                  <button type="button" onClick={() => setEditing(session.session_id)}>Edit session</button>
                  {session.status === "COMPLETED" ? (
                    <>
                      {game.status === "LOBBY" && session.started_at && session.ended_at &&
                        !sessions.some(other => other.session_id !== session.session_id &&
                          (other.status === "LIVE" || (other.started_at &&
                            Date.parse(other.started_at) >= Date.parse(session.started_at!)))) &&
                        <button type="button" onClick={() => void onOperation(
                          () => api.continueSession(game.game_id, session.session_id),
                          "Next session started. The previous sheet is saved.",
                        )}>Continue game</button>}
                      <button type="button" onClick={() => downloadSheet(game.name, session)}>
                        Download DM sheet
                      </button>
                    </>
                  ) : (
                    <>
                      {session.status !== "LIVE" && (
                        <button type="button" onClick={() =>
                          void onOperation(
                            () => api.updateSession(game.game_id, session.session_id, { status: "LIVE" }),
                            "Session started.",
                          )
                        }>Start</button>
                      )}
                      <button type="button" onClick={() =>
                        void onOperation(
                          () => game.status === "LIVE" && session.status === "LIVE"
                            ? api.finishSession(game.game_id, session.session_id)
                            : api.updateSession(game.game_id, session.session_id, { status: "COMPLETED" }),
                          "Session completed.",
                        )
                      }>End session</button>
                    </>
                  )}
                </div>
              </article>
            ))}
          </div>
        ) : (
          <EmptyState
            title="No sessions scheduled"
            detail="Prepare the next session, then start it when the table is ready."
          />
        )}
        <SessionEditor key={editing || "new"} gameId={game.game_id}
          session={sessions.find(row => row.session_id === editing)}
          onCancel={editing ? () => setEditing("") : undefined}
          onSaved={async () => { setEditing(""); await onReload(); }} />
      </section>
    </div>
  );
}

function downloadSheet(game: string, session: HostedSession) {
  const sheet = [
    game, session.title, session.status,
    `Started  ${session.started_at ?? "Unrecorded"}`,
    `Ended    ${session.ended_at ?? "Unrecorded"}`,
    "", "Public recap", session.public_notes || "No public notes.",
    "", "Private DM review", session.dm_notes || "No private notes.",
  ].join("\n");
  const url = URL.createObjectURL(new Blob([sheet], { type: "text/plain;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = `session-${session.session_id}.txt`;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function RosterEditor({ game, eligible, onOperation }: {
  game: HostedGame;
  eligible: api.RosterUser[];
  onOperation: (work: () => Promise<unknown>, success: string) => Promise<void>;
}) {
  const [memberId, setMemberId] = useState("");
  const [role, setRole] = useState<api.MembershipRole>("PLAYER");
  const [characterId, setCharacterId] = useState("");
  const [saving, setSaving] = useState(false);
  const account = eligible.find((user) => user.user_id === memberId);
  const worldRoles = account?.world_roles.find((grant) => grant.world_id === game.world_id)?.roles ?? [];
  const canPlay = worldRoles.includes("PLAYER");
  const canDm = worldRoles.includes("DM");
  const member = game.members.find((row) => row.user_id === memberId);
  const characters = useAsyncResource(
    () => memberId && role === "PLAYER"
      ? api.assignableCharacters(game.game_id, memberId)
      : Promise.resolve([]),
    [game.game_id, memberId, role],
  );
  const selectionValid = !characterId || characters.data?.some((row) => row.character_id === characterId);
  return <div className="stack-list">
    <div className="inline-action">
      <label>Eligible user<select value={memberId} onChange={(event) => {
        characters.reload();
        const id = event.target.value;
        const user = eligible.find((row) => row.user_id === id);
        const existing = game.members.find((row) => row.user_id === id);
        const roles = user?.world_roles.find((grant) => grant.world_id === game.world_id)?.roles ?? [];
        setMemberId(id);
        setRole(existing?.membership_role === "CO_DM" ? "CO_DM"
          : roles.includes("PLAYER") ? "PLAYER" : "CO_DM");
        setCharacterId(existing?.character_id ?? "");
      }}>
        <option value="">Select a player or DM</option>
        {eligible.map((user) => <option key={user.user_id} value={user.user_id}>{user.profile.display_name}</option>)}
      </select></label>
      <label>Membership role<select value={role} onChange={(event) => {
        characters.reload();
        setRole(event.target.value as api.MembershipRole);
        setCharacterId("");
      }}>
        <option value="PLAYER" disabled={!canPlay}>Player</option>
        <option value="CO_DM" disabled={!canDm}>Co-DM</option>
      </select></label>
      {memberId && role === "PLAYER" ? <label>Playable character<select value={characterId}
        disabled={characters.loading || Boolean(characters.error)}
        onChange={(event) => setCharacterId(event.target.value)}>
        <option value="">No character assigned</option>
        {characters.data?.map((row) => <option key={row.character_id} value={row.character_id}>
          {row.name} · Level {row.level} {row.class_name} · {row.status}
        </option>)}
      </select></label> : null}
      <button className="button" type="button"
        disabled={!account || saving || (role === "PLAYER"
          ? !canPlay || characters.loading || Boolean(characters.error) || !selectionValid : !canDm)}
        onClick={async () => {
          setSaving(true);
          try {
            await onOperation(() => api.setMember(game.game_id, {
              user_id: memberId, membership_role: role,
              character_id: role === "PLAYER" ? characterId || null : null,
              status: member?.membership_role === role && ["JOINED", "READY"].includes(member.status)
                ? member.status : "INVITED",
            }), "Roster updated.");
          } finally { setSaving(false); }
        }}><UserPlus size={14} />{saving ? "Saving…" : member ? "Update member" : "Invite"}</button>
    </div>
    {memberId && role === "PLAYER" ? characters.loading
      ? <p role="status">Loading characters…</p>
      : characters.error ? <div role="alert">{characters.error} <button type="button" onClick={characters.reload}>Retry characters</button></div>
      : !characters.data?.length ? <p>No characters available for this player in this world. They can create or import one in Player Dashboard.</p>
      : member?.status === "JOINED" ? <p>Choose a character and update this member to make them ready to play.</p>
      : member?.status !== "READY" ? <p>An invitation reserves a seat. After the player accepts, refresh the roster and assign their character.</p> : null : null}
  </div>;
}
