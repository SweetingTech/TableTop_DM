"""Per-seat attention derived solely from masked observations and confirmed outcomes."""

from __future__ import annotations

from kernel.lantern.game import CAST
from kernel.lantern.recall import addressed
from kernel.lantern.transport import Data


def handles(view: Data, lines: list[Data]) -> list[Data]:
    """The prompt may contain only a suffix of the transport window."""
    rows = view.get("hearing_window", [])
    heard = view.get("scene", {}).get("heard_speech", [])
    if not lines or len(rows) != len(heard) or heard[-len(lines) :] != lines:
        return []
    return rows[-len(lines) :]


def questions(view: Data, ctx: Data) -> list[Data]:
    refs = handles(view, ctx["heard"])
    traveller = ctx.get("job", {}).get("traveller")
    found = []
    for i, line in enumerate(ctx["heard"]):
        if (
            line.get("speaker") not in CAST
            or line["speaker"] == ctx["name"]
            or "?" not in line["text"]
            or not addressed(line["text"], ctx["name"], traveller)
        ):
            continue
        row = dict(speaker=line["speaker"], text=line["text"])
        if refs:
            ref = refs[i]
            if ref["own"] or not ref.get("speaker"):
                continue
            row.update(occurrence=ref["occurrence"], source=ref["speaker"])
        found.append(row)
    return found


def pending_question(view: Data, ctx: Data, seat: Data, company: list[str]) -> Data | None:
    """Suspend across separation only if the same individual can be recognized again."""
    replies = [
        q
        for q in seat.get("pending_replies", [])
        if (q.get("source") or q["speaker"] in company)
        and addressed(q["text"], ctx["name"], ctx["job"].get("traveller"))
    ]
    heard = questions(view, ctx)
    seat.pop("focused_occurrence", None)
    for q in heard:
        if q.get("occurrence") in seat.get("settled_occurrences", ()):
            continue
        if q in seat.get("seen_questions", []) or q in replies:
            continue
        if (
            not q.get("source")
            and "seen_questions" not in seat
            and q["text"] == seat.get("last_question")
        ):
            continue
        if q.get("source") or q["speaker"] in company:
            replies.append(q)
    seat["seen_questions"] = heard
    # Only the working set is bounded. The underlying observed ledger is unchanged.
    seat["pending_replies"] = replies[-32:]
    people = view.get("scene", {}).get("surroundings", [])
    refs = view.get("speech_references", {})
    for q in seat["pending_replies"]:
        speaker = q["speaker"]
        if company.count(speaker) != 1:
            continue
        if q.get("source"):
            sources = [refs.get(row["reference"]) for row in people if row.get("name") == speaker]
            if sources != [q["source"]]:
                continue
            seat["focused_occurrence"] = q["occurrence"]
        return q
    return None


def settle_question(seat: Data, ctx: Data) -> None:
    """A deliberate pass or an accepted reply settles only the question actually offered."""
    selected = seat.get("focused_occurrence")
    for i, q in enumerate(seat.get("pending_replies", [])):
        if q.get("occurrence") != selected:
            continue
        if q["speaker"] == ctx.get("asked_by") and q["text"] == ctx.get("question_for_you"):
            seat["pending_replies"].pop(i)
            if selected:
                seat["settled_occurrences"] = [*seat.get("settled_occurrences", []), selected][-32:]
                seat.pop("focused_occurrence", None)
            return
