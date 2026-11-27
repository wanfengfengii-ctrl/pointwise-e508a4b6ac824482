from dataclasses import asdict, dataclass
import sqlite3

from press.journal import sum_actual_sheets
from rounds.opening import read_round
from rounds.store import DomainError
from tickets.commitments import sum_pending_sheets
from transfer.lookup import list_dispatches, list_receipts


@dataclass(frozen=True)
class StationBalance:
    station: str
    initial_sheets: int
    received_sheets: int
    dispatched_sheets: int
    actual_sheets: int
    pending_sheets: int
    available_sheets: int

    def result(self) -> dict:
        return asdict(self)


def calculate_station_balance(db: sqlite3.Connection, round_id: str, schema: str = 'main') -> StationBalance:
    record = read_round(db, round_id, schema)
    if record is None:
        raise DomainError('NOT_FOUND', 'Round has not opened at this station')
    received = sum(entry.manifest.sheets for entry in list_receipts(db, round_id, schema))
    dispatched = sum(entry.manifest.sheets for entry in list_dispatches(db, round_id, schema))
    actual = sum_actual_sheets(db, round_id, schema)
    pending = sum_pending_sheets(db, round_id, schema)
    available = record.initial_sheets + received - dispatched - actual - pending
    return StationBalance(record.station, record.initial_sheets, received, dispatched, actual, pending, available)
