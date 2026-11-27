from dataclasses import dataclass
import sqlite3

from rounds.store import DomainError, StationStore, integer, write_transaction


@dataclass(frozen=True)
class RoundRecord:
    round_id: str
    station: str
    initial_sheets: int
    sealed: bool

    def registration(self) -> dict:
        return {'round_id': self.round_id, 'station': self.station, 'initial_sheets': self.initial_sheets}


def initialize_round_schema(db: sqlite3.Connection) -> None:
    db.execute('''
        CREATE TABLE IF NOT EXISTS rounds (
            round_id TEXT PRIMARY KEY,
            station TEXT NOT NULL CHECK (station IN ('A', 'B')),
            initial_sheets TEXT NOT NULL,
            sealed INTEGER NOT NULL DEFAULT 0 CHECK (sealed IN (0, 1))
        )
    ''')


def read_round(db: sqlite3.Connection, round_id: str, schema: str = 'main') -> RoundRecord | None:
    row = db.execute(f'SELECT * FROM {schema}.rounds WHERE round_id = ?', (round_id,)).fetchone()
    if row is None:
        return None
    return RoundRecord(row['round_id'], row['station'], int(row['initial_sheets']), bool(row['sealed']))


def require_open_round(db: sqlite3.Connection, round_id: str) -> RoundRecord:
    record = read_round(db, round_id)
    if record is None:
        raise DomainError('NOT_FOUND', 'Round has not opened at this station')
    if record.sealed:
        raise DomainError('SEALED', 'Round is sealed')
    return record


def open_round(store: StationStore, round_id: str, initial_sheets: int) -> dict:
    initial_sheets = integer(initial_sheets, 'initial_sheets')
    with write_transaction(store) as db:
        existing = read_round(db, round_id)
        if existing is not None:
            if existing.initial_sheets != initial_sheets:
                raise DomainError('CONFLICT', 'Round was opened with a different initial sheet count')
            return existing.registration()
        db.execute('INSERT INTO rounds (round_id, station, initial_sheets) VALUES (?, ?, ?)', (
            round_id, store.station, str(initial_sheets),
        ))
        return RoundRecord(round_id, store.station, initial_sheets, False).registration()
