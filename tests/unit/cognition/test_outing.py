from dataclasses import replace
from uuid import uuid4

import pytest

from cognition.outing import Outing, Record, Site, Traveller, plan_encounter

pytestmark = pytest.mark.unit
HOME = Site("harbor", 0, 0)
GATE = Site("harbor", 5, 0)
MOVE = "tabletop.spatial.move"


def test_challenge_scales_to_current_group_and_requires_witness():
    a, b, npc = (Traveller(uuid4(), name, GATE, hp) for name, hp in (("A", 10), ("B", 7), ("C", 5)))
    party = frozenset({a.entity, b.entity})

    def choose(*players, seen=party, parties=(party,), limit=6, strikes=1):
        return plan_encounter(
            players,
            (npc,),
            visible={npc.entity: seen},
            parties=parties,
            safe_site=HOME,
            damage_limits={npc.entity: limit},
            strikes_left=strikes,
        )

    assert choose(a) is None
    assert choose(a, b, seen={a.entity}) is None
    assert choose(a, replace(b, position=HOME)) is None
    assert choose(a, replace(b, position=replace(GATE, z=2))) is None
    assert choose(a, replace(b, ready=False)) is None
    assert choose(a, b).target == a.entity
    assert choose(b, a) == choose(a, b)
    assert choose(a, b).may_attack
    assert not choose(a, b, strikes=0).may_attack
    assert not choose(a, b, limit=10).may_attack
    assert not choose(a, b, parties=()).may_attack


def test_session_requires_each_actual_arrival_after_the_encounter():
    a, b = (Traveller(uuid4(), name, HOME, 9) for name in ("A", "B"))
    outing = Outing(uuid4(), uuid4(), 100, (a.entity, b.entity), HOME, "The Inn")
    one, two = Record(110, a.entity, MOVE, HOME), Record(111, b.entity, MOVE, HOME)

    def review(*events, people=(a, b), branch=outing.branch, resolution="settled"):
        return outing.review(
            branch=branch,
            run=outing.run,
            resolved_at=105,
            resolution=resolution,
            players=people,
            records=events,
        )

    public, private = review(one, two)
    assert "The Inn" in public and "HP" not in public and "#111" in private
    assert review(one, two) == (public, private)
    for invalid in (
        (),
        (one,),
        (one, one),
        (one, replace(two, command="tabletop.dialogue.speak")),
        (replace(one, sequence=104), two),
        (one, replace(two, position=replace(HOME, z=1))),
        (one, two, replace(one, sequence=112, position=GATE)),
    ):
        with pytest.raises(ValueError):
            review(*invalid)
    with pytest.raises(ValueError):
        review(one, two, people=(a, replace(b, position=GATE)))
    with pytest.raises(ValueError):
        review(one, two, people=(a, a))
    with pytest.raises(ValueError):
        review(one, two, branch=uuid4())
    with pytest.raises(ValueError):
        review(one, two, resolution="exchange")
