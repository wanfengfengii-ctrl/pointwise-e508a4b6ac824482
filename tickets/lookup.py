from dataclasses import dataclass
import json
import sqlite3

from layout.plates import ReliefPlate
from tickets.status import TicketState
from tickets.terms import TicketTerms


@dataclass(frozen=True)
class TicketRecord:
    ticket_id: str
    request_id: str
    terms: TicketTerms
    state: TicketState
    impression_id: str | None

    def issued_result(self) -> dict:
        return {
            'ticket_id': self.ticket_id, 'request_id': self.request_id,
            **self.terms.result(),
        }

    def status_result(self) -> dict:
        return {
            **self.issued_result(), 'state': self.state.value,
            'impression_id': self.impression_id,
        }


def ticket_from_row(row: sqlite3.Row) -> TicketRecord:
    terms = TicketTerms(
        row['round_id'], row['station'], row['proof_id'],
        ReliefPlate(**json.loads(row['plate_json'])), int(row['sheets']),
    )
    impression_id = row['impression_id']
    state = TicketState.ISSUED if impression_id is None else TicketState.REDEEMED
    return TicketRecord(row['ticket_id'], row['request_id'], terms, state, impression_id)


def find_ticket(db: sqlite3.Connection, round_id: str, ticket_id: str) -> TicketRecord | None:
    row = db.execute('SELECT * FROM tickets WHERE round_id = ? AND ticket_id = ?', (round_id, ticket_id)).fetchone()
    return ticket_from_row(row) if row is not None else None


def find_issue_request(db: sqlite3.Connection, round_id: str, request_id: str) -> TicketRecord | None:
    row = db.execute('SELECT * FROM tickets WHERE round_id = ? AND request_id = ?', (round_id, request_id)).fetchone()
    return ticket_from_row(row) if row is not None else None
