# Six-player activity baseline

The [counts and input hashes](activity-74.json) separate two experiments. No canonical
player turns were taken. The temporary database started with zero worlds, used
the same six cards and original model assignments, and was stopped after the run.

## Proposals on f5cd0f0

Each probe produced 36 valid proposals without retries. Trials 1 and 2 used
three seeds (1701–1703) and two observations per seat. The second observation
included the other proposed lines in a fixed order. In the inn, 33 choices
included speech. On the road, 22 were speech alone and 9 of 14 moves included
speech. These counts cannot establish who actually heard a line.

Probe 5 rotated the six models across the six cards with one matched seed.
Probe 6 varied a temporary communication style with Tencent held fixed.
Neither diagnostic changed a saved card. The proposal log stays local.

## Reproducible controls

Run `uv run python -m experiments.activity_lab` from the repository root.
The lab rotates the six seats through three pairings, checks snapshot isolation
and evaluates possible actions without asking a model to select one.
The input lines are test stimuli. No real player choices are scripted.

All 18 idle menus allowed replies and none of the 18 busy menus did.
A named aside between others preserved all 18 steps and replies.
An ordinary background remark invalidated all of them. Warnings
and unexplained changes also required reconsideration, as intended.
