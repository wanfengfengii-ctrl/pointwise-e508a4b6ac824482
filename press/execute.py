import sqlite3

from press.journal import Impression, append_impression
from press.receipts import PressReceipt, save_receipt
from press.sheets import allocate_sheet_range
from tickets.lookup import TicketRecord
from tickets.status import mark_redeemed


def execute_press(db: sqlite3.Connection, ticket: TicketRecord, request_id: str) -> PressReceipt:
    terms = ticket.terms
    paper = allocate_sheet_range(db, terms.round_id, terms.sheets)
    impression = Impression(
        impression_id=f'print:{ticket.ticket_id}', round_id=terms.round_id,
        station=terms.station, ticket_id=ticket.ticket_id, proof_id=terms.proof_id,
        plate=terms.plate, sheets=terms.sheets, first_sheet=paper.first, last_sheet=paper.last,
    )
    result = {
        'impression': impression.result(),
        'receipt': {
            'receipt_id': f'press:{ticket.ticket_id}', 'round_id': terms.round_id,
            'station': terms.station, 'request_id': request_id,
            'ticket_id': ticket.ticket_id, 'impression_id': impression.impression_id,
        },
    }
    receipt = PressReceipt(terms.round_id, request_id, ticket.ticket_id, result)
    append_impression(db, impression)
    mark_redeemed(db, terms.round_id, ticket.ticket_id, impression.impression_id)
    save_receipt(db, receipt)
    return receipt
