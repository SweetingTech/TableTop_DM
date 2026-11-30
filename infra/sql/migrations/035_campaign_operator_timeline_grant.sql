INSERT INTO sim.actor_capabilities (world_id, actor_id, capability)
SELECT revision.world_id, revision.actor_id, additional.capability
FROM sim.actor_capabilities revision
JOIN sim.actor_roles role ON (role.world_id,role.actor_id)=(revision.world_id,revision.actor_id)
JOIN sim.actors actor ON actor.id=revision.actor_id
CROSS JOIN (VALUES ('entity.read.secret'), ('mind.write.all')) AS additional(capability)
WHERE revision.capability='campaign.operator.revise' AND role.role='CAMPAIGN_OPERATOR'
  AND actor.is_active AND actor.actor_kind='AGENT'
  AND EXISTS (
      SELECT 1 FROM sim.actor_capabilities enabled
      WHERE (enabled.world_id,enabled.actor_id)=(revision.world_id,revision.actor_id)
        AND enabled.capability='campaign.operator'
  )
ON CONFLICT DO NOTHING;
