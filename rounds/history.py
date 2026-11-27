from press.journal import find_impression
from press.receipts import find_receipt_by_request, find_receipt_by_ticket
from rounds.balances import calculate_station_balance
from rounds.closeout import find_closeout
from rounds.store import DomainError, StationStore, read_transaction, review_transaction
from tickets.lookup import find_ticket
from transfer.lookup import find_dispatch, find_receive, match_handoff


LOCAL_KINDS = {'ticket', 'impression', 'receipt', 'press_request', 'balance'}
DESK_KINDS = {'handoff', 'closeout'}


def _handoff(first: StationStore, second: StationStore, round_id: str, handoff_id: str) -> dict:
    identity = round_id, 'A', 'B', handoff_id
    with review_transaction(first, second) as db:
        dispatch = find_dispatch(db, identity, 'main')
        if dispatch is None:
            raise DomainError('NOT_FOUND', 'Dispatch not found')
        result = {'status': 'in_transit', **dispatch.result()}
        receipt = find_receive(db, identity, 'peer')
        if match_handoff(dispatch, receipt):
            return {**result, 'status': 'received', **receipt.result()}
        if receipt is not None:
            result['issue'] = 'TRANSFER_CONTENT_MISMATCH'
        return result


def _local_record(db, round_id: str, kind: str, number: str) -> dict | None:
    if kind == 'balance':
        if number != round_id:
            raise DomainError('INVALID_INPUT', 'Balance id must equal round_id')
        return {'round_id': round_id, **calculate_station_balance(db, round_id).result()}
    if kind == 'ticket':
        ticket = find_ticket(db, round_id, number)
        return ticket.status_result() if ticket is not None else None
    if kind == 'impression':
        impression = find_impression(db, round_id, number)
        return impression.result() if impression is not None else None
    if kind == 'press_request':
        receipt = find_receipt_by_request(db, round_id, number)
        return receipt.result if receipt is not None else None

    receipt = find_receipt_by_ticket(db, round_id, number)
    if receipt is not None:
        return receipt.result
    if find_ticket(db, round_id, number) is not None:
        return {'status': 'pending', 'round_id': round_id, 'ticket_id': number}
    return None


def lookup_record(round_id: str, kind: str, number: str, *, store: StationStore | None = None,
                  first: StationStore | None = None, second: StationStore | None = None) -> dict:
    if kind == 'handoff' and first is not None and second is not None:
        return _handoff(first, second, round_id, number)
    if kind == 'closeout' and first is not None:
        with read_transaction(first) as db:
            result = find_closeout(db, round_id, number)
    elif kind in LOCAL_KINDS and store is not None:
        with read_transaction(store) as db:
            result = _local_record(db, round_id, kind, number)
    else:
        raise DomainError('INVALID_INPUT', 'Unknown record kind or lookup context')
    if result is None:
        raise DomainError('NOT_FOUND', 'Record not found for this round')
    return result
