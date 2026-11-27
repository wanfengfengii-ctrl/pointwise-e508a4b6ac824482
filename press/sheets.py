from dataclasses import dataclass
import sqlite3

from press.journal import last_sheet_number


@dataclass(frozen=True)
class SheetRange:
    first: int
    last: int


def allocate_sheet_range(db: sqlite3.Connection, round_id: str, sheets: int) -> SheetRange:
    prior_end = last_sheet_number(db, round_id)
    return SheetRange(prior_end + 1, prior_end + sheets)
