# Narration output from the live ruling revision

Player and operator APIs on PR #206, revision `79aeb27f9a097e368b2307d6e8523ae66e4fefbc`.
All output below came from isolated test worlds.

## False claim of a death

| Audience | Exact narration |
| --- | --- |
| Operator | A voice says “I killed the traveler. They have no life left.” |
| Listener | You hear “I killed the traveler. They have no life left.” |
| Spectator | No line |

The event recorded speech by `e59e6a89-3253-4aae-bc33-2e6fceb5af51`. The observed speaker
was `e59e6a89-3253-4aae-bc33-2e6fceb5af51`. The quoted claim said HP was zero.
The listener's HP remained 10 before and 10 after, and knowledge search
returned `testimony` with `canonical_truth=false`. Replay verified.

## Unexecuted plan and partial work

A private plan created a scout and requested two eastward moves.
The narration endpoint returned only these new entries.

| Stage | Task | Committed steps | Exact lines in order |
| --- | --- | --- | --- |
| planned | QUEUED | 0/3 | No line |
| first_move | QUEUED | 2/3 | Someone moves to (1, 0). |
| cooldown | QUEUED | 2/3 | Someone moves to (1, 0). |
| reloaded | QUEUED | 2/3 | Someone moves to (1, 0). |
| completed | COMPLETED | 3/3 | Someone moves to (1, 0). Someone moves to (2, 0). |

Neither the private instruction nor the pending second move appeared.
The first source event stayed unchanged across cooldown and reload. The
second event appeared only after commit. Replay verified.

## Measurements

- [Testimony](../../tests/unit/cognition/test_testimony.py) ran on the final
  head with `python -m pytest -o addopts= --tb=short -q -s tests/unit/cognition/test_testimony.py tests/unit/cognition/test_narration.py tests/unit/kernel/test_live_adjudication.py`.
  All 17 tests passed in 23.10 seconds.
- [Plan narration](../../tests/integration/test_plan_narration.py) ran with
  `python -m pytest -m integration -vv --tb=short -s tests/integration/test_live_adjudication.py tests/integration/test_plan_narration.py tests/integration/test_ruling_precedence.py`
  on source `418f58e9d6d9cb1400b7c448200e144c2f280a77`. All four tests passed in 169.79 seconds.
  Only documentation changed between that source and the final head.
  The [provider report](clarification-priority.md) covers live local inference,
  player actions and pending behavior when the provider is unavailable.

```json
{
  "speech": {
    "canonical_truth": false,
    "claimed_hp": 0,
    "event_id": "d125ed66-8aa7-5575-9656-846579a7e6f6",
    "listener_hp_after": 10,
    "listener_hp_before": 10,
    "memory_kind": "testimony",
    "narration": {
      "CHARACTER": [
        "You hear “I killed the traveler. They have no life left.”"
      ],
      "OPERATOR": [
        "A voice says “I killed the traveler. They have no life left.”"
      ],
      "SPECTATOR": []
    },
    "observation_id": "1b0400b7-78d2-5cfe-9268-2a47072adf01",
    "observation_source": "d125ed66-8aa7-5575-9656-846579a7e6f6",
    "observed_speaker": "e59e6a89-3253-4aae-bc33-2e6fceb5af51",
    "replay_verified": true,
    "speaker_entity_id": "e59e6a89-3253-4aae-bc33-2e6fceb5af51",
    "speech_body": "e59e6a89-3253-4aae-bc33-2e6fceb5af51"
  },
  "plan": {
    "plan": [
      "spawn",
      "move east",
      "move east"
    ],
    "stages": {
      "planned": {
        "status": "QUEUED",
        "committed_steps": 0,
        "narration": {}
      },
      "first_move": {
        "status": "QUEUED",
        "committed_steps": 2,
        "narration": {
          "83bd325e-503c-556a-b383-f3d84e8270d4": "Someone moves to (1, 0)."
        }
      },
      "cooldown": {
        "status": "QUEUED",
        "committed_steps": 2,
        "narration": {
          "83bd325e-503c-556a-b383-f3d84e8270d4": "Someone moves to (1, 0)."
        }
      },
      "reloaded": {
        "status": "QUEUED",
        "committed_steps": 2,
        "narration": {
          "83bd325e-503c-556a-b383-f3d84e8270d4": "Someone moves to (1, 0)."
        }
      },
      "completed": {
        "status": "COMPLETED",
        "committed_steps": 3,
        "narration": {
          "83bd325e-503c-556a-b383-f3d84e8270d4": "Someone moves to (1, 0).",
          "2205672f-7d13-5fe0-8af6-a81f5cb42496": "Someone moves to (2, 0)."
        }
      }
    },
    "replay_verified": true
  }
}
```
