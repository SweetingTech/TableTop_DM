# Campaign backup and isolated restore

Use `scripts/campaign_backup.py` with the local Docker Compose deployment. The bundle contains
the four Compose volumes for PostgreSQL, Redis, Qdrant, and application artifacts. Together they
hold campaign records, stored checkpoints, worker queues, and lore. Keep the bundle in private
storage. It contains the underlying data, including private campaign state and database login
verifiers. The manifest contains image identities, file sizes, and hashes. It omits environment
values and provider credentials.

## Make a consistent backup

Stop the application and all workers before stopping their stores. Keep the stopped containers
and volumes in place until the backup finishes.

```powershell
docker compose --env-file .env -f infra/docker-compose.yml stop --timeout 90 app worker projector runner world-runner operator-runner
docker compose --env-file .env -f infra/docker-compose.yml stop --timeout 90 postgres redis qdrant
python scripts/campaign_backup.py backup --project tabletop-dm-v2 D:/private-backups/campaign-2026-12-03
```

Use a new destination directory under a private parent directory. The command checks that the
expected labeled volumes belong to the named project and have no active mounts. It writes the
manifest after all archives finish. Retain the private configuration and the recorded service
images separately. Once the backup completes, restart the source Compose project as usual.

## Restore a copy

Use a new Compose project and retain the images recorded in `manifest.json`. The original and
restored PostgreSQL and Redis instances use the source configuration's matching database and
store credentials. Copy those credentials into a private environment file for the restored stack,
with distinct loopback ports. Keep the reserved destination project stopped until extraction
finishes. Restore verifies all four hashes and checks the archive structure before creating any
volume. It requires a fresh project and preserves numeric file ownership and permissions.

```powershell
python scripts/campaign_backup.py restore --project tabletop-dm-restore D:/private-backups/campaign-2026-12-03
docker compose -p tabletop-dm-restore --env-file D:/private-backups/restore.env -f infra/docker-compose.yml up -d app projector
```

Run the restored copy in isolation first. Check `/readyz`, sign in with the expected role, replay
the canonical branch, and open a retained checkpoint through its scoped API. The checkpoint
read verifies the copied archive's integrity. Confirm a known Redis-backed queue and Qdrant lore
record when they are part of the saved campaign. PostgreSQL, Redis, and Qdrant must use their
recorded image versions for this physical restore. The Compose mount at `/app/artifacts` must
stay the same so saved artifact URIs resolve. Start additional runners after verification, with
model calls still off unless this copy needs them. Use the normal migration workflow for a
subsequent upgrade.

Restore accepts backups from a trusted private source. An incomplete restore must stay stopped.
If a failed restore leaves a volume because Docker could not remove it, use a new project for
the retry and inspect the incomplete project separately.
