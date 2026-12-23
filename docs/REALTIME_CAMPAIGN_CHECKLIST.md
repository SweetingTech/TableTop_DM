# Local real-time campaign checklist

Build these slices in order. The rules library and the world clock must operate concurrently
during a game. Keep one canonical timeline for the party and the city.

The [six-player escort review](verification/last-lantern/2026-12-22-escort.md)
tracks observation timing, retries and regrouping on the harbor map.
Keep those measurements separate from the split-party pub and timed-spell
checks below. Each test exercises different paths through the same simulation.

## 1. Restore new-world creation

- [x] Reproduce the administrator's world creation failure after activating a rewind that
  archives an earlier branch.
- [x] Initialize only new branch state on metadata sync. Keep the existing branch policies
  and protect both the archived source and its live successor.
- [x] Create another world and its live run, restart the API, and verify all three timelines.

## 2. Add the local Library

- [x] Add a GUI with **DM Books** and **Lore** tabs. Upload PDFs privately, show indexing
  progress and failures, and open the exact cited page in an authenticated local viewer.
- [x] Store book, edition, document and excerpt hashes, PDF page, and any explicit page
  label. Use the PDF page number when the file supplies no label.
- [ ] Extract and retain section headings and verified printed-page labels for books
  that do not provide page-label metadata.
- [ ] Choose sources per campaign. Put bestiaries in DM Books, and keep world facts and
  handouts in Lore. Keep DM-only entries and sources outside character retrieval.
- [x] Run local full-text search for both sections in parallel and keep it available
  when model inference is offline. Enforce world and audience scope on search and file access.
- [ ] Run semantic and full-text retrieval together using local embeddings.
- [x] Supply the AI DM's task planner with authorized excerpts and current campaign state.
  Record citations and source hashes in the private DM plan.
- [ ] Apply the campaign's selected edition and approved house-rule precedence to each lookup.
- [ ] Prefetch on meaningful scene changes and player intents. Bound model concurrency,
  prioritize active requests, and discard results invalidated by relevant state changes or rewind.

## 3. Resolve simultaneous play on a shared clock

- [ ] Track separate scene activity for the four players. Preserve scoped perspective updates,
  conversation drafts, and player control while background retrieval is running.
- [ ] Accept independent actions at the same simulated time. Resolve shared NPC attention,
  contested resources, and physical contact in stable causal order through typed commands.
- [ ] Build a private campaign board from authorized set pieces, active threads, and committed
  outcomes. Permit optional scenes to expire and let world events connect threads through
  physical presence or messages. Restore its view from the selected timeline after rewind.
- [ ] Support a campaign spell rule with unlimited casts and a 15-second casting time. Record
  a pending cast, revalidate its target and interruptions at the due time, and apply the
  effect once through the kernel. Keep existing spell rules available for other campaigns.
  The PostgreSQL baseline applies Mend immediately at game second 0. The timed-cast
  acceptance test must hold the effect until second 15.
- [ ] Project cast start, interruptions, and completion to their witnesses. Verify replay,
  retries, and restart during a pending cast.

## 4. Play the pub scenario with four live sessions

The [20-minute playtest report](verification/last-lantern-20-minute-playtest.md)
records the continuous run, the recovered route, and the AI DM planning failures.

- [ ] Start together at the Last Lantern and take the missing sluice crew quest. Split into
  Nera at the quay, Torren at the smithy, and the bard and paladin at the clinic.
- [x] Open four player-only browser sessions in the three staged locations. Submit four
  actions at the same game-clock second and verify that each viewpoint sees its own scene.
- [x] Hold a DM Books lookup while Lore completes. Keep the city clock running and accept
  all four browser actions before the books lookup returns. Both searches return page
  references. See the [four-player browser test](../tests/e2e/test_parallel_pub_isolated.py).
- [ ] Show that separate NPC conversations overlap. Resolve two requests to the same NPC
  in order while the other scenes and the city clock keep advancing.
- [ ] Exercise both outcomes for Torren. If the smith puts him out and he collides with an
  attacker, resolve the contact at its actual time. If he stays inside, let Nera respond
  without that intervention.
- [ ] Delay one homebrew lookup. Verify that a 15-second spell started elsewhere has no
  effect through second 14 and resolves once at second 15. Let the other three players act
  during casting and confirm that each browser shows the events its character perceives.
- [ ] Report wall-clock cast timing, action-to-screen latency, citation provenance, scope
  checks, and independently verified replay. Record observed laptop performance and any
  waits that affected play.
