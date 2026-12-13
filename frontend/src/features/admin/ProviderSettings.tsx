import { Cpu, Globe, Pencil, Plus, Trash2 } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { useAsyncResource } from "../../core/hooks/useAsyncResource";
import {
  deleteProvider, loadProviders, saveProvider, testProvider,
  type ProviderDetails, type ProviderKind, type ProviderProfile, type ProviderRole, type ProviderSettingsData,
} from "./api";

const kinds: Record<ProviderKind, string> = {
  OLLAMA: "Ollama", LM_STUDIO: "LM Studio", OPENROUTER: "OpenRouter", CUSTOM: "Custom OpenAI-compatible",
};
const roles: { id: ProviderRole; name: string; description: string }[] = [
  { id: "operator", name: "AI DM", description: "Plan campaign tasks from DM instructions." },
  { id: "creation", name: "Character creation", description: "Create characters for AI seats." },
  { id: "dialogue", name: "Dialogue", description: "Write speech from character experience." },
  { id: "deliberation", name: "Character decisions", description: "Choose among available actions." },
];

function hosted(kind: ProviderKind) {
  return kind === "OPENROUTER" || kind === "CUSTOM";
}

function validEndpoint(kind: ProviderKind, url: string) {
  if (/[?#@\\\s]/.test(url)) return false;
  try {
    const parsed = new URL(url);
    if (parsed.port === "0" || parsed.username || parsed.password) return false;
    if (hosted(kind)) {
      return parsed.protocol === "https:" && /\.[a-z]{2,63}$/.test(parsed.hostname) &&
        !/\.(local|localhost|localdomain|internal|lan|home|corp|intranet|private|arpa|onion|invalid)$/.test(parsed.hostname);
    }
    return ["http:", "https:"].includes(parsed.protocol) &&
      ["localhost", "127.0.0.1", "[::1]", "host.docker.internal"].includes(parsed.hostname) &&
      /^\/v1\/?$/.test(parsed.pathname);
  } catch {
    return false;
  }
}

function ProviderEditor({ data, current, busy, onSave }: {
  data: ProviderSettingsData;
  current: ProviderProfile | null;
  busy: boolean;
  onSave: (input: ProviderDetails & { api_key?: string }) => Promise<void>;
}) {
  const [name, setName] = useState(current?.name ?? "");
  const [kind, setKind] = useState<ProviderKind>(current?.kind ?? "OLLAMA");
  const [url, setUrl] = useState(current?.base_url ?? data.presets.OLLAMA);
  const [model, setModel] = useState(current?.model ?? "");
  const [selected, setSelected] = useState(current?.roles ?? []);
  const [error, setError] = useState("");
  const keyField = useRef<HTMLInputElement>(null);
  const nameField = useRef<HTMLInputElement>(null);
  useEffect(() => { nameField.current?.focus(); }, []);
  const canReuseKey = current?.has_key && current.kind === kind && current.base_url === url.trim();
  const needsKey = hosted(kind) && !canReuseKey;
  const changes = roles.flatMap(role => {
    const owner = data.items.find(row => row.roles.includes(role.id));
    if (owner && owner.id !== current?.id && selected.includes(role.id)) {
      return [`${role.name} will move from ${owner.name} to this profile.`];
    }
    if (owner && owner.id === current?.id && !selected.includes(role.id)) {
      return [`${role.name} will use the server configuration.`];
    }
    return [];
  });

  function changeEndpoint(value: string) {
    if (keyField.current) keyField.current.value = "";
    setUrl(value);
    setError("");
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (busy || !keyField.current) return;
    const secret = keyField.current.value;
    keyField.current.value = "";
    const endpoint = url.trim();
    if (!validEndpoint(kind, endpoint)) {
      return setError(hosted(kind)
        ? "Use a public HTTPS API base URL without credentials, query or fragment."
        : "Use localhost, 127.0.0.1, [::1] or host.docker.internal with a base URL ending in /v1.");
    }
    if ((needsKey && !secret) || (secret && !/^[!-~]+$/.test(secret))) {
      return setError("Enter a valid API key without spaces.");
    }
    if (!name.trim() || !model.trim()) return setError("Enter a profile name and model.");
    setError("");
    void onSave({
      name: name.trim(), kind, base_url: endpoint, model: model.trim(), roles: selected,
      ...(secret ? { api_key: secret } : {}),
    });
  }

  return <form className="profile-form" onSubmit={submit} autoComplete="off" aria-label="Provider profile">
    <h3>{current ? `Edit ${current.name}` : "New profile"}</h3>
    <div className="form-pair">
      <label>Profile name<input ref={nameField} required maxLength={100} disabled={busy}
        value={name} onChange={event => setName(event.target.value)} placeholder="Home computer" /></label>
      <label>Provider<select disabled={busy} value={kind} onChange={event => {
        const next = event.target.value as ProviderKind;
        setKind(next);
        changeEndpoint(next === "CUSTOM" ? "" : data.presets[next]);
        setModel("");
      }}>
        {Object.entries(kinds).map(([id, text]) => <option key={id} value={id}>{text}</option>)}
      </select></label>
    </div>
    <label>Base URL<input type="url" required maxLength={512} value={url} disabled={busy}
      readOnly={kind === "OPENROUTER"} placeholder="https://provider.example/v1"
      onChange={event => changeEndpoint(event.target.value)} /></label>
    <div className="form-pair">
      <label>Model<input required disabled={busy} maxLength={120} value={model} spellCheck={false}
        placeholder={hosted(kind) ? "Model ID" : "Installed model ID"} onChange={event => setModel(event.target.value)} /></label>
      <label>API key<input ref={keyField} type="password" autoComplete="off" disabled={busy}
        required={needsKey} maxLength={4096} placeholder={canReuseKey ? "Blank keeps saved key" : needsKey ? "Required" : "Optional"} /></label>
    </div>
    {hosted(kind) ? <p className="action-feedback">
      Hosted models may charge for requests and receive campaign text. The AI DM may share private
      instructions and book excerpts. Assign roles only to providers you trust.
    </p> : <p className="panel-intro">Start the local model server first. Use the model ID shown there.</p>}
    <div role="group" aria-label="Model roles" className="role-grid">
      {roles.map(role => <label className="check-row" key={role.id}>
        <input type="checkbox" aria-label={role.name} checked={selected.includes(role.id)} disabled={busy}
          onChange={event => setSelected(event.target.checked
            ? [...selected, role.id] : selected.filter(id => id !== role.id))} />
        <span><strong>{role.name}</strong><small>{role.description}</small></span>
      </label>)}
    </div>
    <div aria-live="polite">{changes.map(text => <p key={text}>{text}</p>)}</div>
    {error && <p role="alert" className="field-error">{error}</p>}
    <div className="button-row">
      <button type="submit" className="button primary" disabled={busy}>Save provider</button>
    </div>
  </form>;
}

type Confirmation = { id: string; action: "delete" | "test" };

export function ProviderSettings() {
  const { data, loading, error, reload } = useAsyncResource(loadProviders, []);
  const [current, setCurrent] = useState<ProviderProfile | null>(null);
  const [draft, setDraft] = useState(0);
  const [confirm, setConfirm] = useState<Confirmation | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [failure, setFailure] = useState("");

  function reset() {
    setNotice("");
    setFailure("");
    setConfirm(null);
  }

  async function save(input: ProviderDetails & { api_key?: string }) {
    reset();
    setBusy(true);
    try {
      await saveProvider(input, current?.id);
      setCurrent(null);
      setNotice("Provider saved.");
      reload();
    } catch {
      setFailure("Unable to save. Check the endpoint and model, then re-enter any new key.");
    } finally {
      setBusy(false);
    }
  }

  async function run({ id, action }: Confirmation) {
    reset();
    setBusy(true);
    try {
      if (action === "test") {
        const result = await testProvider(id);
        if (result.ok) setNotice("Connection test passed.");
        else setFailure("Connection test failed. Check the server, model and credentials.");
      } else {
        await deleteProvider(id);
        setCurrent(null);
        setNotice("Provider deleted.");
        reload();
      }
    } catch {
      setFailure(action === "test" ? "Could not test this provider." : "Could not delete this provider.");
    } finally {
      setBusy(false);
    }
  }

  return <section className="panel table-note" aria-label="AI provider settings">
    <div className="panel-heading"><h2>AI providers</h2></div>
    {loading && <p role="status">Loading AI providers…</p>}
    {error && <p role="alert">Could not load AI providers. <button type="button" className="button"
      onClick={reload}>Retry</button></p>}
    {notice && <p role="status" className="action-feedback action-status">{notice}</p>}
    {failure && <p role="alert" className="field-error">{failure}</p>}
    {busy && <p role="status">Waiting for the server…</p>}
    {data && !data.enabled && <p>Provider settings are disabled on this server.
      For a native installation, set <code>TTDM_PROVIDER_DIR</code> and restart the server.</p>}
    {data?.enabled && <>
      <p className="panel-intro">Start with Ollama or LM Studio. These profiles apply across all worlds.
        Each role uses one profile. Unassigned roles use the server configuration.
        A failed connection never switches providers automatically. A2A agents use their own models.</p>
      <div className="role-grid">
        <ProviderEditor key={current?.id ?? draft} current={current} data={data} busy={busy} onSave={save} />
        <div>
          <div className="panel-heading">
            <h3>Saved profiles</h3>
            <button type="button" className="button" disabled={busy}
              onClick={() => { reset(); setCurrent(null); setDraft(value => value + 1); }}>
              <Plus size={14} />New provider
            </button>
          </div>
          {!data.items.length && <p>Save a profile to test its connection. You can assign roles later.</p>}
          {data.items.map(item => {
            const Icon = hosted(item.kind) ? Globe : Cpu;
            return <article className="account-section" key={item.id} aria-label={item.name}>
              <h4><Icon size={15} aria-hidden="true" /> {item.name}</h4>
              <strong>{kinds[item.kind]} · {item.model}</strong>
              <small>{item.base_url} · {item.has_key ? "Key saved" : "No key saved"}</small>
              <div className="button-row">
                {roles.filter(role => item.roles.includes(role.id)).map(role =>
                  <span className="status ok" key={role.id}>{role.name}</span>)}
                {!item.roles.length && <span className="status">Unassigned</span>}
              </div>
              <div className="button-row">
                <button type="button" className="button" disabled={busy} aria-label={`Edit ${item.name}`}
                  onClick={() => { reset(); setCurrent(item); }}><Pencil size={14} />Edit</button>
                <button type="button" className="button" disabled={busy} aria-label={`Test ${item.name}`}
                  onClick={() => { reset(); setConfirm({ id: item.id, action: "test" }); }}>Test</button>
                <button type="button" className="button danger" disabled={busy} aria-label={`Delete ${item.name}`}
                  onClick={() => { reset(); setConfirm({ id: item.id, action: "delete" }); }}>
                  <Trash2 size={14} />Delete
                </button>
              </div>
              {confirm?.id === item.id && <div className="action-feedback">
                <p role="status">{confirm.action === "test"
                  ? "Send a short sample to the saved model? This can cost credits. No game data is included."
                  : "Delete this profile and its key? Its roles will use the server configuration."}</p>
                <div className="button-row">
                  <button type="button" className="button" onClick={() => void run(confirm)}>
                    {confirm.action === "test" ? "Send test request" : "Confirm deletion"}
                  </button>
                  <button type="button" className="button" onClick={reset}>Cancel</button>
                </div>
              </div>}
            </article>;
          })}
        </div>
      </div>
    </>}
  </section>;
}
