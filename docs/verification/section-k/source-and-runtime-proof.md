# Section K source and runtime proof

Exact reviewed PR #156 head: `c90d53b81d3dbf243c2534ae2b0d8b49b6f3bd87`.

Source excerpts from the tested head and local results from the companion JUnit report.

## K1 Authorization, scope and expiry

Tested revision: `c90d53b81d3dbf243c2534ae2b0d8b49b6f3bd87`.

`pytest -rA tests/unit/tabletop/test_campaign_protection.py tests/integration/test_campaign_protection.py --junitxml ttdm-k-criteria.xml`

JUnit: 5 tests, 0 failures, 0 errors, 0 skipped.

```text
PASSED tests.unit.tabletop.test_campaign_protection::test_exact_expiry_scope_and_story_milestone_are_deterministic
PASSED tests.unit.tabletop.test_campaign_protection::test_rule_requires_operator_future_expiry_and_exact_revision
PASSED tests.integration.test_campaign_protection::test_quest_giver_survives_until_expiry_and_rewind_can_install_new_protection
```

[domains/tabletop/campaign/protection.py lines 25-58](https://github.com/SweetingTech/TableTop_DM/blob/c90d53b81d3dbf243c2534ae2b0d8b49b6f3bd87/domains/tabletop/campaign/protection.py#L25-L58)

```python

class ProtectionTarget(BaseModel):
    model_config = ConfigDict(extra="forbid")
    entity_id: uuid.UUID
    expected_revision: int = Field(ge=0, strict=True)


class ConfigureProtection(ProtectionTarget):
    scope: Literal["ANY_DAMAGE", "MELEE", "SPELL"]
    behavior: Behavior
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    expires_seconds: int = Field(ge=1, strict=True)
    until_scene_id: str | None = Field(default=None, min_length=1, max_length=64)


class ProtectionReceipt(BaseModel):
    entity_id: uuid.UUID
    revision: int = Field(ge=1)
    enabled: bool


def current_rule(state: BranchState, proposal: CommandProposal, target: ProtectionTarget) -> dict:
    if (
        proposal.input_origin != "OPERATOR"
        or proposal.embodied_entity_id is not None
        or proposal.decision_authorship == "CHARACTER_POLICY"
    ):
        raise AuthorizationDenied("protection requires operator authority")
    rule = state.projections.get(PROTECTIONS, {}).get(str(target.entity_id), {})
    if target.expected_revision != rule.get("revision", 0):
        raise ValueError("protection revision changed")
    return rule


```

[domains/tabletop/campaign/protection.py lines 76-109](https://github.com/SweetingTech/TableTop_DM/blob/c90d53b81d3dbf243c2534ae2b0d8b49b6f3bd87/domains/tabletop/campaign/protection.py#L76-L109)

```python

def milestone_stage(state: BranchState, scene_id: str) -> str | None:
    return (
        state.projections.get(DIRECTOR, {})
        .get("singleton", {})
        .get("scenes", {})
        .get(scene_id, {})
        .get("stage")
    )


def configure(proposal: CommandProposal, state: BranchState) -> CommandResult:
    request = ConfigureProtection.model_validate(proposal.parameters)
    current_rule(state, proposal, request)
    body = state.projections.get("tabletop.entities", {}).get(str(request.entity_id))
    if not body or dead(body) or int(body.get("hp", 0)) <= 0:
        raise ValueError("protection requires a living, undefeated subject")
    clock = read_clock(state)
    if clock is None or clock.run_id != proposal.run_id or request.expires_seconds <= clock.seconds:
        raise ValueError("protection requires a future expiry on this run's clock")
    if request.until_scene_id is not None and milestone_stage(
        state, request.until_scene_id
    ) not in {"PENDING", "OFFERED"}:
        raise ValueError("protection milestone must be an unfinished story scene")
    return change_rule(
        request,
        enabled=True,
        values=request.model_dump(mode="json", exclude={"entity_id", "expected_revision"}),
    )


def cancel(proposal: CommandProposal, state: BranchState) -> CommandResult:
    request = ProtectionTarget.model_validate(proposal.parameters)
    rule = current_rule(state, proposal, request)
```

[domains/tabletop/campaign/protection.py lines 168-187](https://github.com/SweetingTech/TableTop_DM/blob/c90d53b81d3dbf243c2534ae2b0d8b49b6f3bd87/domains/tabletop/campaign/protection.py#L168-L187)

```python
def command_definitions() -> tuple[CommandDefinition, ...]:
    return (
        CommandDefinition(
            command_type="tabletop.protection.configure",
            required_capabilities=frozenset({"action.propose", "entity.control", "world.read.all"}),
            allowed_branch_kinds=frozenset({BranchKind.CANONICAL}),
            handler=configure,
            request_model=ConfigureProtection,
            result_model=ProtectionReceipt,
            sensitive_parameters=frozenset({"reason"}),
        ),
        CommandDefinition(
            command_type="tabletop.protection.cancel",
            required_capabilities=frozenset({"action.propose", "entity.control", "world.read.all"}),
            allowed_branch_kinds=frozenset({BranchKind.CANONICAL}),
            handler=cancel,
            request_model=ProtectionTarget,
            result_model=ProtectionReceipt,
        ),
    )
```

[tests/unit/tabletop/test_campaign_protection.py lines 41-61](https://github.com/SweetingTech/TableTop_DM/blob/c90d53b81d3dbf243c2534ae2b0d8b49b6f3bd87/tests/unit/tabletop/test_campaign_protection.py#L41-L61)

```python
        parameters(body, scope="MELEE", until_scene_id="passage"),
        "configure",
        input_origin="OPERATOR",
    )
    state = app.states.get(ids["branch_id"])
    proposal = CommandProposal(**ids, command_type="tabletop.combat.attack", idempotency_key="hit")
    before = state.state_hash
    intervention = guard_damage(proposal, state, body, "MELEE", 2, 3)
    assert intervention.damage == 1 and intervention.deltas[0].projection == INTERVENTIONS
    assert guard_damage(proposal, state, body, "MELEE", 2, 3) == intervention
    assert guard_damage(proposal, state, body, "SPELL", 2, 3).damage == 3
    assert not guard_damage(proposal, state, body, "MELEE", 4, 3).deltas
    assert state.state_hash == before
    state.projections[DIRECTOR]["singleton"]["scenes"]["passage"]["stage"] = "COMPLETED"
    assert not guard_damage(proposal, state, body, "MELEE", 2, 3).deltas
    state.projections[DIRECTOR]["singleton"]["scenes"]["passage"]["stage"] = "OFFERED"
    state.projections[CLOCK]["singleton"]["seconds"] = 19
    assert guard_damage(proposal, state, body, "MELEE", 1, 3).damage == 0
    state.projections[CLOCK]["singleton"]["seconds"] = 20
    assert not guard_damage(proposal, state, body, "MELEE", 2, 3).deltas

```

[tests/integration/test_campaign_protection.py lines 69-72](https://github.com/SweetingTech/TableTop_DM/blob/c90d53b81d3dbf243c2534ae2b0d8b49b6f3bd87/tests/integration/test_campaign_protection.py#L69-L72)

```python
    accepted(player, base, card, quest)
    checkpoint = manual_capture(admin, base)
    assert submit(player, base, CONFIGURE, parameters(giver), "player-protect").status_code == 403
    policy = api_command(admin, base, CONFIGURE, parameters(giver), "protect")
```

## K2 Pre-commit deterministic outcome and pause

Tested revision: `c90d53b81d3dbf243c2534ae2b0d8b49b6f3bd87`.

`pytest -rA tests/unit/tabletop/test_campaign_protection.py tests/integration/test_campaign_protection.py --junitxml ttdm-k-criteria.xml`

JUnit: 5 tests, 0 failures, 0 errors, 0 skipped.

```text
PASSED tests.unit.tabletop.test_campaign_protection::test_melee_reports_actual_damage_without_a_private_explanation
PASSED tests.integration.test_campaign_protection::test_player_triggered_pause_is_atomic_and_fences_a_previously_leased_tick
```

[domains/tabletop/campaign/protection.py lines 122-166](https://github.com/SweetingTech/TableTop_DM/blob/c90d53b81d3dbf243c2534ae2b0d8b49b6f3bd87/domains/tabletop/campaign/protection.py#L122-L166)

```python
def guard_damage(
    proposal: CommandProposal,
    state: BranchState,
    entity_id: uuid.UUID,
    source: DamageSource,
    hp: int,
    damage: int,
) -> ProtectedDamage:
    if hp <= 0 or damage < hp:
        return ProtectedDamage(damage)
    rule = state.projections.get(PROTECTIONS, {}).get(str(entity_id), {})
    if not rule.get("enabled") or rule.get("scope") not in {"ANY_DAMAGE", source}:
        return ProtectedDamage(damage)
    clock = read_clock(state)
    if clock is None or clock.seconds >= rule["expires_seconds"]:
        return ProtectedDamage(damage)
    milestone = rule.get("until_scene_id")
    if milestone is not None and milestone_stage(state, milestone) == "COMPLETED":
        return ProtectedDamage(damage)

    paused = rule["behavior"] == "PAUSE"
    applied = 0 if paused else hp - 1
    deltas = [
        StateDelta(
            projection=INTERVENTIONS,
            operation="SET",
            entity_id=entity_id,
            values={
                "revision": rule["revision"],
                "event_id": str(stable_event_id(proposal)),
                "seconds": clock.seconds,
                "source": source,
                "behavior": rule["behavior"],
                "proposed_damage": damage,
                "applied_damage": applied,
            },
        )
    ]
    if paused and not clock.paused:
        stopped = clock.model_copy(update={"paused": True, "epoch": clock.epoch + 1, "step": 0})
        deltas.append(
            StateDelta(projection=CLOCK, operation="SET", values=stopped.model_dump(mode="json"))
        )
    return ProtectedDamage(applied, paused, tuple(deltas))

```

[domains/tabletop/combat/__init__.py lines 90-110](https://github.com/SweetingTech/TableTop_DM/blob/c90d53b81d3dbf243c2534ae2b0d8b49b6f3bd87/domains/tabletop/combat/__init__.py#L90-L110)

```python
    hp_before = int(target.get("hp", 0))
    protected = guard_damage(proposal, state, request.target_id, "MELEE", hp_before, damage)
    damage = protected.damage
    hp_after = max(0, hp_before - damage)
    deltas = protected.deltas
    if not protected.paused:
        deltas += (
            StateDelta(
                projection="tabletop.entities",
                operation="MERGE",
                entity_id=request.target_id,
                values={
                    "hp": hp_after,
                    "defeated": hp_after == 0,
                    **({"guarded": False} if target.get("guarded") else {}),
                },
            ),
        )
    return CommandResult(
        accepted=not protected.paused,
        result={
```

[domains/tabletop/magic/tactical.py lines 87-117](https://github.com/SweetingTech/TableTop_DM/blob/c90d53b81d3dbf243c2534ae2b0d8b49b6f3bd87/domains/tabletop/magic/tactical.py#L87-L117)

```python
    health = int(target.get("hp", 0))
    protected = (
        guard_damage(proposal, state, request.target_id, "SPELL", health, power)
        if effect == "DAMAGE"
        else ProtectedDamage(power)
    )
    power = protected.damage
    after = (
        max(0, health - power)
        if effect == "DAMAGE"
        else min(int(target.get("max_hp", health)), health + power)
    )
    if effect == "HEAL" and after == health:
        raise ValueError("target does not need healing")
    mana_after = int(caster.get("mana", 0))
    deltas = protected.deltas
    if not protected.paused:
        mana_after -= cost
        deltas += (
            StateDelta(
                projection="tabletop.entities",
                operation="MERGE",
                entity_id=proposal.embodied_entity_id,
                values={"mana": mana_after},
            ),
            StateDelta(
                projection="tabletop.entities",
                operation="MERGE",
                entity_id=request.target_id,
                values={"hp": after, "defeated": after <= 0},
            ),
```

[kernel/postgres_repository.py lines 269-289](https://github.com/SweetingTech/TableTop_DM/blob/c90d53b81d3dbf243c2534ae2b0d8b49b6f3bd87/kernel/postgres_repository.py#L269-L289)

```python
                    version=int(projection["version"]),
                )
                before = state.working_copy()
                clock = state.projections.get("tabletop.clock", {}).get("singleton")
                if (
                    proposal.decision_authorship == "CHARACTER_POLICY"
                    and clock is not None
                    and clock["paused"]
                ):
                    raise WorldClockPaused("world clock is paused")
                if proposal.command_type == "tabletop.clock.tick" and kind is BranchKind.CANONICAL:
                    # A typed action can pause the clock even when its actor does not administer
                    # the queue. Check the locked canonical clock before consuming old work.
                    if clock is not None and clock["paused"]:
                        raise ClockLeaseLost("clock is paused")
                    require_tick_work(cursor, proposal)
                evidence = (
                    self.evidence_builder(proposal, before) if self.evidence_builder else None
                )
                result = resolve_command(definition, proposal, state, run_seed=run["seed"])
                if definition.result_model is not None:
```

[tests/integration/test_campaign_protection.py lines 173-214](https://github.com/SweetingTech/TableTop_DM/blob/c90d53b81d3dbf243c2534ae2b0d8b49b6f3bd87/tests/integration/test_campaign_protection.py#L173-L214)

```python
            "step": running.step,
            "lease_token": lease,
            "wall_time": due,
        },
    )
    repository = app.extensions["simulation"].durable_repository
    with monkeypatch.context() as patch:

        def fail(*args):
            raise RuntimeError("test protection transaction rollback")

        patch.setattr(repository, "_insert_perceptions", fail)
        failure = bolt(player, base, caster, giver, "interrupt")
        assert failure.status_code == 500, failure.get_json()
    assert state_at(app, base).state_hash == before.state_hash

    response = bolt(player, base, caster, giver, "interrupt")
    assert response.status_code == 200, response.get_json()
    receipt = response.get_json()
    assert receipt["result"]["accepted"] is False
    assert receipt["result"]["deltas"] == []
    assert receipt["event"]["payload"]["power"] == 0
    assert bolt(player, base, caster, giver, "interrupt").get_json() == receipt
    restarted, operator = fresh_client(tmp_path)
    after = state_at(restarted, base)
    active = read_clock(after)
    assert active.paused and active.epoch == running.epoch + 1 and active.seconds == running.seconds
    assert after.projections["tabletop.entities"] == before.projections["tabletop.entities"]
    assert after.projections.get(ACTION_TIME) == before.projections.get(ACTION_TIME)
    assert giver not in after.projections.get(VITALS, {})
    assert after.projections[INTERVENTIONS][giver]["behavior"] == "PAUSE"
    observation_ids = {
        row["source_event_id"]
        for row in player.get(path + "/scene").get_json()["recent_observations"]
    }
    assert receipt["event"]["event_id"] not in observation_ids
    with pytest.raises(ClockLeaseLost):
        restarted.extensions["world_runner"].snapshot().submit(old_tick)
    assert restarted.extensions["world_runner"].run_once(due) == 0
    api_command(
        operator,
        base,
```

## K3 In-world observations and private audit

Tested revision: `c90d53b81d3dbf243c2534ae2b0d8b49b6f3bd87`.

`pytest -rA tests/unit/tabletop/test_campaign_protection.py tests/integration/test_campaign_protection.py --junitxml ttdm-k-criteria.xml`

JUnit: 5 tests, 0 failures, 0 errors, 0 skipped.

```text
PASSED tests.unit.tabletop.test_campaign_protection::test_melee_reports_actual_damage_without_a_private_explanation
PASSED tests.integration.test_campaign_protection::test_quest_giver_survives_until_expiry_and_rewind_can_install_new_protection
PASSED tests.integration.test_campaign_protection::test_player_triggered_pause_is_atomic_and_fences_a_previously_leased_tick
```

[domains/tabletop/receipts.py lines 15-51](https://github.com/SweetingTech/TableTop_DM/blob/c90d53b81d3dbf243c2534ae2b0d8b49b6f3bd87/domains/tabletop/receipts.py#L15-L51)

```python
PRIVATE_PROJECTIONS = frozenset(
    {
        "tabletop.quest_contracts",
        "tabletop.trade_offers",
        "tabletop.parties",
        "tabletop.party_invitations",
        FACTIONS,
        PLANS,
        STOCKS,
        DEITIES,
        PETITIONS,
        STORY,
        DIRECTOR,
        INTERVENTIONS,
        PROTECTIONS,
    }
)


def present_command_result(result: CommandResult, *, include_private: bool) -> dict[str, Any]:
    if include_private:
        return result.model_dump(mode="json")
    campaign_setup = any(delta.projection == DEFINITION for delta in result.deltas)
    private = {
        index
        for index, delta in enumerate(result.deltas)
        if campaign_setup
        or delta.projection in PRIVATE_PROJECTIONS
        or (not result.accepted and delta.projection == CLOCK)
    }
    return result.model_dump(
        mode="json",
        exclude={
            "deltas": private,
            "result": {"faction_outcomes", "divine_outcomes", "story_outcomes"},
        },
    )
```

[kernel/event_factory.py lines 44-68](https://github.com/SweetingTech/TableTop_DM/blob/c90d53b81d3dbf243c2534ae2b0d8b49b6f3bd87/kernel/event_factory.py#L44-L68)

```python
        event_id = stable_event_id(proposal)
        non_sensory = bool(NON_SENSORY_TAGS.intersection(result.domain_tags))
        emission = (
            emission_builder(proposal, result, before, after)
            if emission_builder is not None and not non_sensory
            else None
        )
        resolution = (
            AudienceResolution()
            if non_sensory
            else self.resolver.resolve(
                event_id=event_id,
                proposal=proposal,
                emission=emission,
                before=before,
                after=after,
            )
        )
        event = EventEnvelopeV2(
            event_id=event_id,
            world_id=proposal.world_id,
            branch_id=proposal.branch_id,
            run_id=proposal.run_id,
            interaction_id=proposal.interaction_id,
            actor_id=proposal.actor_id,
```

[tests/integration/test_campaign_protection.py lines 75-99](https://github.com/SweetingTech/TableTop_DM/blob/c90d53b81d3dbf243c2534ae2b0d8b49b6f3bd87/tests/integration/test_campaign_protection.py#L75-L99)

```python
    assert attack.status_code == 200, attack.get_json()
    event = attack.get_json()["event"]
    assert event["payload"]["power"] == 1 and event["payload"]["effect"] == "DAMAGE"
    state = state_at(app, base)
    assert state.projections["tabletop.entities"][giver]["hp"] == 1
    assert giver not in state.projections.get(VITALS, {})
    assert state.projections[INTERVENTIONS][giver]["event_id"] == event["event_id"]
    assert (
        bolt(admin, base, raiders[0], giver, "before-expiry", legacy=True).get_json()
        == attack.get_json()
    )
    scene = player.get(path + "/scene").get_json()
    source_ids = {row["source_event_id"] for row in scene["recent_observations"]}
    assert event["event_id"] in source_ids
    assert policy["event"]["event_id"] not in source_ids
    assert PRIVATE_REASON not in str(scene) and INTERVENTIONS not in str(scene)
    with transaction(dsn=stack.admin_url) as connection, connection.cursor() as cursor:
        cursor.execute(
            """SELECT parameters->>'reason' FROM sim.command_log
               WHERE run_id=%s AND command_type=%s AND idempotency_key='protect'""",
            (base["run_id"], CONFIGURE),
        )
        assert cursor.fetchone() == ("[REDACTED]",)

    restarted, operator = fresh_client(tmp_path)
```

[tests/integration/test_campaign_protection.py lines 195-208](https://github.com/SweetingTech/TableTop_DM/blob/c90d53b81d3dbf243c2534ae2b0d8b49b6f3bd87/tests/integration/test_campaign_protection.py#L195-L208)

```python
    assert bolt(player, base, caster, giver, "interrupt").get_json() == receipt
    restarted, operator = fresh_client(tmp_path)
    after = state_at(restarted, base)
    active = read_clock(after)
    assert active.paused and active.epoch == running.epoch + 1 and active.seconds == running.seconds
    assert after.projections["tabletop.entities"] == before.projections["tabletop.entities"]
    assert after.projections.get(ACTION_TIME) == before.projections.get(ACTION_TIME)
    assert giver not in after.projections.get(VITALS, {})
    assert after.projections[INTERVENTIONS][giver]["behavior"] == "PAUSE"
    observation_ids = {
        row["source_event_id"]
        for row in player.get(path + "/scene").get_json()["recent_observations"]
    }
    assert receipt["event"]["event_id"] not in observation_ids
```

## K4 Survival, expiry, death and rewind

Tested revision: `c90d53b81d3dbf243c2534ae2b0d8b49b6f3bd87`.

`pytest -rA tests/unit/tabletop/test_campaign_protection.py tests/integration/test_campaign_protection.py --junitxml ttdm-k-criteria.xml`

JUnit: 5 tests, 0 failures, 0 errors, 0 skipped.

```text
PASSED tests.integration.test_campaign_protection::test_quest_giver_survives_until_expiry_and_rewind_can_install_new_protection
```

[tests/integration/test_campaign_protection.py lines 63-139](https://github.com/SweetingTech/TableTop_DM/blob/c90d53b81d3dbf243c2534ae2b0d8b49b6f3bd87/tests/integration/test_campaign_protection.py#L63-L139)

```python
    quest = configure_quest(
        admin,
        base,
        giver,
        [{"kind": "MOVE", "description": "Check the crossing", "x": -1, "y": 0}],
    )
    accepted(player, base, card, quest)
    checkpoint = manual_capture(admin, base)
    assert submit(player, base, CONFIGURE, parameters(giver), "player-protect").status_code == 403
    policy = api_command(admin, base, CONFIGURE, parameters(giver), "protect")

    attack = bolt(admin, base, raiders[0], giver, "before-expiry", legacy=True)
    assert attack.status_code == 200, attack.get_json()
    event = attack.get_json()["event"]
    assert event["payload"]["power"] == 1 and event["payload"]["effect"] == "DAMAGE"
    state = state_at(app, base)
    assert state.projections["tabletop.entities"][giver]["hp"] == 1
    assert giver not in state.projections.get(VITALS, {})
    assert state.projections[INTERVENTIONS][giver]["event_id"] == event["event_id"]
    assert (
        bolt(admin, base, raiders[0], giver, "before-expiry", legacy=True).get_json()
        == attack.get_json()
    )
    scene = player.get(path + "/scene").get_json()
    source_ids = {row["source_event_id"] for row in scene["recent_observations"]}
    assert event["event_id"] in source_ids
    assert policy["event"]["event_id"] not in source_ids
    assert PRIVATE_REASON not in str(scene) and INTERVENTIONS not in str(scene)
    with transaction(dsn=stack.admin_url) as connection, connection.cursor() as cursor:
        cursor.execute(
            """SELECT parameters->>'reason' FROM sim.command_log
               WHERE run_id=%s AND command_type=%s AND idempotency_key='protect'""",
            (base["run_id"], CONFIGURE),
        )
        assert cursor.fetchone() == ("[REDACTED]",)

    restarted, operator = fresh_client(tmp_path)
    assert state_at(restarted, base).projections[PROTECTIONS][giver]["reason"] == PRIVATE_REASON
    api_command(
        operator,
        base,
        "tabletop.clock.advance",
        {"expected_epoch": 1, "expected_seconds": 0, "to_seconds": 20},
        "exact-expiry",
    )
    killing_events = []
    for index, raider in enumerate(raiders):
        hit = bolt(operator, base, raider, giver, f"expired-{index}")
        assert hit.status_code == 200, hit.get_json()
        killing_events.append(hit.get_json()["event"]["event_id"])
    old = state_at(restarted, base)
    assert old.projections["tabletop.entities"][giver]["dead"]
    assert old.projections[VITALS][giver]["status"] == "DEAD"
    replay = operator.get(f"/api/v2/branches/{base['branch_id']}/replay")
    assert replay.status_code == 200 and replay.get_json()["verified"]
    assert replay.get_json()["state_hash"] == old.state_hash

    resume, successor = activate_from(operator, base, checkpoint)
    assert PROTECTIONS not in state_at(restarted, successor).projections
    api_command(operator, successor, CONFIGURE, parameters(giver), "rewound-protect")
    response = operator.post(resume, json={"request_id": str(uuid.uuid4()), "expected_epoch": 1})
    assert response.status_code == 200, response.get_json()
    hit = bolt(operator, successor, raiders[0], giver, "rewound-bolt")
    assert hit.status_code == 200, hit.get_json()
    restored = state_at(restarted, successor)
    assert restored.projections["tabletop.entities"][giver]["hp"] == 1
    assert giver not in restored.projections.get(VITALS, {})
    assert state_at(restarted, base).projections["tabletop.entities"][giver]["dead"]
    replay = operator.get(f"/api/v2/branches/{successor['branch_id']}/replay")
    assert replay.status_code == 200 and replay.get_json()["verified"]
    assert replay.get_json()["state_hash"] == restored.state_hash
    visible = player.get(
        path.replace(base["branch_id"], successor["branch_id"]) + "/scene"
    ).get_json()
    assert not {row["source_event_id"] for row in visible["recent_observations"]} & set(
        killing_events
    )
```
