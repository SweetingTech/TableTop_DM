# Network and deployment

The [six-player host](LAST_LANTERN.md) runs inside the Compose app and uses its internal
loopback port 8000. The `--lantern` option advertises the published loopback port for
A2A unless you configured an explicit origin. Keep database and model ports private.

The live harbor map, rolling context and transcript reader use that same authenticated
app origin. They require no second spectator port. Search runs on the host.
Session continuation and saved-table switching also use the signed-in host's
existing connection. Private saves stay on the server inside the provider volume.
The guided outing, escort and shipment all share this arrangement. For remote
viewing, the original host can use the dashboard over a private tunnel. A
player invitation grants access to the player's own view. Keep the host login
and each independent agent's one-time seat key private.
When you select a remote model, its prompts can include short excerpts from the
character's own history, subject to the same perception limits as current speech.

For a private second computer with an existing SSH login, follow
[Join from another computer](GUI_PLAYTEST_GUIDE.md#join-from-another-computer).
Forward only the app port and keep the host's loopback binding. Remote players
need no access to Ollama, PostgreSQL, Redis, Qdrant or the operator credentials.
The [character author](OPERATIONS.md#ai-player-setup) runs through the app.

Keep [provider settings](OPERATIONS.md#private-ai-provider-settings) on a trusted
administration connection. Ollama and LM Studio presets use loopback or Docker's
host alias. Hosted profiles use HTTPS. [OpenRouter](https://openrouter.ai/docs/quickstart)
uses `https://openrouter.ai/api/v1`. Custom hosts must look like public DNS names.
Validation checks syntax offline. Apply outbound network restrictions for actual DNS
destinations. The client appends `/chat/completions`, rejects redirects and sends the
saved credential as a bearer token. A2A peers never receive this token.

[Hermes A2A](HERMES_A2A.md) uses the existing application port. With
`TTDM_A2A_PUBLIC_URL` configured, route `GET /.well-known/agent-card.json` and
`POST /a2a` to that application. Only loopback origins allow plain HTTP. Terminate
TLS for remote agents, preserve the Authorization header, limit request rates and
exclude credentials and message bodies from logs. The advertised origin is fixed in
configuration. The application never initiates a connection to the agent.

The managed stack starts `operator-runner` after applying migrations through 038. The worker connects to the
existing PostgreSQL service and its configured, optional model endpoint. Operator task status
uses the authenticated API on its existing port.

The durable world runner uses the existing PostgreSQL connection for clock work leases.
Apply migrations through 020 before replacing the application and runner images. Scoped
narration uses the same authenticated API and PostgreSQL connection. Prose is generated locally.
Decision origins use the existing private command ledger in that PostgreSQL database.
Speech cadence uses the existing private choice evidence and optional dialogue provider.
The console renews presence over its authenticated API connection. The existing runner checks
stored deadlines without a separate service or listening port.
Character recap is authenticated and uses the retained command and observation stores.

This document describes the default managed topology, trust boundaries, ports, and primary data
flows. The default deployment is intentionally local-only.

Roster recovery deploys with migration013 and the matching current frontend bundle. The final
human seat/control change shares one actor-scoped database commit; last-seat removal revokes
body/runtime-owner access and fences paused runners. Independent account world roles remain.
Console polling uses the existing authenticated, perception-scoped scene endpoint. Map assets
are local `/static/` resources; only perceived-zone configuration and self-experience readiness
reach the human interface. They do not enter character cognition or grant broader world access.

Authoritative melee/spell rules execute locally in the kernel with existing PostgreSQL state and
ledger transactions. They add no provider, service, port or migration. Deploy current frontend
assets together with API request contract 2.0.0 so console spell proposals use registered IDs.

Character retrieval reads existing PostgreSQL mind/binding records under actor scope and builds a
local learned-claim view. It does not send searches to the world's public/vector lore catalog.
Configured dialogue providers receive only scoped fiction and anonymous grounding references.
Global Qdrant lore search defaults to PUBLIC and validates returned world/visibility; it is not a
character learning channel. This change adds no port, service, migration or provider configuration.

This API version requires migrations through 038, including frozen snapshot artifact identity,
character history/bindings,
private proposal receipts, controller ownership and human choice evidence. Revision, binding, and proposal
records stay in PostgreSQL under actor-scoped forced RLS; no new port or external service is added.
The migration owner remains separate from the runtime login. Card revisions are authored source
material, while binding rows are private controller configuration outside the sensory event stream.
Character advice uses deterministic policy by default. Receipt routes require authenticated
world/body control. Apply migrations and verify readiness before routing traffic to the upgraded API.

Character execution adds an internal `runner` service using the runtime database role and artifact
volume. The service runs without a listening port. The perception `projector` delivers frozen
observations before dependent decisions. Managed startup and full-stack CI include both services.
Autonomy is explicit per body; old runtime selections do not activate it.

The internal `world-runner` service independently drives enabled canonical LIVE clocks and initial
offscreen WEED/REST activities through normal kernel commands. It shares the runtime role/artifact
volume and has no listening port or provider dependency. Clock setup selects an explicitly granted
world AGENT; UTC cadence and offline policy are operational, simulated time is branch-scoped.
It is idle for unconfigured/paused clocks. No schema migration or new store is added; projection,
activity effects and next work commit with the existing ledger/outbox.

Activity timing and resource accounting travel through that same transaction. The app and
world runner should use the same image revision. The branch clock inspection route requires
world-management authority, and detailed accounting in a clock event uses the event's
existing restricted audience.

Optional dialogue generation adds outbound HTTP(S) only when `TTDM_DIALOGUE_MODE=openai-compatible`
is explicitly configured with an endpoint/model. API and runner call that chosen base's
`/chat/completions`; the browser receives no provider credential. Requests contain sanitized
subjective identity/experience, not hidden world state, card secrets or controller/profile IDs.
Choose a trusted endpoint. Redirects are rejected; calls have bounded timeout/response size and
no automatic retry. Existing ports and inbound authentication remain unchanged. Deterministic
actions and template fallback work with the default `off` mode and no provider access.

Optional `TTDM_DELIBERATION_MODE=openai-compatible` allows the API and runner to make bounded
outbound requests to the chosen `/chat/completions` endpoint. The provider receives the eligible
action names and scoped character fiction for live decisions. Assign provider credentials to
the server environment. Transport rejects redirects and bounds request size, retries and elapsed time.

Movement and speech/combat profiles use private forced-RLS evidence stored atomically with source
commands. Profile inspection requires body control or the same world's explicit mind-read authority
and sends `Cache-Control: no-store`. Neither history weighting nor fixed speech templates introduce
a network provider. Apply migration 009 with the owner before upgrading API and runner processes;
the runtime keeps SELECT/INSERT-only access to append-only choice evidence.

## Default network diagram

```mermaid
flowchart LR
    subgraph Host[Developer workstation]
        Browser[Browser\n127.0.0.1]
        CLI[manage.py / CLI / tests]

        subgraph Compose[Docker Compose project: tabletop-dm-v2]
            App[app\nFlask API + React assets\n:8000]
            Worker[worker\nRQ experiment executor]
            Runner[runner\nBounded character executor]
            WorldRunner[world-runner\nClock and offscreen activities]
            Projector[projector\nFrozen perception outbox]
            Migrate[migrate\none-shot owner job]
            PG[(PostgreSQL 16\n:5432)]
            Redis[(Redis 7\n:6379)]
            Qdrant[(Qdrant\nHTTP :6333 / gRPC :6334)]
            Artifacts[(artifacts_data\nsnapshots, pools, reports)]
        end
    end

    Browser -->|HTTPS/HTTP + HttpOnly session cookie| App
    CLI -->|HTTP + operator header or session| App
    CLI -->|Compose lifecycle| Compose
    App -->|least-privilege SQL + actor context| PG
    Worker -->|least-privilege SQL| PG
    Runner -->|fenced commands and due work| PG
    WorldRunner -->|atomic clock/activity ticks| PG
    Projector -->|frozen observation delivery| PG
    Migrate -->|owner SQL; exits after apply| PG
    App -->|authenticated Redis protocol| Redis
    Worker <-->|RQ jobs + retry state| Redis
    App -->|HTTP semantic retrieval| Qdrant
    Worker -->|HTTP semantic retrieval| Qdrant
    App <-->|content-addressed files| Artifacts
    Worker <-->|trial/report files| Artifacts
    Runner <-->|snapshot artifacts| Artifacts
    WorldRunner <-->|snapshot artifacts| Artifacts
```

All published ports bind to `127.0.0.1` unless the operator explicitly changes a bind-address
variable. Containers communicate on the private Compose network through service DNS names.
The migration job builds its owner connection from `POSTGRES_USER` and `POSTGRES_PASSWORD`.
The API and workers build a least-privilege connection from `APP_DATABASE_USER` and
`APP_DATABASE_PASSWORD`. The startup code percent-encodes raw credentials before connecting to
PostgreSQL or Redis.

On Docker Desktop, the API and workers reach a local model server through `host.docker.internal`.
The Last Lantern LM Studio fallback uses port 1234 on this host. It needs
no OpenRouter key on the local request. For Muse Glimmer, also verify the
server supports `/v1/completions`. Keep the endpoint private.
Use the Ollama or LM Studio OpenAI-compatible `/v1` base URL and verify `/v1/models` from a
container before running the campaign. The browser continues talking to the TableTop DM API.
Keep provider keys in private server configuration. Provider connectivity and remote player
access are configured separately. See the [local model playtest](PLAYTEST_GUIDE.md#2-start-a-model-provider)
and [Docker Desktop networking reference](https://docs.docker.com/desktop/features/networking/).

## Port and exposure table

| Service | Container port | Default host binding | Authentication | Normal caller |
| --- | ---: | --- | --- | --- |
| App | 8000 | `127.0.0.1:8000` | HTTP-only user session or operator token | browser, CLI, Playwright |
| PostgreSQL | 5432 | `127.0.0.1:5432` | generated owner/runtime passwords | migrate, app, worker, integration tests |
| Redis | 6379 | `127.0.0.1:6379` | generated password | app, worker |
| Qdrant HTTP | 6333 | `127.0.0.1:6333` | network boundary in local profile | app, worker, readiness |
| Qdrant gRPC | 6334 | `127.0.0.1:6334` | network boundary in local profile | optional local clients |

The application is the only endpoint intended for human interaction. Direct database, Redis, and
Qdrant ports are published for local diagnostics and integration tests, not for remote clients.

## Trust boundaries

```mermaid
flowchart TB
    U[Untrusted browser input] --> S[Session + CSRF-adjacent same-origin boundary]
    A[Automation input] --> O[Operator-token + Host/Origin boundary]
    S --> R[Product role checks]
    O --> R
    R --> C[World-scoped actor/capability checks]
    C --> T[Typed command transaction]
    T --> D[Forced-RLS durable stores]
    T --> P[Public event/projection response]
    D --> X[Secret/private rows]
    X -. controller or explicit same-world permission .-> P
```

The boundaries serve different purposes:

1. **Session boundary** identifies a human account.
2. **Product-role boundary** controls Admin, DM, and Player workflows.
3. **Actor/capability boundary** controls a simulation mutation inside one world.
4. **Typed-command boundary** validates domain input and branch eligibility.
5. **RLS boundary** limits durable rows even if application code is wrong.
6. **Visibility boundary** prevents secret state, DM notes, and unobserved events from entering
   public responses.

## Request flows

### Human login

```mermaid
sequenceDiagram
    participant B as Browser
    participant A as App
    participant P as PostgreSQL
    B->>A: POST /api/v2/auth/login
    A->>P: load credentials / record attempt
    P-->>A: account + password hash metadata
    A-->>B: Set-Cookie ttdm_session (HttpOnly, SameSite=Lax)
    B->>A: GET /api/v2/bootstrap + cookie
    A->>P: session hash + account/world roles
    P-->>A: authorized bootstrap projection
    A-->>B: worlds, actor, workspace permissions
```

Password hashing uses `scrypt`; raw passwords and session tokens are never stored. The cookie is
marked `Secure` when the request is HTTPS.

### Canonical command

```mermaid
sequenceDiagram
    participant U as Browser/runtime
    participant A as App
    participant K as Command repository
    participant P as PostgreSQL
    U->>A: typed proposal + IDs + idempotency key
    A->>K: authenticated account/actor context
    K->>P: BEGIN; set_config(app.actor_id); lock branch
    K->>K: validate schema, lineage, capability, control
    K->>K: deterministic handler + deltas
    K->>P: projection + command + event + outbox
    P-->>K: COMMIT
    K-->>A: receipt + state/event hashes
    A-->>U: canonical result
```

No model or client receives a direct database mutation path.

World operators use the existing API connection to request or release a branch checkpoint hold.
Apply migration 021 before starting the updated API and workers. Checkpoint status requires
current manager capabilities for that world.

Apply migration 022 before using the campaign checkpoint capture API. The existing artifact volume
stores private archive bytes alongside the source files required for verification.

Migration 023 uses the existing PostgreSQL, projector and world-runner services for automatic
checkpoints. Schedule configuration uses the same world-manager API authority as manual capture.

Migration 024 adds checkpoint retention using the same PostgreSQL and private artifact store.
The API process needs write access to that store to clean up explicitly retired files.

Migration 025 backfills the canonical continuation in PostgreSQL. The API and world runner
hydrate the same pointer using their existing database connection.

Migration 026 uses those same PostgreSQL and artifact connections to validate and store
rewind plans. Preparation requires access to the private checkpoint files and source artifacts.

Migration 027 uses the existing projector and snapshot volume during activation. The API
writes an immutable replay baseline to the snapshot volume before it commits the switch.

Migration 028 uses the existing API, world-runner and character-runner services. After
resume commits, those workers discover due work on the restored timeline.
Migration 029 adds a database check for the versioned restore hash. Run it with the
corresponding API build before preparing or activating rewinds that restore pending mechanics.
Migration 030 installs the durable correction scope guard in PostgreSQL. Correction and
resurrection use the existing API, database and projector services.
Migration 031 installs the activation commit check for prepared corrections. Apply it
before enabling this request field on the API.
Migration 032 installs the narration insert fence in the existing PostgreSQL database.
Deploy the matching API after the migration so rejected requests return 403.

### Scenario job

```mermaid
sequenceDiagram
    participant A as App
    participant R as Redis
    participant W as Worker
    participant P as PostgreSQL
    participant F as Artifact volume
    A->>P: persist scenario/job checkpoint
    A->>R: enqueue job identifier and attempt
    W->>R: reserve job
    W->>P: load snapshot/cohort metadata
    loop each trial
        W->>P: create isolated branch and trial ledger
        W->>F: write immutable output artifact
        W->>P: save facts, metrics, checkpoint
    end
    W->>F: write cohort report
    W->>P: mark job completed
```

The managed Scenario Lab sends queued launches through the existing `experiments` queue.
Deploy the API and worker from the same build with the same database, Redis and shared
artifact volume. A restart reconstructs inspection history from PostgreSQL and immutable
artifacts. Inline requests run in the API process.

## Volumes and data paths

```text
postgres_data  -> PostgreSQL cluster
redis_data     -> queue persistence
qdrant_data    -> vector collections
artifacts_data -> snapshots, Parquet pools, trials, reports, calibration evidence
```

Use the [offline campaign backup and restore](CAMPAIGN_BACKUP.md) to capture PostgreSQL,
Redis, Qdrant, and artifacts at the same stopped boundary. Give the restored Compose project
its own loopback ports and matching private store credentials.

## Remote deployment requirements

The default localhost URLs are for play on the machine running the stack. To allow offsite
players, terminate HTTPS on an authenticated reverse proxy or private access gateway. Keep the
application and stores on its private network. Players still sign in to TableTop DM with their
own accounts and per-world roles. Verify forced password change, browser cookies, access to the
intended game, and denial for another world through the final HTTPS origin before inviting players.

The repository does not claim that changing `APP_BIND_ADDRESS` to `0.0.0.0` creates a secure
internet deployment. A remote deployment needs, at minimum:

- a reverse proxy or ingress terminating TLS;
- secure cookies and a reviewed trusted-proxy configuration;
- firewall rules that keep PostgreSQL, Redis, and Qdrant private;
- Qdrant authentication or an isolated service network;
- unique external secrets from a secret manager;
- a strict `CORS_ALLOWED_ORIGINS` policy;
- Host/Origin handling appropriate to the public domain;
- rate limiting and centralized security logging;
- database and artifact backups with restore tests;
- an explicit telemetry and data-retention policy.

Only the reverse proxy should be publicly reachable:

```mermaid
flowchart LR
    Internet -->|443/TLS| Proxy[Reverse proxy / ingress]
    Proxy -->|private HTTP| App[TableTop DM app :8000]
    App --> Private[Private PostgreSQL / Redis / Qdrant network]
    Worker[Private worker] --> Private
```

## Readiness and failure behavior

- App liveness does not imply dependencies are safe for traffic.
- The migration job must complete before app or worker starts.
- `/readyz` fails with details when PostgreSQL, migration state, Redis, or Qdrant is unavailable.
- Authenticated campaign status reports worker pulses and overdue work separately from `/readyz`.
- An interrupted experiment is restored as retryable failure, not silently replayed.
- A failed command transaction writes no projection, ledger, or outbox partial.
- Missing actor context fails closed under RLS.

See [Operations](OPERATIONS.md) for lifecycle commands, backups, credentials, and migrations.

Population routines use the existing application, PostgreSQL projection and world-runner services;
they add no listener or provider endpoint. Deploy migration 011 before the new application image.
The readiness check expects `011_population_body_binding.sql`. Routine execution is opt-in and
follows the clock's explicit pause/downtime policy. This change does not enable a model provider or
alter operator credentials. See the [setup workflow](API_AND_WORKFLOWS.md#population-binding-and-npc-routines).

Opt-in travel/sleep/social schedules share this same worker and projection transaction. Their schema
remains 011; the application additionally requires snapshot migration 012. Clock retries cover
location, rest, food and joint attendance together; separate
processes do not each award their own effects. Private routes and appointment schedules are manager
inspection only. These features add no port, database table or model-provider connection.

Daily goal selection executes within that same world-runner transaction and requires no external
AI connection. Daily planning uses schema 011 and the existing service topology. Planner metadata is
manager-only inspection; the served console reads existing perception-scoped physical activities.

Optional NPC belief/persona motivation uses the same worker, PostgreSQL transaction and schema 011.
Configure an explicit world-scoped mind-read grant for its clock executor and keep the existing
perception projector running. It makes no provider/network call under the clock lock and adds no
listener or secret. Private authored-card RLS is unchanged. Deploying code does not enable motivated
routines; association, pinning and opt-in configuration are separate operator actions.
