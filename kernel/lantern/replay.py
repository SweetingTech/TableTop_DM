"""Private, rebuildable Last Lantern index. Never authoritative for play or completion."""

from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from kernel.lantern.game import CAST, SITES
from kernel.lantern.records import Scene
from kernel.lantern.transport import Data, HostError

RECENT = 12
PAGE = 48
SPEECH = "tabletop.dialogue.speak"
MOVE = "tabletop.spatial.move"


def terms(query: str) -> list[str]:
    # User/model text is never interpreted as SQL, a regex or an FTS expression.
    return list(dict.fromkeys(re.findall(r"[^\W_]{1,64}", query.casefold())))


def summarize(rows: list[Data]) -> Data:
    """Extract evidence, including the difference between a claim and a committed move."""
    activity = Counter(r["kind"] for r in rows)
    highlights = []
    for row in rows:
        if row["kind"] == MOVE and " · " not in row["text"]:
            continue
        text = row["text"]
        if row["kind"] == SPEECH:
            text = "said “" + (text[:95] + "…" if len(text) > 95 else text) + "”"
        highlights.append(f"#{row['id']} {row['name']} {text}")
    return dict(
        first=rows[0]["id"],
        last=rows[-1]["id"],
        phase=rows[-1]["phase"],
        counts=f"{activity[MOVE]} steps · {activity[SPEECH]} spoken lines · "
        f"{len(rows) - activity[MOVE] - activity[SPEECH]} other actions",
        highlights=highlights[-4:],
    )


