from dataclasses import asdict, dataclass
import json
import sqlite3

from layout.plates import ReliefPlate
from rounds.store import canonical_json


@dataclass(frozen=True)
class Impression:
    impression_id: str
    round_id: str
    station: str
    ticket_id: str
    proof_id: str
    plate: ReliefPlate
    sheets: int
    first_sheet: int
    last_sheet: int
    swap_id: str | None = None
    source_ticket_id: str | None = None

    def result(self) -> dict:
        data = asdict(self)
        if not self.swap_id:
            data.pop('swap_id', None)
            data.pop('source_ticket_id', None)
        return data


def initialize_press_journal(db: sqlite3.Connection) -> None:
    db.execute('''
        CREATE TABLE IF NOT EXISTS impressions (
            sequence INTEGER PRIMARY KEY,
            impression_id TEXT NOT NULL UNIQUE,
            round_id TEXT NOT NULL REFERENCES rounds(round_id),
            station TEXT NOT NULL,
            ticket_id TEXT NOT NULL UNIQUE REFERENCES tickets(ticket_id),
            proof_id TEXT NOT NULL,
            plate_json TEXT NOT NULL,
            sheets TEXT NOT NULL,
            first_sheet TEXT NOT NULL,
            last_sheet TEXT NOT NULL,
            swap_id TEXT,
            source_ticket_id TEXT
        )
    ''')
    existing_columns = {row['name'] for row in db.execute('PRAGMA table_info(impressions)')}
    if 'swap_id' not in existing_columns:
        db.execute('ALTER TABLE impressions ADD COLUMN swap_id TEXT')
    if 'source_ticket_id' not in existing_columns:
        db.execute('ALTER TABLE impressions ADD COLUMN source_ticket_id TEXT')
    db.execute('CREATE INDEX IF NOT EXISTS impressions_round_order ON impressions(round_id, sequence)')


def append_impression(db: sqlite3.Connection, impression: Impression) -> None:
    db.execute('''
        INSERT INTO impressions (
            impression_id, round_id, station, ticket_id, proof_id, plate_json, sheets,
            first_sheet, last_sheet, swap_id, source_ticket_id
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', (
        impression.impression_id, impression.round_id, impression.station, impression.ticket_id,
        impression.proof_id, canonical_json(asdict(impression.plate)), str(impression.sheets),
        str(impression.first_sheet), str(impression.last_sheet), impression.swap_id,
        impression.source_ticket_id,
    ))


def _from_row(row: sqlite3.Row) -> Impression:
    keys = row.keys()
    return Impression(
        row['impression_id'], row['round_id'], row['station'], row['ticket_id'], row['proof_id'],
        ReliefPlate(**json.loads(row['plate_json'])), int(row['sheets']),
        int(row['first_sheet']), int(row['last_sheet']),
        row['swap_id'] if 'swap_id' in keys else None,
        row['source_ticket_id'] if 'source_ticket_id' in keys else None,
    )


def find_impression(db: sqlite3.Connection, round_id: str, impression_id: str) -> Impression | None:
    row = db.execute('''
        SELECT * FROM impressions WHERE round_id = ? AND impression_id = ?
    ''', (round_id, impression_id)).fetchone()
    return _from_row(row) if row is not None else None


def list_impressions(db: sqlite3.Connection, round_id: str, schema: str = 'main') -> list[Impression]:
    rows = db.execute(f'SELECT * FROM {schema}.impressions WHERE round_id = ? ORDER BY sequence', (round_id,))
    return [_from_row(row) for row in rows]


def last_sheet_number(db: sqlite3.Connection, round_id: str) -> int:
    row = db.execute('''
        SELECT last_sheet FROM impressions WHERE round_id = ? ORDER BY sequence DESC LIMIT 1
    ''', (round_id,)).fetchone()
    return int(row['last_sheet']) if row is not None else 0


def sum_actual_sheets(db: sqlite3.Connection, round_id: str, schema: str = 'main') -> int:
    rows = db.execute(f'SELECT sheets FROM {schema}.impressions WHERE round_id = ?', (round_id,))
    return sum(int(row['sheets']) for row in rows)
