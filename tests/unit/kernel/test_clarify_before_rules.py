"""A matching chapter cannot fill in a missing decision for the player."""

import json
import os
from uuid import UUID, uuid4

import pytest

from cognition.openai_compatible import OpenAICompatibleOperator
from domains.tabletop.campaign.operator.adjudication import INSTRUCTIONS
from domains.tabletop.checks import QUESTIONS, RulingSource, latest
from kernel.reference_library import Citation, ReferenceHit
from tests.unit.kernel.test_general_checks import propose
from tests.unit.kernel.test_live_adjudication import Judge
from tests.unit.kernel.test_live_adjudication import table as table

pytestmark = pytest.mark.unit


class Book:
    def __init__(self):
        self.hit = ReferenceHit(
            citation=Citation(
                document_id=uuid4(),
                section="DM_BOOKS",
                title="Guild rules",
                edition="Homebrew",
                source_hash="a" * 64,
                page=7,
                printed_page=None,
                ordinal=0,
                content_hash="b" * 64,
                source_url="local",
            ),
            excerpt="Examining a wax seal by candlelight requires a wisdom check at difficulty 12.",
        )

    def search(self, world, actor, query):
        return (self.hit,)


CASES = [
    ("I have not decided what I am trying to learn", "Examine a wax seal by candlelight", "GOAL"),
    ("Detect a forged wax seal", "I have not decided how to do it", "METHOD"),
    (
        "Detect a forgery",
        "Examine one of two wax seals by candlelight. Which one should I pick?",
        "TARGET",
    ),
    (
        "Detect a forgery",
        "Examine the wax seal by candlelight. I have not decided what to risk.",
        "STAKES",
    ),
    ("Detect a forgery in this wax seal", "Examine the wax seal by candlelight", None),
]


def exercise(table, provider):
    game, worker, sim, world, personal = table
    _, admin, _, card, _, run, _, base = game
    worker.library = Book()
    observed = []
    for index, (goal, method, question) in enumerate(CASES):
        if provider is None:
            answer = (
                dict(mode="CLARIFY", question=question)
                if question
                else dict(mode="CHECK", ability="wisdom", difficulty=12)
            )
            judge = Judge(answer)
        else:
            judge = provider
        propose(game, goal, method, key=f"book-{index}", ask_dm=True)
        result = worker.visit(sim, world, judge)
        assert result == 1, (question, personal()["outcome"])
        row = latest(sim.states.get(UUID(base["branch_id"])), UUID(run), UUID(card["entity_id"]))
        view = personal()
        assert row.source.prompt_version == "adjudicate-2"
        assert row.source.references[0].page == 7
        assert "references" not in view
        observed.append(
            dict(
                goal=goal,
                method=method,
                answer=row.question,
                outcome=row.outcome,
                rolled=row.roll is not None,
                threshold=row.threshold,
                ability=row.roll.ability if row.roll else None,
                prompt=row.source.prompt_version,
                page=row.source.references[0].page,
            )
        )
        if question:
            assert row.question == question and row.outcome == "CLARIFY", observed[-1]
            assert view["message"] == QUESTIONS[question] and row.roll is view["roll"] is None
        else:
            assert row.roll and row.roll.ability == "wisdom" and row.threshold == 12, observed[-1]
    legacy = row.source.model_dump()
    legacy["prompt_version"] = "adjudicate-1"
    assert RulingSource.model_validate(legacy).prompt_version == "adjudicate-1"
    replay = admin.get(f"/api/v2/branches/{base['branch_id']}/replay").get_json()
    assert replay["verified"]
    print(
        "TTDM_RESULT "
        + json.dumps(
            dict(
                model=judge.model_version,
                reference=worker.library.hit.excerpt,
                decisions=observed,
                replay_verified=replay["verified"],
            )
        )
    )


def test_ask_precedes_applying_a_book_rule(table):
    assert INSTRUCTIONS.index('"mode":"CLARIFY"') < INSTRUCTIONS.index("return CHECK")
    exercise(table, None)


@pytest.mark.skipif(not os.getenv("TTDM_TEST_OLLAMA_MODEL"), reason="Opt in to local inference")
def test_real_local_rulings_with_same_reference(table):
    exercise(
        table,
        OpenAICompatibleOperator(
            base_url="http://127.0.0.1:11434/v1",
            model_version=os.environ["TTDM_TEST_OLLAMA_MODEL"],
            runtime_kind="LOCAL_LLM",
            timeout=30,
            token_parameter="max_tokens",
        ),
    )
