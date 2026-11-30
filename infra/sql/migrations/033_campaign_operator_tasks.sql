CREATE TABLE sim.campaign_operator_tasks (
    task_id uuid PRIMARY KEY,
    world_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    run_id uuid NOT NULL,
    requester_actor_id uuid NOT NULL REFERENCES sim.actors(id),
    operator_actor_id uuid NOT NULL,
    operator_role text GENERATED ALWAYS AS ('CAMPAIGN_OPERATOR'::text) STORED,
    idempotency_key text NOT NULL CHECK (length(idempotency_key) BETWEEN 1 AND 200),
    request_hash text NOT NULL CHECK (request_hash ~ '^[0-9a-f]{64}$'),
    request jsonb NOT NULL CHECK (jsonb_typeof(request) = 'object'),
    progress jsonb NOT NULL CHECK (jsonb_typeof(progress) = 'object'),
    status text NOT NULL CHECK (status IN ('QUEUED','RUNNING','COMPLETED','FAILED','BLOCKED','CANCELLED')),
    revision bigint NOT NULL DEFAULT 0 CHECK (revision >= 0),
    cancel_requested boolean NOT NULL DEFAULT false,
    available_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    lease_token uuid,
    lease_until timestamptz,
    UNIQUE (world_id, task_id),
    UNIQUE (world_id, requester_actor_id, idempotency_key),
    FOREIGN KEY (world_id, branch_id, run_id) REFERENCES sim.runs(world_id, branch_id, id),
    FOREIGN KEY (world_id, operator_actor_id, operator_role)
      REFERENCES sim.actor_roles(world_id, actor_id, role),
    CHECK ((status = 'RUNNING' AND lease_token IS NOT NULL AND lease_until IS NOT NULL)
        OR (status <> 'RUNNING' AND lease_token IS NULL AND lease_until IS NULL))
);

CREATE INDEX campaign_operator_task_queue
  ON sim.campaign_operator_tasks(world_id, operator_actor_id, available_at, created_at, task_id)
  WHERE status IN ('QUEUED','RUNNING');

CREATE TABLE sim.campaign_operator_task_dependencies (
    world_id uuid NOT NULL,
    task_id uuid NOT NULL,
    prerequisite_id uuid NOT NULL,
    PRIMARY KEY (world_id, task_id, prerequisite_id),
    FOREIGN KEY (world_id, task_id) REFERENCES sim.campaign_operator_tasks(world_id, task_id),
    FOREIGN KEY (world_id, prerequisite_id) REFERENCES sim.campaign_operator_tasks(world_id, task_id),
    CHECK (task_id <> prerequisite_id)
);

ALTER TABLE sim.campaign_operator_tasks ENABLE ROW LEVEL SECURITY;
ALTER TABLE sim.campaign_operator_tasks FORCE ROW LEVEL SECURITY;
ALTER TABLE sim.campaign_operator_task_dependencies ENABLE ROW LEVEL SECURITY;
ALTER TABLE sim.campaign_operator_task_dependencies FORCE ROW LEVEL SECURITY;

CREATE FUNCTION sim.can_manage_operator_tasks(target_world uuid) RETURNS boolean
LANGUAGE sql STABLE SET search_path = pg_catalog, sim AS $$
    SELECT sim.has_world_capability(target_world, 'world.read.all')
       AND sim.has_world_capability(target_world, 'entity.control')
       AND EXISTS (SELECT 1 FROM sim.actors
                   WHERE id=sim.current_actor_id() AND actor_kind='HUMAN' AND is_active);
$$;

REVOKE ALL ON FUNCTION sim.can_manage_operator_tasks(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION sim.can_manage_operator_tasks(uuid) TO tabletop_app;

CREATE POLICY campaign_operator_tasks_read ON sim.campaign_operator_tasks FOR SELECT USING (
    sim.can_manage_operator_tasks(world_id)
    OR (operator_actor_id=sim.current_actor_id()
        AND sim.has_world_capability(world_id, 'campaign.operator'))
);
CREATE POLICY campaign_operator_tasks_create ON sim.campaign_operator_tasks FOR INSERT WITH CHECK (
    requester_actor_id=sim.current_actor_id() AND sim.can_manage_operator_tasks(world_id)
);
CREATE POLICY campaign_operator_tasks_progress ON sim.campaign_operator_tasks FOR UPDATE USING (
    sim.can_manage_operator_tasks(world_id)
    OR (operator_actor_id=sim.current_actor_id()
        AND sim.has_world_capability(world_id, 'campaign.operator'))
) WITH CHECK (
    sim.can_manage_operator_tasks(world_id)
    OR (operator_actor_id=sim.current_actor_id()
        AND sim.has_world_capability(world_id, 'campaign.operator'))
);
CREATE POLICY campaign_operator_task_dependencies_read ON sim.campaign_operator_task_dependencies
FOR SELECT USING (
    EXISTS (SELECT 1 FROM sim.campaign_operator_tasks task
            WHERE (task.world_id,task.task_id) =
              (campaign_operator_task_dependencies.world_id,campaign_operator_task_dependencies.task_id))
);
CREATE POLICY campaign_operator_task_dependencies_create ON sim.campaign_operator_task_dependencies
FOR INSERT WITH CHECK (
    sim.can_manage_operator_tasks(world_id)
    AND EXISTS (SELECT 1 FROM sim.campaign_operator_tasks task
                WHERE (task.world_id,task.task_id) =
                  (campaign_operator_task_dependencies.world_id,campaign_operator_task_dependencies.task_id)
                  AND task.requester_actor_id=sim.current_actor_id())
);

REVOKE ALL ON sim.campaign_operator_tasks, sim.campaign_operator_task_dependencies FROM PUBLIC;
GRANT SELECT, INSERT ON sim.campaign_operator_tasks,
  sim.campaign_operator_task_dependencies TO tabletop_app;
GRANT UPDATE (progress,status,revision,cancel_requested,available_at,updated_at,lease_token,lease_until)
  ON sim.campaign_operator_tasks TO tabletop_app;
