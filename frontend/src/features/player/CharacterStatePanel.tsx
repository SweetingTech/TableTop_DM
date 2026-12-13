import { useState, type FormEvent } from "react";
import { Status } from "../../components/ui/Primitives";
import { LoadingState } from "../../components/ui/States";
import type { CharacterRecord } from "./api";
import { useCharacterState } from "./useCharacterState";

const signed = (value: number) => value >= 0 ? `+${value}` : String(value);
const displayName = (value: string) => value.replaceAll("_", " ");

export function CharacterStatePanel({ character, onUpdate }: {
  character: CharacterRecord; onUpdate: (payload: Record<string, unknown>) => Promise<void>;
}) {
  const { data, error, loading, refresh } = useCharacterState(character);
  const body = data?.source === "KERNEL" ? data.body : null;
  const authored = data?.source === "AUTHORED";
  const inventory = body ? Object.entries(body.inventory).filter(([, amount]) => amount > 0) : [];
  return <section aria-label="Character resources">
    <div className="panel-heading">
      <span className="section-kicker">{body ? "Campaign state" : authored ? "Character card" : "Character state"}</span>
      {data ? <Status value={body?.status ?? character.status} /> : null}
      <button className="button" type="button" aria-label="Refresh character state" aria-disabled={loading}
        onClick={() => { if (!loading) refresh(); }}>Refresh</button>
    </div>
    {loading ? <LoadingState label="Loading character state" /> : null}
    {error ? <p role="alert">{error}</p> : null}
    {data ? <>
      <div className="sheet-hero">
        <div><span>Level</span><strong>{character.level}</strong></div>
        <div><span>Armor class</span><strong>{body?.armor ?? character.armor_class}</strong></div>
        <div><span>Speed</span><strong>{body?.speed ?? character.speed}</strong></div>
        <div><span>Hit points</span><strong aria-label="Character hit points">{body ? `${body.hp}/${body.max_hp}` : `${character.current_hit_points}/${character.maximum_hit_points}`}</strong></div>
      </div>
      {body ? <div className="live-sheet">
        <div className="sheet-hero">
          <div><span>Mana</span><strong aria-label="Mana remaining">{body.mana}{body.max_mana != null ? `/${body.max_mana}` : ""}</strong></div>
          <div><span>Gold</span><strong>{body.gold ?? "—"}</strong></div>
          <div><span>Initiative</span><strong>{body.initiative_bonus != null ? signed(body.initiative_bonus) : "—"}</strong></div>
          <div><span>Proficiency</span><strong>{body.training ? signed(body.training.proficiency_bonus) : "—"}</strong></div>
        </div>
        {body.death_saves ? <p className="sheet-recovery" role="status">
          <strong>{body.death_saves.status === "DYING" ? "Dying" : "Stable"}</strong>
          {" · Death saves "}{body.death_saves.successes} passed · {body.death_saves.failures} failed
        </p> : null}
        <p>Conditions: {body.conditions.length ? body.conditions.join(", ") : "None"}</p>
        <div className="sheet-section">
          <p>Equipped weapon · <strong>{displayName(body.equipped_weapon)}</strong></p>
          {body.training ? <p>Weapon training · {body.training.trained_weapons.map(displayName).join(", ") || "None"}</p> : null}
          {body.attack_bonus != null ? <p>Attack bonus: <strong>{signed(body.attack_bonus)}</strong>
            {body.damage_bonus != null ? <> · Damage bonus: <strong>{signed(body.damage_bonus)}</strong></> : null}</p> : null}
          {body.attack_reach != null ? <p>
            {body.attack_ability ? `${body.attack_ability === "dexterity" ? "Dexterity" : "Strength"} · ` : ""}
            Reach {body.attack_reach} · Applied proficiency {signed(body.proficiency_bonus ?? 0)}
            {body.attack_disadvantage ? " · Disadvantage" : ""}
          </p> : null}
        </div>
        <div className="sheet-section" aria-label="Learned spells">
          <strong>Learned spells</strong>
          {body.known_spells.length ? <ul>{body.known_spells.map(id => {
            const rule = body.spell_rules?.find(item => item.spell_id === id);
            return <li key={id}>{displayName(id)}{rule ?
              ` · ${rule.mana_cost} mana · ${rule.effect === "HEAL" ? "Heal" : "Damage"} ${rule.power} · Reach ${rule.reach}` : ""}</li>;
          })}</ul> : <p>None</p>}
        </div>
        <div className="sheet-section" aria-label="Inventory" style={{ maxHeight: "16rem", overflowY: "auto" }}>
          <strong>Inventory</strong>
          {inventory.length ? <ul>{inventory.map(([item, amount]) => <li key={item}>{item}: {amount}</li>)}</ul> : <p>Empty</p>}
        </div>
      </div> : null}
      {body?.ability_scores ? <Abilities scores={body.ability_scores} modifiers={body.ability_modifiers} label="Campaign abilities" />
        : authored ? <Abilities scores={character.ability_scores} label="Starting abilities" />
        : body ? <p>Ability scores are not configured for this body.</p> : null}
    </> : null}
    <div hidden={!authored}>
      <StartingResources key={[character.character_id, character.status, character.current_hit_points,
        character.maximum_hit_points].join(":")} character={character} onUpdate={onUpdate} />
    </div>
  </section>;
}

const abilityNames = ["strength", "dexterity", "constitution", "intelligence", "wisdom", "charisma"];
function Abilities({ scores, modifiers, label }: {
  scores: Record<string, number>; modifiers?: Record<string, number> | null; label: string;
}) {
  return <div className="ability-grid" role="group" aria-label={label}>
    {abilityNames.map((ability) => {
      const score = scores[ability] ?? 10;
      const modifier = modifiers?.[ability] ?? Math.floor((score - 10) / 2);
      return <div key={ability}><span>{ability.slice(0, 3).toUpperCase()}</span>
        <strong>{score}</strong><small>{modifier >= 0 ? "+" : ""}{modifier}</small></div>;
    })}
  </div>;
}

function StartingResources({ character, onUpdate }: {
  character: CharacterRecord; onUpdate: (payload: Record<string, unknown>) => Promise<void>;
}) {
  const [status, setStatus] = useState(character.status);
  const [hp, setHp] = useState(character.current_hit_points);
  const [saving, setSaving] = useState(false);
  async function save(event: FormEvent) {
    event.preventDefault(); setSaving(true);
    try { await onUpdate({ status, current_hit_points: hp }); } finally { setSaving(false); }
  }
  return <form className="sheet-controls" onSubmit={(event) => void save(event)}>
    <label>Status<select value={status} onChange={(event) => setStatus(event.target.value as CharacterRecord["status"])}>
      <option>ALIVE</option><option>DEAD</option><option>MISSING</option><option>RETIRED</option>
    </select></label>
    <label>Current hit points<input type="number" min={0} max={character.maximum_hit_points} value={hp}
      onChange={(event) => setHp(Number(event.target.value))} /></label>
    <button className="button" type="submit" disabled={saving}>{saving ? "Saving…" : "Save status"}</button>
  </form>;
}
