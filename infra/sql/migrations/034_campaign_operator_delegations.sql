ALTER TABLE sim.campaign_operator_tasks
    ADD COLUMN parent_task_id uuid,
    ADD COLUMN delegated_step integer,
    ADD CONSTRAINT campaign_operator_delegate_parent
      FOREIGN KEY (world_id, parent_task_id) REFERENCES sim.campaign_operator_tasks(world_id, task_id),
    ADD CONSTRAINT campaign_operator_delegate_step
      UNIQUE (world_id, parent_task_id, delegated_step),
    ADD CONSTRAINT campaign_operator_delegate_scope CHECK (
        (parent_task_id IS NULL AND delegated_step IS NULL) OR
        (parent_task_id IS NOT NULL AND parent_task_id <> task_id
            AND delegated_step IS NOT NULL AND delegated_step BETWEEN 1 AND 32)
    );

DROP POLICY campaign_operator_tasks_create ON sim.campaign_operator_tasks;
CREATE POLICY campaign_operator_tasks_create ON sim.campaign_operator_tasks FOR INSERT WITH CHECK (
    (parent_task_id IS NULL AND requester_actor_id=sim.current_actor_id()
        AND sim.can_manage_operator_tasks(world_id))
    OR
    (parent_task_id IS NOT NULL AND status='QUEUED' AND operator_actor_id=sim.current_actor_id()
        AND sim.has_world_capability(world_id, 'campaign.operator')
        AND EXISTS (
            SELECT 1 FROM sim.campaign_operator_tasks parent
            WHERE (parent.world_id,parent.task_id,parent.requester_actor_id,parent.operator_actor_id)=
                  (campaign_operator_tasks.world_id,campaign_operator_tasks.parent_task_id,
                   campaign_operator_tasks.requester_actor_id,campaign_operator_tasks.operator_actor_id)
              AND parent.parent_task_id IS NULL AND parent.status='RUNNING'
              AND parent.lease_until>clock_timestamp() AND NOT parent.cancel_requested
              AND parent.progress->>'active_branch_id'=campaign_operator_tasks.branch_id::text
              AND parent.progress->>'active_run_id'=campaign_operator_tasks.run_id::text
        ))
);