class Ledger:
    def __init__(self, host: Path, table: str):
        if not re.fullmatch("[a-f0-9]{32}", table):
            raise HostError("Invalid table.")
        self.file = host.with_name(f"{host.stem}-{table}.sqlite3")
        self.table = table

    @contextmanager
    def connect(self, *, create: bool = False) -> Iterator[sqlite3.Connection]:
        if self.file.is_symlink() or not (create or self.file.is_file()):
            raise HostError("Transcript unavailable for this table.")
        try:
            if create and not self.file.exists():
                self.file.touch(mode=0o600)
            db = sqlite3.connect(self.file, timeout=3)
            try:
                with db:
                    if create:
                        db.execute("PRAGMA journal_mode=WAL")
                        db.executescript("""
                            CREATE TABLE IF NOT EXISTS setup (opening TEXT, sites TEXT);
                            CREATE TABLE IF NOT EXISTS history (
                              n INTEGER PRIMARY KEY, seq INTEGER UNIQUE, frame TEXT NOT NULL);
                            CREATE TABLE IF NOT EXISTS notes (
                              n INTEGER PRIMARY KEY, note TEXT NOT NULL);
                            CREATE VIRTUAL TABLE IF NOT EXISTS words USING fts5(name, text);
                            CREATE TABLE IF NOT EXISTS heard (
                              listener TEXT, n INTEGER, PRIMARY KEY(listener,n));
                        """)
                    yield db
            finally:
                db.close()
        except sqlite3.Error:
            raise HostError("Check the private transcript index and available space.") from None

    def capture(self, s: Data, scene: Scene) -> None:
        """Append only new receipts. A crash between SQLite and host save is safe to retry."""
        if self.table != s["id"]:
            raise HostError("Transcript belongs to another table.")
        init = not self.file.exists() or not s.get("indexed")
        with self.connect(create=init) as db:
            latest = db.execute(
                "SELECT n,seq,frame FROM history ORDER BY n DESC LIMIT 1"
            ).fetchone()
            if latest:
                n, seq, frame = latest
                roster = json.loads(frame)["roster"]
            else:
                n = seq = 0
                first = db.execute("SELECT opening FROM setup").fetchone()
                if first:
                    roster = json.loads(first[0])
                else:
                    roster = scene.roster()
                    # The recipe pins each spawn. This also handles pre-index saved games.
                    for hero in roster:
                        if hero["name"] in CAST:
                            hero["x"], hero["y"] = CAST[hero["name"]][-1]
                        for record in scene.records:
                            if (
                                record.attack
                                and record.attack.target_id == scene.players[hero["name"]].entity
                            ):
                                hero["hp"] = record.attack.hp_before
                                break
                    db.execute(
                        "INSERT INTO setup VALUES (?,?)", (json.dumps(roster), json.dumps(SITES))
                    )
            if n < s.get("entries", 0) and scene.previous:
                raise HostError("Rebuild the transcript from the original game before resuming.")
            fresh = [line for line in scene.lines if line["id"] > seq]
            for line in fresh:
                n += 1
                seq = line["id"]
                for hero in roster:
                    if line.get("position") and hero["name"] == line["name"]:
                        hero.update(line["position"])
                    if line.get("target") == hero["name"]:
                        hero["hp"] = line["hp"]
                if line is fresh[-1]:
                    roster = scene.roster()
                event = {**line, "n": n, "phase": s["phase"], "roster": roster}
                if line["kind"] == SPEECH:
                    event["heardBy"] = sorted(scene.witnesses.get(seq, set()) - {line["name"]})
                db.execute("INSERT INTO history VALUES (?,?,?)", (n, seq, json.dumps(event)))
                db.execute(
                    "INSERT INTO words(rowid,name,text) VALUES(?,?,?)",
                    (n, line["name"], line["text"]),
                )
                audience = scene.witnesses.get(seq, set()) if line["kind"] == SPEECH else set()
                # The only physical records a character can look up are their own moves.
                if line["kind"] in {SPEECH, MOVE}:
                    for listener in audience | {line["name"]}:
                        db.execute("INSERT INTO heard VALUES (?,?)", (listener, n))
                if n % RECENT == 0:
                    block = [
                        json.loads(r[0])
                        for r in db.execute(
                            "SELECT frame FROM history WHERE n>? AND n<=? ORDER BY n",
                            (n - RECENT, n),
                        )
                    ]
                    db.execute("INSERT INTO notes VALUES (?,?)", (n, json.dumps(summarize(block))))
            cutoff = max(0, n - RECENT)
            notes = [
                json.loads(r[0])
                for r in db.execute(
                    "SELECT note FROM notes WHERE n<=? ORDER BY n DESC LIMIT 3", (cutoff,)
                )
            ]
            # Include the entire partial block between the last summary and today.
            recent = n % RECENT + RECENT if cutoff else n
            s.update(indexed=True, entries=n, through=seq, memory=dict(notes=notes, recent=recent))

    def heard_lead(self, listener: str, since: int, place: str) -> str | None:
        """Recall a lead beyond the rolling window, never a speaker ID or proof."""
        with self.connect() as db:
            rows = db.execute(
                """SELECT h.frame FROM heard a JOIN history h ON h.n=a.n
                   WHERE a.listener=? AND h.seq>=? AND instr(lower(h.frame),?)>0
                   ORDER BY a.n DESC""",
                (listener, since, place.lower()),
            )
            for (frame,) in rows:
                line = json.loads(frame)
                words = line["text"]
                if (
                    line["kind"] == SPEECH
                    and line["name"] != listener
                    and place.casefold() in words.casefold()
                    and "?" not in words
                ):
                    return str(words)
        return None

    def memories(self, listener: str, query: str, *, since: int | None = None) -> list[Data]:
        """A rolling personal recap and relevant originals. Never expose host summaries."""
        if since is not None:
            # An active assignment supplies its own working notes. Do not mix
            # in a generic rolling recap from a different conversation or session.
            return [
                dict(name=m["name"], text=m["text"])
                for m in self.recall(listener, query, since=since)
            ]
        with self.connect() as db:
            rows = db.execute(
                """SELECT h.frame FROM heard a JOIN history h ON h.n=a.n
                   WHERE a.listener=? AND a.n <= (SELECT max(n) FROM history) - ?
                   ORDER BY a.n DESC LIMIT ?""",
                (listener, RECENT, RECENT),
            ).fetchall()
        matches = self.recall(listener, query)
        if not rows:
            return matches
        # No internal phases, IDs, locations of others or knowledge of the simulation.
        block = [json.loads(r[0]) for r in reversed(rows)]
        places = [
            r["text"].split(" · ")[-1] for r in block if r["kind"] == MOVE and " · " in r["text"]
        ]
        # Direct hearing grants the words. It does not identify a voice.
        heard = [
            dict(name=listener if r["name"] == listener else "Unknown", said=r["text"][:100])
            for r in block
            if r["kind"] == SPEECH
        ]
        return [
            dict(visited=places[-3:], recalled_speech=heard[-2:]),
            *[dict(name=m["name"], text=m["text"]) for m in matches],
        ]

    def recall(self, listener: str, query: str, *, since: int = 0) -> list[Data]:
        """Search older personally heard words or visited places, with receipt references."""
        tokens = [
            t
            for t in terms(query)
            if len(t) > 3
            and t
            not in {
                "that",
                "your",
                "with",
                "have",
                "this",
                "what",
                "heard",
                "they",
                "from",
                "name",
                "text",
                "here",
                "their",
                "about",
                "into",
                "would",
                "goal",
                "some",
                "want",
                "were",
                "will",
                "there",
            }
        ][:24]
        if not tokens:
            return []
        with self.connect() as db:
            matches = db.execute(
                """
                SELECT h.seq, w.name, w.text FROM words w
                JOIN heard a ON a.n=w.rowid JOIN history h ON h.n=a.n
                WHERE words MATCH ? AND a.listener=? AND h.seq>=?
                AND h.n <= (SELECT max(n) FROM history) - ?
                ORDER BY rank, h.n DESC LIMIT 3
            """,
                (
                    "text : (" + " OR ".join(f'"{token}"' for token in tokens) + ")",
                    listener,
                    since,
                    RECENT,
                ),
            )
            return [
                dict(id=i, name=listener if name == listener else "Unknown", text=text[:220])
                for i, name, text in matches
            ]

    def page(self, position: int) -> Data:
        with self.connect() as db:
            setup = db.execute("SELECT opening,sites FROM setup").fetchone()
            if not setup:
                raise HostError("Waiting for the first roster.")
            opening, sites = setup
            total = db.execute("SELECT coalesce(max(n),0) FROM history").fetchone()[0]
            if not 0 <= position <= total:
                raise HostError("Invalid replay position.")
            events = [
                json.loads(row[0])
                for row in db.execute(
                    "SELECT frame FROM history WHERE n BETWEEN ? AND ? ORDER BY n LIMIT ?",
                    (max(position - 24, 1), total, PAGE),
                )
            ]
            return dict(
                id=self.table,
                opening=json.loads(opening),
                sites=json.loads(sites),
                total=total,
                events=events,
            )

    def search(self, query: str, before: int) -> Data:
        if len(query) > 160 or not 0 <= before < 2**63:
            raise HostError("Invalid search.")
        tokens = terms(query)
        if query.strip() and not tokens:
            return dict(items=[], more=False)
        sql = "SELECT frame FROM history WHERE n<?"
        args: list[object] = [before or 2**63 - 1]
        if tokens:
            sql += " AND n IN (SELECT rowid FROM words WHERE words MATCH ?)"
            args.append(" AND ".join(f'"{t}"*' for t in tokens))
        with self.connect() as db:
            rows = db.execute(sql + " ORDER BY n DESC LIMIT ?", (*args, PAGE + 1)).fetchall()
            items = [json.loads(r[0]) for r in rows[:PAGE]]
            for item in items:
                del item["roster"]
            return dict(items=items, more=len(rows) > PAGE)
