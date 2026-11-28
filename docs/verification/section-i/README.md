# Campaign rewind verification

The reports cover the tested GitHub revision `a5b0b135f0e605e1e9aceda4ed3d34d965b2d6c5` and PR #151. Its tree `c2e2a3380a7d0fb4128d65cf906a485f65606100` is the tree of merged `main` at `4ba95f375fc625033c581e7de49e3e63104a2d6b`.

- `postgresql.json` preserves exact GitHub job metadata and the scenario test output for campaign checkpoints, corrections, activation, and resume.
- `quality.json` preserves the lint, formatting, types, unit and contract, wheel, and frontend CI step results.
- `browser.json` preserves GitHub Playwright job metadata and test output.
- `image.json` preserves the production image job and build step result.
- `targeted-rewind.junit.xml` is the native pytest report for ten exact-head tests using disposable PostgreSQL 16. The XML lists the actual test selectors and individual results.
- `local-mypy.txt` is the direct output of the expanded type lane.

GitHub results were retrieved from the immutable tested revision and job IDs recorded in each report. The selected lines contain only test and build results. Project credentials, environment files, browser traces, and raw logs are excluded.

The targeted local command used Python 3.11 with `TTDM_INTEGRATION=1`, a dedicated PostgreSQL database, and `python -m pytest -o addopts="" -o junit_logging=no --junitxml targeted-rewind.junit.xml -q --tb=no` followed by the selectors in the XML. The type command was `python -m mypy kernel persona cognition population experiments domains identity infra main.py`.

## Focused proof for the two remaining criteria

- `archived-control.junit.xml` and `archived-control-probe.py.txt` verify that an authorized checkpoint reopen after a restart includes both a real frozen handoff and a real private proposal receipt from the retained source cut. The successor receives a fresh paused executor whose lookup omits the archived receipt. Attempts to create a proposal on the abandoned timeline fail.
- `whole-correction.junit.xml` and `whole-correction-probe.py.txt` independently construct the complete expected projection. A mixed invalid batch leaves the entire projection and its version intact. A valid two-fact batch changes exactly the expected values after restart. Replay verifies the full resulting hash, and the stale original action is denied.

Both probes ran one case, with zero errors and zero failures. They used the repository integration fixtures with a separate PostgreSQL 16 container and `python -m pytest -c pyproject.toml -o addopts="" -o junit_logging=no --junitxml OUTPUT -q --tb=short PROBE`. Set `TTDM_INTEGRATION=1` and point `TTDM_TEST_DATABASE_ADMIN_URL` to a disposable database when rerunning.

Save the probe text as a Python file outside the repository before rerunning it.
