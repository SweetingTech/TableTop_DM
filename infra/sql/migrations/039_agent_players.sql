-- Per-seat owners satisfy the existing character, grant and membership FKs.
-- An agent has no credential. A human always retains the existing password rules.
ALTER TABLE identity.users
  ALTER COLUMN password_hash DROP NOT NULL,
  ADD COLUMN agent_game_id uuid REFERENCES tabletop.games(id) ON DELETE RESTRICT,
  ADD COLUMN agent_setup jsonb,
  ADD CONSTRAINT agent_player_shape CHECK (
    (agent_game_id IS NULL AND password_hash IS NOT NULL AND agent_setup IS NULL)
    OR (agent_game_id IS NOT NULL AND password_hash IS NULL
        AND agent_setup IS NOT NULL AND jsonb_typeof(agent_setup)='object'
        AND NOT password_change_required AND is_active AND deleted_at IS NULL
        AND last_login_at IS NULL AND failed_login_count=0 AND locked_until IS NULL)
  );
CREATE INDEX agent_game_owners ON identity.users(agent_game_id) WHERE agent_game_id IS NOT NULL;

CREATE FUNCTION identity.manages_agent_game(target_game uuid) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog AS $$
  SELECT EXISTS (
    SELECT 1 FROM tabletop.games g
    JOIN identity.users u ON u.actor_id=sim.current_actor_id()
    WHERE g.id=target_game AND u.is_active AND u.deleted_at IS NULL AND u.agent_game_id IS NULL
    AND (
      EXISTS (SELECT 1 FROM identity.global_roles r WHERE r.user_id=u.id AND r.role='ADMIN')
      OR (
        EXISTS (SELECT 1 FROM identity.world_roles r
                WHERE (r.user_id,r.world_id,r.role)=(u.id,g.world_id,'DM'))
        AND (g.host_user_id=u.id OR EXISTS (
          SELECT 1 FROM tabletop.game_members m WHERE m.game_id=g.id AND m.user_id=u.id
            AND m.membership_role='CO_DM' AND m.status IN ('JOINED','READY')
        ))
      )
    )
  )
$$;
REVOKE ALL ON FUNCTION identity.manages_agent_game(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION identity.manages_agent_game(uuid) TO tabletop_app;

CREATE FUNCTION identity.guard_agent_owner() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
  IF TG_OP='UPDATE' THEN
    IF OLD.agent_game_id IS NOT NULL OR NEW.agent_game_id IS NOT NULL THEN
      RAISE EXCEPTION 'agent ownership and setup are immutable' USING ERRCODE='23514';
    END IF;
  ELSIF NEW.agent_game_id IS NOT NULL THEN
    IF NOT identity.manages_agent_game(NEW.agent_game_id) OR NOT EXISTS (
      SELECT 1 FROM sim.actors a WHERE a.id=NEW.actor_id AND a.actor_kind='AGENT'
        AND a.is_active AND a.auth_subject IS NULL
    ) THEN
      RAISE EXCEPTION 'agent requires a game manager and agent actor' USING ERRCODE='23514';
    END IF;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER guard_agent_owner BEFORE INSERT OR UPDATE ON identity.users
  FOR EACH ROW EXECUTE FUNCTION identity.guard_agent_owner();

CREATE FUNCTION identity.guard_agent_scope() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog AS $$
DECLARE
  game_id uuid;
  world_id uuid;
  target uuid;
BEGIN
  IF TG_TABLE_SCHEMA='sim' THEN
    IF TG_TABLE_NAME='actors' THEN
      target := NEW.id;
    ELSE
      target := NEW.actor_id;
    END IF;
    SELECT g.id,g.world_id INTO game_id,world_id FROM identity.users u
      JOIN tabletop.games g ON g.id=u.agent_game_id WHERE u.actor_id=target;
  ELSE
    IF TG_TABLE_NAME='characters' THEN
      target := NEW.owner_user_id;
    ELSE
      target := NEW.user_id;
    END IF;
    SELECT g.id,g.world_id INTO game_id,world_id FROM identity.users u
      JOIN tabletop.games g ON g.id=u.agent_game_id WHERE u.id=target;
  END IF;
  IF game_id IS NULL THEN RETURN NEW; END IF;

  CASE TG_TABLE_NAME
    WHEN 'actors' THEN
      IF NEW.actor_kind='AGENT' AND NEW.auth_subject IS NULL THEN RETURN NEW; END IF;
    WHEN 'world_roles', 'actor_roles' THEN
      IF NEW.world_id=world_id AND NEW.role='PLAYER' THEN RETURN NEW; END IF;
    WHEN 'actor_capabilities' THEN
      IF NEW.world_id=world_id AND NEW.capability IN
         ('world.read','action.propose','action.commit','entity.act') THEN RETURN NEW; END IF;
    WHEN 'game_members' THEN
      IF NEW.game_id=game_id AND NEW.membership_role='PLAYER' THEN RETURN NEW; END IF;
    WHEN 'characters' THEN
      IF NEW.world_id=world_id THEN RETURN NEW; END IF;
    ELSE
      -- No browser sessions or global roles, even via a direct runtime insert.
      NULL;
  END CASE;
  RAISE EXCEPTION 'invalid agent player scope' USING ERRCODE='23514';
END $$;

CREATE TRIGGER agent_no_sessions BEFORE INSERT OR UPDATE OF user_id ON identity.sessions
  FOR EACH ROW EXECUTE FUNCTION identity.guard_agent_scope();
CREATE TRIGGER agent_no_admin BEFORE INSERT OR UPDATE ON identity.global_roles
  FOR EACH ROW EXECUTE FUNCTION identity.guard_agent_scope();
CREATE TRIGGER agent_player_grant BEFORE INSERT OR UPDATE ON identity.world_roles
  FOR EACH ROW EXECUTE FUNCTION identity.guard_agent_scope();
CREATE TRIGGER agent_actor_kind BEFORE UPDATE OF actor_kind,auth_subject ON sim.actors
  FOR EACH ROW EXECUTE FUNCTION identity.guard_agent_scope();
CREATE TRIGGER agent_actor_role BEFORE INSERT OR UPDATE ON sim.actor_roles
  FOR EACH ROW EXECUTE FUNCTION identity.guard_agent_scope();
CREATE TRIGGER agent_actor_capability BEFORE INSERT OR UPDATE ON sim.actor_capabilities
  FOR EACH ROW EXECUTE FUNCTION identity.guard_agent_scope();
CREATE TRIGGER agent_game_scope BEFORE INSERT OR UPDATE ON tabletop.game_members
  FOR EACH ROW EXECUTE FUNCTION identity.guard_agent_scope();
CREATE TRIGGER agent_character_scope BEFORE INSERT OR UPDATE ON tabletop.characters
  FOR EACH ROW EXECUTE FUNCTION identity.guard_agent_scope();
REVOKE ALL ON FUNCTION identity.guard_agent_owner(),identity.guard_agent_scope() FROM PUBLIC;
