from dataclasses import dataclass
import json
import sqlite3

from rounds.store import canonical_json
from transfer.manifest import HandoffManifest, handoff_identity


@dataclass(frozen=True)
class DispatchRecord:
    manifest: HandoffManifest

    def result(self) -> dict:
        return {'manifest': self.manifest.result()}


@dataclass(frozen=True)
class HandoffReceipt:
    manifest: HandoffManifest
    receipt_id: str

    def result(self) -> dict:
        return {'receipt': {**self.manifest.payload(), 'receipt_id': self.receipt_id}}


def initialize_handoff_schema(db: sqlite3.Connection) -> None:
    db.execute('''
        CREATE TABLE IF NOT EXISTS dispatches (
            round_id TEXT NOT NULL REFERENCES rounds(round_id),
            source TEXT NOT NULL,
            destination TEXT NOT NULL,
            handoff_id TEXT NOT NULL,
            manifest_json TEXT NOT NULL,
            PRIMARY KEY (round_id, source, destination, handoff_id)
        )
    ''')
    db.execute('''
        CREATE TABLE IF NOT EXISTS handoff_receipts (
            round_id TEXT NOT NULL REFERENCES rounds(round_id),
            source TEXT NOT NULL,
            destination TEXT NOT NULL,
            handoff_id TEXT NOT NULL,
            manifest_json TEXT NOT NULL,
            receipt_id TEXT NOT NULL,
            PRIMARY KEY (round_id, source, destination, handoff_id)
        )
    ''')


def _stored_manifest(row: sqlite3.Row) -> HandoffManifest:
    return HandoffManifest(**json.loads(row['manifest_json']))


def save_dispatch(db: sqlite3.Connection, record: DispatchRecord) -> None:
    manifest = record.manifest
    db.execute('INSERT INTO dispatches VALUES (?, ?, ?, ?, ?)', (
        *handoff_identity(manifest), canonical_json(manifest.result()),
    ))


def save_receive(db: sqlite3.Connection, receipt: HandoffReceipt) -> None:
    manifest = receipt.manifest
    db.execute('INSERT INTO handoff_receipts VALUES (?, ?, ?, ?, ?, ?)', (
        *handoff_identity(manifest), canonical_json(manifest.result()), receipt.receipt_id,
    ))


def find_dispatch(db: sqlite3.Connection, identity: tuple, schema: str = 'main') -> DispatchRecord | None:
    row = db.execute(f'''
        SELECT * FROM {schema}.dispatches
        WHERE round_id = ? AND source = ? AND destination = ? AND handoff_id = ?
    ''', identity).fetchone()
    return DispatchRecord(_stored_manifest(row)) if row is not None else None


def find_receive(db: sqlite3.Connection, identity: tuple, schema: str = 'main') -> HandoffReceipt | None:
    row = db.execute(f'''
        SELECT * FROM {schema}.handoff_receipts
        WHERE round_id = ? AND source = ? AND destination = ? AND handoff_id = ?
    ''', identity).fetchone()
    return HandoffReceipt(_stored_manifest(row), row['receipt_id']) if row is not None else None


def list_dispatches(db: sqlite3.Connection, round_id: str, schema: str = 'main') -> list[DispatchRecord]:
    rows = db.execute(f'''
        SELECT * FROM {schema}.dispatches WHERE round_id = ? ORDER BY source, destination, handoff_id
    ''', (round_id,))
    return [DispatchRecord(_stored_manifest(row)) for row in rows]


def list_receipts(db: sqlite3.Connection, round_id: str, schema: str = 'main') -> list[HandoffReceipt]:
    rows = db.execute(f'''
        SELECT * FROM {schema}.handoff_receipts WHERE round_id = ? ORDER BY source, destination, handoff_id
    ''', (round_id,))
    return [HandoffReceipt(_stored_manifest(row), row['receipt_id']) for row in rows]


def match_handoff(dispatch: DispatchRecord, receipt: HandoffReceipt | None) -> bool:
    return receipt is not None and dispatch.manifest == receipt.manifest
