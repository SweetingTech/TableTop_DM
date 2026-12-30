"""A breath is a commit boundary. Never keep a proposed second half of a line."""

from __future__ import annotations

from dataclasses import dataclass

from kernel.lantern.conversation_memory import handles
from kernel.lantern.transport import Data


@dataclass
class Fragment:
    """Private cue for an unfinished thought, anchored in the speaker's own receipts."""

    spoken: str
    previous: str | None
    paused: bool = False
    considered: bool = False

    def context(self, view: Data) -> Data:
        lines = view["scene"].get("heard_speech", [])
        rows = handles(view, lines)
        keys = [row.get("occurrence") for row in rows]
        result: Data = dict(you_said=self.spoken, paused=self.paused, since_then=[])
        if not keys or not all(keys) or len(keys) != len(set(keys)):
            return result
        if self.previous and self.previous not in keys:
            return result
        start = keys.index(self.previous) + 1 if self.previous else 0
        own = [
            i
            for i in range(start, len(rows))
            if rows[i].get("own") is True and lines[i].get("text") == self.spoken
        ]
        if len(own) != 1:
            return result
        # Heard words and attribution come only from the matching private scene.
        # Do not reconstruct an audience using current position or any other seat.
        result["since_then"] = [
            dict(speaker=lines[i]["speaker"], text=lines[i]["text"])
            for i in range(own[0] + 1, len(rows))
            if rows[i].get("own") is False and rows[i].get("speaker")
        ][-6:]
        return result
