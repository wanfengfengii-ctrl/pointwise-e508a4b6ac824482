from dataclasses import asdict
import sqlite3

from rounds.store import canonical_json
from tickets.lookup import TicketRecord, ticket_from_row


def initialize_ticket_schema(db: sqlite3.Connection) -> None:
    db.execute('''
        CREATE TABLE IF NOT EXISTS tickets (
            ticket_id TEXT PRIMARY KEY,
            round_id TEXT NOT NULL REFERENCES rounds(round_id),
            station TEXT NOT NULL,
            request_id TEXT NOT NULL,
            proof_id TEXT NOT NULL,
            plate_json TEXT NOT NULL,
            sheets TEXT NOT NULL,
            impression_id TEXT,
            UNIQUE (round_id, request_id)
        )
    ''')
    db.execute('CREATE INDEX IF NOT EXISTS tickets_pending ON tickets(round_id, impression_id)')


def add_commitment(db: sqlite3.Connection, ticket: TicketRecord) -> None:
    terms = ticket.terms
    db.execute('''
        INSERT INTO tickets (ticket_id, round_id, station, request_id, proof_id, plate_json, sheets)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    ''', (
        ticket.ticket_id, terms.round_id, terms.station, ticket.request_id, terms.proof_id,
        canonical_json(asdict(terms.plate)), str(terms.sheets),
    ))


def list_pending_tickets(db: sqlite3.Connection, round_id: str, schema: str = 'main') -> list[TicketRecord]:
    rows = db.execute(f'''
        SELECT * FROM {schema}.tickets
        WHERE round_id = ? AND impression_id IS NULL ORDER BY rowid
    ''', (round_id,))
    return [ticket_from_row(row) for row in rows]


def sum_pending_sheets(db: sqlite3.Connection, round_id: str, schema: str = 'main') -> int:
    rows = db.execute(f'''
        SELECT sheets FROM {schema}.tickets WHERE round_id = ? AND impression_id IS NULL
    ''', (round_id,))
    return sum(int(row['sheets']) for row in rows)
