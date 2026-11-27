from press.execute import execute_press
from press.receipts import find_receipt_by_request
from rounds.opening import require_open_round
from rounds.store import DomainError, StationStore, write_transaction
from swap.records import find_swap_for_ticket
from tickets.lookup import find_ticket
from tickets.status import TicketState


def redeem_ticket(store: StationStore, round_id: str, ticket_id: str, request_id: str) -> dict:
    with write_transaction(store) as db:
        first = find_receipt_by_request(db, round_id, request_id)
        if first is not None:
            if first.ticket_id != ticket_id:
                raise DomainError('CONFLICT', 'Press request already belongs to another ticket')
            return first.result

        ticket = find_ticket(db, round_id, ticket_id)
        if ticket is None:
            other = 'B' if store.station == 'A' else 'A'
            if ticket_id.startswith(f'{other}:t:'):
                raise DomainError('WRONG_STATION', 'Redeem at the issuing station')
            raise DomainError('NOT_FOUND', 'Ticket not found for this round')
        if ticket.state is TicketState.REDEEMED:
            raise DomainError('CONFLICT', 'Use the first press request or look up the ticket receipt')
        swap = find_swap_for_ticket(db, round_id, ticket_id)
        if swap is not None and swap.status == 'pending':
            raise DomainError('SWAP_PENDING', 'Ticket qualification is waiting for the formal swap result')
        require_open_round(db, round_id)
        swap_source = None
        if swap is not None and swap.status == 'swapped':
            peer_source = swap.peer_source()
            if peer_source is None:
                raise RuntimeError('Swapped ticket is missing its frozen peer plate source')
            swap_source = {
                'swap_id': swap.swap_id,
                'source_ticket_id': peer_source['ticket_id'],
                'proof_id': peer_source['proof_id'],
                'plate': peer_source['plate'],
            }
        return execute_press(db, ticket, request_id, swap_source).result
