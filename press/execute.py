import sqlite3

from layout.plates import ReliefPlate
from press.journal import Impression, append_impression
from press.receipts import PressReceipt, save_receipt
from press.sheets import allocate_sheet_range
from tickets.lookup import TicketRecord
from tickets.status import mark_redeemed


def execute_press(db: sqlite3.Connection, ticket: TicketRecord, request_id: str,
                  swap_source: dict | None = None) -> PressReceipt:
    terms = ticket.terms
    paper = allocate_sheet_range(db, terms.round_id, terms.sheets)
    proof_id = terms.proof_id
    plate = terms.plate
    swap_id = None
    source_ticket_id = None
    if swap_source is not None:
        proof_id = swap_source['proof_id']
        plate = ReliefPlate(**swap_source['plate'])
        swap_id = swap_source['swap_id']
        source_ticket_id = swap_source['source_ticket_id']

    impression = Impression(
        impression_id=f'print:{ticket.ticket_id}', round_id=terms.round_id,
        station=terms.station, ticket_id=ticket.ticket_id, proof_id=proof_id,
        plate=plate, sheets=terms.sheets, first_sheet=paper.first, last_sheet=paper.last,
        swap_id=swap_id, source_ticket_id=source_ticket_id,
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
