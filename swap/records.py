from dataclasses import dataclass
import json
import sqlite3

from rounds.store import canonical_json


@dataclass(frozen=True)
class SwapRecord:
    round_id: str
    swap_id: str
    ticket_a: str
    ticket_b: str
    status: str
    evidence: str
    response_json: str
    local_source_json: str | None
    peer_source_json: str | None

    @property
    def tickets(self) -> dict:
        return {'A': self.ticket_a, 'B': self.ticket_b}

    def response(self) -> dict:
        return json.loads(self.response_json)

    def local_source(self) -> dict | None:
        return json.loads(self.local_source_json) if self.local_source_json else None

    def peer_source(self) -> dict | None:
        return json.loads(self.peer_source_json) if self.peer_source_json else None


def initialize_swap_schema(db: sqlite3.Connection) -> None:
    db.execute('''
        CREATE TABLE IF NOT EXISTS swap_records (
            round_id TEXT NOT NULL REFERENCES rounds(round_id),
            swap_id TEXT NOT NULL,
            ticket_a TEXT NOT NULL,
            ticket_b TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('pending', 'swapped', 'rejected')),
            evidence TEXT NOT NULL,
            response_json TEXT NOT NULL,
            local_source_json TEXT,
            peer_source_json TEXT,
            PRIMARY KEY (round_id, swap_id)
        )
    ''')
    # The service accepts one registered pair for each round at each station.
    db.execute('''
        CREATE UNIQUE INDEX IF NOT EXISTS swap_records_one_pair_per_round
        ON swap_records(round_id)
    ''')


def _from_row(row: sqlite3.Row) -> SwapRecord:
    return SwapRecord(**{key: row[key] for key in row.keys()})


def find_swap_by_round(db: sqlite3.Connection, round_id: str) -> SwapRecord | None:
    row = db.execute('SELECT * FROM swap_records WHERE round_id = ?', (round_id,)).fetchone()
    return _from_row(row) if row is not None else None


def find_swap_for_ticket(db: sqlite3.Connection, round_id: str, ticket_id: str) -> SwapRecord | None:
    row = db.execute('''
        SELECT * FROM swap_records
        WHERE round_id = ? AND (ticket_a = ? OR ticket_b = ?)
    ''', (round_id, ticket_id, ticket_id)).fetchone()
    return _from_row(row) if row is not None else None


def insert_swap(db: sqlite3.Connection, record: SwapRecord) -> None:
    db.execute('''
        INSERT INTO swap_records (
            round_id, swap_id, ticket_a, ticket_b, status, evidence, response_json,
            local_source_json, peer_source_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', (
        record.round_id, record.swap_id, record.ticket_a, record.ticket_b, record.status,
        record.evidence, record.response_json, record.local_source_json, record.peer_source_json,
    ))


def update_swap_terminal(db: sqlite3.Connection, record: SwapRecord, *, status: str,
                         evidence: str, response: dict,
                         peer_source: dict | None) -> SwapRecord:
    response_json = canonical_json(response)
    peer_source_json = canonical_json(peer_source) if peer_source is not None else None
    db.execute('''
        UPDATE swap_records
        SET status = ?, evidence = ?, response_json = ?, peer_source_json = ?
        WHERE round_id = ? AND swap_id = ?
    ''', (status, evidence, response_json, peer_source_json, record.round_id, record.swap_id))
    row = db.execute('SELECT * FROM swap_records WHERE round_id = ? AND swap_id = ?',
                     (record.round_id, record.swap_id)).fetchone()
    return _from_row(row)
