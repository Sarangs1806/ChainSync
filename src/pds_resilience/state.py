"""Planner state that changes while the app runs: saved scenarios and the stock ledger.

It lives in its own database so that the reference data stays read-only.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from .config import RUNTIME_DATABASE_PATH
from .network import Metric
from .scenario import ScenarioResult

_SCHEMA = """
CREATE TABLE IF NOT EXISTS saved_scenario (
    id                INTEGER PRIMARY KEY,
    saved_at          TEXT NOT NULL,
    name              TEXT NOT NULL,
    period            TEXT NOT NULL,
    closed_depots     TEXT NOT NULL,
    response          TEXT NOT NULL,
    moved_shops       INTEGER NOT NULL,
    direct_km         REAL NOT NULL,
    delivery_km       REAL NOT NULL,
    peak_utilisation  REAL NOT NULL,
    feasible          INTEGER NOT NULL CHECK (feasible IN (0, 1))
);
CREATE TABLE IF NOT EXISTS stock_sale (
    id           INTEGER PRIMARY KEY,
    recorded_at  TEXT NOT NULL,
    shop_id      TEXT NOT NULL,
    period       TEXT NOT NULL,
    quantity_kg  REAL NOT NULL CHECK (quantity_kg > 0)
);
CREATE INDEX IF NOT EXISTS idx_stock_sale ON stock_sale (shop_id, period);
"""


class StateStore:
    def __init__(self, path: Path = RUNTIME_DATABASE_PATH) -> None:
        self._path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.executescript(_SCHEMA)
            columns = {row[1] for row in connection.execute("PRAGMA table_info(saved_scenario)")}
            if "distance" not in columns:
                # Scenarios saved before road distance existed were measured by straight line.
                connection.execute(
                    "ALTER TABLE saved_scenario "
                    f"ADD COLUMN distance TEXT NOT NULL DEFAULT '{Metric.STRAIGHT.value}'"
                )

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self._path, timeout=10)
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def save_scenario(self, result: ScenarioResult) -> None:
        plan = result.plan
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO saved_scenario (saved_at, name, period, closed_depots, response, "
                "moved_shops, direct_km, delivery_km, peak_utilisation, feasible, distance) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    _now(),
                    result.name,
                    plan.period,
                    ", ".join(result.closed) or "None",
                    result.response.value,
                    result.moved,
                    plan.direct_km,
                    plan.delivery_km,
                    plan.peak_utilisation,
                    int(plan.feasible),
                    plan.network.metric.value,
                ),
            )

    def saved_scenarios(self) -> pd.DataFrame:
        with self._connect() as connection:
            return pd.read_sql_query("SELECT * FROM saved_scenario ORDER BY id DESC", connection)

    def delete_scenarios(self, ids: list[int]) -> None:
        with self._connect() as connection:
            connection.executemany(
                "DELETE FROM saved_scenario WHERE id = ?", [(int(i),) for i in ids]
            )

    def sales(self, shop_id: str, period: str) -> pd.DataFrame:
        with self._connect() as connection:
            return pd.read_sql_query(
                "SELECT id, recorded_at, quantity_kg FROM stock_sale "
                "WHERE shop_id = ? AND period = ? ORDER BY id DESC",
                connection,
                params=(shop_id, period),
            )

    def record_sale(
        self, shop_id: str, period: str, quantity_kg: float, opening_kg: float
    ) -> float:
        """Record a sale and return the closing balance. Overselling is refused."""
        if quantity_kg <= 0:
            raise ValueError("Enter a quantity above zero.")
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            sold = connection.execute(
                "SELECT COALESCE(SUM(quantity_kg), 0) FROM stock_sale "
                "WHERE shop_id = ? AND period = ?",
                (shop_id, period),
            ).fetchone()[0]
            balance = opening_kg - sold - quantity_kg
            if balance < -1e-9:
                raise ValueError(f"Only {opening_kg - sold:,.0f} kg is left in stock.")
            connection.execute(
                "INSERT INTO stock_sale (recorded_at, shop_id, period, quantity_kg) "
                "VALUES (?, ?, ?, ?)",
                (_now(), shop_id, period, quantity_kg),
            )
        return balance

    def undo_last_sale(self, shop_id: str, period: str) -> None:
        with self._connect() as connection:
            connection.execute(
                "DELETE FROM stock_sale WHERE id = (SELECT MAX(id) FROM stock_sale "
                "WHERE shop_id = ? AND period = ?)",
                (shop_id, period),
            )


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
