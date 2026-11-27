import hashlib

from layout.proof import resolve_proof
from rounds.balances import calculate_station_balance
from rounds.opening import require_open_round
from rounds.store import DomainError, StationStore, canonical_json, write_transaction
from tickets.commitments import add_commitment
from tickets.lookup import TicketRecord, find_issue_request
from tickets.status import TicketState
from tickets.terms import terms_from_proof


def issue_ticket(store: StationStore, key: bytes, round_id: str, proof_id: str, request_id: str) -> dict:
    with write_transaction(store) as db:
        prior = find_issue_request(db, round_id, request_id)
        if prior is not None:
            if prior.terms.proof_id != proof_id:
                raise DomainError('CONFLICT', 'Issue request already belongs to another proof')
            return prior.issued_result()

        require_open_round(db, round_id)
        terms = terms_from_proof(store.station, resolve_proof(key, round_id, proof_id))
        balance = calculate_station_balance(db, round_id)
        if terms.sheets > balance.available_sheets:
            raise DomainError('INSUFFICIENT', 'Not enough free sheets to issue the ticket')

        identity = canonical_json([round_id, request_id]).encode('ascii')
        digest = hashlib.sha256(identity).hexdigest()
        record = TicketRecord(f'{store.station}:t:{digest}', request_id, terms, TicketState.ISSUED, None)
        add_commitment(db, record)
        return record.issued_result()
