"""Checks an AI's reading of a purchase order before it reaches the ERP.

The check can only make the model's answer stricter. It never turns a doubt into a yes.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import StrEnum
from statistics import median

PIECE_UNITS = {"", "pc", "pcs", "stk"}
PACK_UNITS = {"pk", "pack", "packs", "box", "boxes"}


class Verdict(StrEnum):
    OK = "OK"
    REVIEW = "REVIEW"


class Booking(StrEnum):
    BOOKED = "BOOKED"
    HELD = "HELD"  # a person has to look at the lines first
    DUPLICATE = "DUPLICATE"  # the same order came in before
    CONFLICT = "CONFLICT"  # the same order number, but different lines


@dataclass(frozen=True)
class Item:
    sku: str
    name: str
    pack_size: int | None = None


@dataclass(frozen=True)
class Row:
    """One line exactly as the customer wrote it."""

    line: int
    qty: str
    text: str


@dataclass(frozen=True)
class Order:
    customer: str
    reference: str
    rows: tuple[Row, ...]


@dataclass(frozen=True)
class Finding:
    line: int
    verdict: Verdict
    why: str
    sku: str | None = None
    pieces: int | None = None


@dataclass(frozen=True)
class Result:
    findings: tuple[Finding, ...]
    problems: tuple[str, ...]  # about the order as a whole

    @property
    def ready(self) -> bool:
        return bool(self.findings) and not self.problems and all(f.verdict is Verdict.OK for f in self.findings)


class Unclear(Exception):
    """The document does not settle the question, so a person has to."""


def read_quantity(text: str) -> tuple[int, str]:
    clean = text.strip().lower()
    if re.fullmatch(r"\d{1,3}([.,]\d{3})+(\s*[a-z]+\.?)?", clean):
        raise Unclear(f"'{text}' is thousands in one country and a decimal in another")
    match = re.fullmatch(r"([0-9]+)\s*([a-z]*)\.?", clean)
    if not match or int(match[1]) == 0:
        raise Unclear(f"cannot read the quantity '{text}'")
    return int(match[1]), match[2]


def to_pieces(text: str, item: Item) -> int:
    """The quantity comes from the document and the pack size from the item master, never from the model."""
    number, unit = read_quantity(text)
    if unit in PIECE_UNITS:
        return number
    if unit not in PACK_UNITS:
        raise Unclear(f"unknown unit '{unit}'")
    if not item.pack_size:
        raise Unclear(f"the item master has no pack size for {item.sku}")
    return number * item.pack_size


def check_line(row: Row, answers: list[dict], items: dict[str, Item], history: dict[str, list[int]], factor: int) -> Finding:
    if not answers:
        return Finding(row.line, Verdict.REVIEW, "the model skipped this line")
    if len(answers) > 1:
        return Finding(row.line, Verdict.REVIEW, "the model gave two answers for this line")
    answer = answers[0]
    item = items.get(answer.get("sku"))
    if item is None:
        return Finding(row.line, Verdict.REVIEW, f"{answer.get('sku')} is not in the item master")
    try:
        pieces = to_pieces(row.qty, item)
    except Unclear as unclear:
        return Finding(row.line, Verdict.REVIEW, str(unclear), item.sku)

    def review(why: str) -> Finding:
        return Finding(row.line, Verdict.REVIEW, why, item.sku, pieces)

    if answer.get("pieces") != pieces:
        return review(f"the model says {answer.get('pieces')} pieces, the document says {pieces}")
    if answer.get("confidence") != "high":
        return review(f"the model is not sure about the item ({answer.get('confidence')})")
    past = history.get(item.sku) or []
    if not past:
        return review("this customer has never ordered this item")
    usual = median(past)
    if pieces >= usual * factor or pieces * factor <= usual:
        return review(f"{pieces} pieces, usually {usual:g}")
    return Finding(row.line, Verdict.OK, f"{pieces} pieces, usually {usual:g}", item.sku, pieces)


def check_order(
    order: Order, answers: list[dict], items: dict[str, Item], history: dict[str, list[int]], factor: int = 3
) -> Result:
    if factor < 2:
        raise ValueError("factor must be 2 or more")
    lines = [row.line for row in order.rows]
    problems = []
    if not lines:
        problems.append("no order lines were read")
    if len(set(lines)) != len(lines):
        problems.append("the document has two lines with the same number")
    if invented := sorted({str(a.get("line")) for a in answers if a.get("line") not in lines}):
        problems.append(f"the model invented line {', '.join(invented)}")
    findings = tuple(
        check_line(row, [a for a in answers if a.get("line") == row.line], items, history, factor) for row in order.rows
    )
    return Result(findings, tuple(problems))


def fingerprint(order: Order) -> str:
    """Of what the customer wrote, so a different reading by the model does not hide a duplicate."""
    rows = sorted([row.line, " ".join(row.qty.split()), " ".join(row.text.split())] for row in order.rows)
    return hashlib.sha256(json.dumps(rows, ensure_ascii=False).encode()).hexdigest()


class OrderBook:
    """One customer order number becomes one ERP order, however often the mail arrives."""

    def __init__(self, path: str = "orders.db"):
        self.db = sqlite3.connect(path, isolation_level=None, timeout=30)
        self.db.execute(
            """CREATE TABLE IF NOT EXISTS orders(
                customer TEXT, reference TEXT, fingerprint TEXT NOT NULL, lines TEXT NOT NULL,
                approved_by TEXT, booked_at TEXT NOT NULL, PRIMARY KEY(customer, reference))"""
        )

    def book(self, order: Order, result: Result, approved_by: str | None = None) -> Booking:
        """approved_by lets a person accept doubtful lines. It does not let anyone book the same order twice."""
        customer, reference = (" ".join(x.split()).casefold() for x in (order.customer, order.reference))
        if not customer or not reference:
            return Booking.HELD
        mark = fingerprint(order)
        old = self.db.execute(
            "SELECT fingerprint FROM orders WHERE customer=? AND reference=?", (customer, reference)
        ).fetchone()
        if old is None:
            if [f.line for f in result.findings] != [r.line for r in order.rows]:
                raise ValueError("this result belongs to another order")
            person = (approved_by or "").strip()
            complete = bool(result.findings) and all(f.sku and f.pieces for f in result.findings)
            if not result.ready and not (person and complete and not result.problems):
                return Booking.HELD
            lines = json.dumps([[f.line, f.sku, f.pieces] for f in result.findings])
            done = self.db.execute(
                "INSERT OR IGNORE INTO orders VALUES(?,?,?,?,?,?)",
                (customer, reference, mark, lines, person or None, datetime.now(timezone.utc).isoformat()),
            )
            if done.rowcount == 1:
                return Booking.BOOKED
            old = self.db.execute(
                "SELECT fingerprint FROM orders WHERE customer=? AND reference=?", (customer, reference)
            ).fetchone()
        return Booking.DUPLICATE if old[0] == mark else Booking.CONFLICT

    def count(self) -> int:
        return self.db.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
