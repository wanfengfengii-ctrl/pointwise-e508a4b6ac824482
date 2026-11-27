import json
import sqlite3

from rounds.opening import read_round
from rounds.reconcile import reconcile_round
from rounds.store import DomainError, StationStore, canonical_json, read_transaction, review_transaction


def initialize_closeout_schema(db: sqlite3.Connection) -> None:
    db.execute('''
        CREATE TABLE IF NOT EXISTS close_attempts (
            round_id TEXT NOT NULL,
            close_id TEXT NOT NULL,
            PRIMARY KEY (round_id, close_id)
        )
    ''')
    db.execute('''
        CREATE TABLE IF NOT EXISTS closeouts (
            round_id TEXT PRIMARY KEY REFERENCES rounds(round_id),
            close_id TEXT NOT NULL,
            result_json TEXT NOT NULL
        )
    ''')


def _signed(db: sqlite3.Connection, round_id: str) -> dict | None:
    row = db.execute('SELECT result_json FROM closeouts WHERE round_id = ?', (round_id,)).fetchone()
    return json.loads(row['result_json']) if row is not None else None


def find_closeout(db: sqlite3.Connection, round_id: str, close_id: str) -> dict | None:
    signed = _signed(db, round_id)
    if signed is not None and signed['close_id'] == close_id:
        return signed
    known = db.execute('SELECT 1 FROM close_attempts WHERE round_id = ? AND close_id = ?', (round_id, close_id)).fetchone()
    if known is None:
        return None
    if signed is not None:
        return {'status': 'superseded', 'round_id': round_id, 'close_id': close_id, 'signed_close_id': signed['close_id']}
    return {'status': 'pending', 'round_id': round_id, 'close_id': close_id}


def _prior_result(db: sqlite3.Connection, round_id: str, close_id: str) -> dict | None:
    signed = _signed(db, round_id)
    if signed is not None and signed['close_id'] != close_id:
        raise DomainError('SEALED', 'Round already has a different signed closeout')
    return signed


def close_round(first: StationStore, second: StationStore, round_id: str, close_id: str) -> dict:
    with read_transaction(first) as db:
        prior = _prior_result(db, round_id, close_id)
        if prior is not None:
            return prior

    with review_transaction(first, second) as db:
        prior = _prior_result(db, round_id, close_id)
        if prior is not None:
            return prior
        records = {'A': read_round(db, round_id, 'main'), 'B': read_round(db, round_id, 'peer')}
        missing = [station for station, record in records.items() if record is None]
        if len(missing) == len(records):
            raise DomainError('NOT_FOUND', 'Round has not opened')

        db.execute('INSERT OR IGNORE INTO close_attempts VALUES (?, ?)', (round_id, close_id))
        if missing:
            return {'status': 'pending', 'round_id': round_id, 'close_id': close_id, 'missing_stations': missing}

        if any(record.sealed for record in records.values()):
            raise DomainError('UNAVAILABLE', 'Sealed round has no matching closeout')
        summary = reconcile_round(db, round_id)
        result = {**summary.result(), 'close_id': close_id, 'status': 'pending'}
        if not summary.ready:
            return result

        result['status'] = 'sealed'
        db.execute('INSERT INTO closeouts VALUES (?, ?, ?)', (round_id, close_id, canonical_json(result)))
        db.execute('UPDATE main.rounds SET sealed = 1 WHERE round_id = ?', (round_id,))
        db.execute('UPDATE peer.rounds SET sealed = 1 WHERE round_id = ?', (round_id,))
        return result
