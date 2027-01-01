"""Host-local spend reservations shared by concurrent, isolated lab processes."""

from __future__ import annotations

import json
import math
import sqlite3
from contextlib import closing
from pathlib import Path

from experiments.guild_cast import Data, Fault


class Budget:
    """Only amounts and per-call accounting IDs cross tables. Unknown charges stay reserved."""

    def __init__(self, path: Path, dollars: float, prices: dict[str, Data]):
        if not math.isfinite(dollars) or dollars <= 0:
            raise ValueError("positive budget required")
        self.path = path
        self.limit = math.floor(dollars * 1_000_000)
        self.prices = prices
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS spend(id TEXT PRIMARY KEY, amount INTEGER)")
            db.execute("INSERT OR IGNORE INTO spend VALUES('ceiling',?)", (-self.limit,))
            if (
                db.execute("SELECT amount FROM spend WHERE id='ceiling'").fetchone()[0]
                != -self.limit
            ):
                raise ValueError("lab budget mismatch")

    def reserve(self, call: str, model: str, system: str, data: Data, limit: int) -> bool:
        # Use UTF-8 bytes rather than a typical tokens/word ratio. Include framing,
        # all possible completion tokens, a margin and any per-request charge.
        size = len(system.encode()) + len(json.dumps(data, ensure_ascii=False).encode()) + 1024
        try:
            price = self.prices[model]
            rates = [
                float(price["prompt"]),
                float(price["completion"]),
                float(price.get("request", 0)),
            ]
        except (KeyError, ValueError, TypeError, OverflowError):
            raise Fault("missing pricing") from None
        if any(v < 0 or not math.isfinite(v) for v in rates):
            raise Fault("invalid pricing")
        reserve = math.ceil(1_250_000 * (size * rates[0] + limit * rates[1] + rates[2]))
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT sum(amount) FROM spend").fetchone()[0] + reserve > 0:
                return False
            db.execute("INSERT INTO spend VALUES(?,?)", (call, reserve))
            return True

    def settle(self, call: str, cost: float | None) -> None:
        if cost is not None and math.isfinite(cost) and cost >= 0:
            with closing(sqlite3.connect(self.path)) as db, db:
                db.execute(
                    "UPDATE spend SET amount=? WHERE id=? AND id!='ceiling'",
                    (math.ceil(cost * 1_000_000), call),
                )
