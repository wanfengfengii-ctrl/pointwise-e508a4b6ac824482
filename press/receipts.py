from dataclasses import dataclass
import json
import sqlite3

from rounds.store import canonical_json


@dataclass(frozen=True)
class PressReceipt:
    round_id: str
    request_id: str
    ticket_id: str
    result: dict


def initialize_press_receipts(db: sqlite3.Connection) -> None:
    db.execute('''
        CREATE TABLE IF NOT EXISTS press_receipts (
            round_id TEXT NOT NULL REFERENCES rounds(round_id),
            request_id TEXT NOT NULL,
            ticket_id TEXT NOT NULL UNIQUE REFERENCES tickets(ticket_id),
            result_json TEXT NOT NULL,
            PRIMARY KEY (round_id, request_id)
        )
    ''')


def save_receipt(db: sqlite3.Connection, receipt: PressReceipt) -> None:
    db.execute('INSERT INTO press_receipts VALUES (?, ?, ?, ?)', (
        receipt.round_id, receipt.request_id, receipt.ticket_id, canonical_json(receipt.result),
    ))


def _from_row(row: sqlite3.Row | None) -> PressReceipt | None:
    if row is None:
        return None
    return PressReceipt(row['round_id'], row['request_id'], row['ticket_id'], json.loads(row['result_json']))


def find_receipt_by_ticket(db: sqlite3.Connection, round_id: str, ticket_id: str) -> PressReceipt | None:
    row = db.execute('SELECT * FROM press_receipts WHERE round_id = ? AND ticket_id = ?', (round_id, ticket_id)).fetchone()
    return _from_row(row)


def find_receipt_by_request(db: sqlite3.Connection, round_id: str, request_id: str) -> PressReceipt | None:
    row = db.execute('SELECT * FROM press_receipts WHERE round_id = ? AND request_id = ?', (round_id, request_id)).fetchone()
    return _from_row(row)
