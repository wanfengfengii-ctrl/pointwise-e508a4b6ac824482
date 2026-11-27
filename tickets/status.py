from enum import StrEnum
import sqlite3


class TicketState(StrEnum):
    ISSUED = 'issued'
    REDEEMED = 'redeemed'


def mark_redeemed(db: sqlite3.Connection, round_id: str, ticket_id: str, impression_id: str) -> None:
    changed = db.execute('''
        UPDATE tickets SET impression_id = ?
        WHERE round_id = ? AND ticket_id = ? AND impression_id IS NULL
    ''', (impression_id, round_id, ticket_id)).rowcount
    if changed != 1:
        raise RuntimeError('A new impression must settle exactly one issued ticket')
