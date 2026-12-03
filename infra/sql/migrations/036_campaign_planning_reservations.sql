-- Reserve a planning call before the worker contacts its external model provider.
-- A lost lease or response cannot refund a reservation or replay the same call.
CREATE TABLE sim.campaign_planning_reservations (
    world_id uuid NOT NULL,
    branch_id uuid NOT NULL,
    run_id uuid NOT NULL,
    operator_actor_id uuid NOT NULL REFERENCES sim.actors(id),
    task_id uuid NOT NULL,
    lease_revision bigint NOT NULL CHECK (lease_revision > 0),
    slot integer NOT NULL CHECK (slot BETWEEN 1 AND 10000),
    reserved_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (world_id, branch_id, run_id, slot),
    UNIQUE (world_id, task_id, lease_revision),
    FOREIGN KEY (world_id, branch_id, run_id) REFERENCES sim.runs(world_id, branch_id, id),
    FOREIGN KEY (world_id, task_id) REFERENCES sim.campaign_operator_tasks(world_id, task_id)
);

ALTER TABLE sim.campaign_planning_reservations ENABLE ROW LEVEL SECURITY;
ALTER TABLE sim.campaign_planning_reservations FORCE ROW LEVEL SECURITY;
CREATE POLICY campaign_planning_reservation_read ON sim.campaign_planning_reservations
    FOR SELECT USING (
        operator_actor_id=sim.current_actor_id()
        AND sim.has_world_capability(world_id, 'campaign.operator')
    );
CREATE POLICY campaign_planning_reservation_insert ON sim.campaign_planning_reservations
    FOR INSERT WITH CHECK (
        operator_actor_id=sim.current_actor_id()
        AND sim.has_world_capability(world_id, 'campaign.operator')
        AND EXISTS (
            SELECT 1 FROM sim.campaign_operator_tasks task
            WHERE (task.world_id,task.task_id,task.operator_actor_id,task.revision)=
                  (campaign_planning_reservations.world_id,campaign_planning_reservations.task_id,
                   campaign_planning_reservations.operator_actor_id,
                   campaign_planning_reservations.lease_revision)
              AND task.status='RUNNING' AND task.lease_until>clock_timestamp()
              AND NOT task.cancel_requested
              AND task.progress->>'active_branch_id'=campaign_planning_reservations.branch_id::text
              AND task.progress->>'active_run_id'=campaign_planning_reservations.run_id::text
        )
        AND EXISTS (
            SELECT 1 FROM sim.campaign_continuations current_timeline
            JOIN sim.runs run ON (run.world_id,run.branch_id)=
                (current_timeline.world_id,current_timeline.branch_id)
            WHERE (run.world_id,run.branch_id,run.id)=
                  (campaign_planning_reservations.world_id,campaign_planning_reservations.branch_id,
                   campaign_planning_reservations.run_id)
              AND run.run_kind='LIVE'
        )
    );

CREATE TRIGGER campaign_planning_reservations_append_only
    BEFORE UPDATE OR DELETE ON sim.campaign_planning_reservations
    FOR EACH ROW EXECUTE FUNCTION infra_meta.reject_mutation();
GRANT SELECT, INSERT ON sim.campaign_planning_reservations TO tabletop_app;
