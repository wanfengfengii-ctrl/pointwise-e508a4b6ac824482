from dataclasses import asdict
import sqlite3

from rounds.opening import require_open_round
from rounds.store import DomainError, StationStore, canonical_json, fields, identifier, write_transaction
from swap.evidence import make_evidence, parse_evidence
from swap.records import SwapRecord, find_swap_by_round, insert_swap, update_swap_terminal
from tickets.lookup import find_ticket
from tickets.status import TicketState


def _tickets(value) -> dict:
    fields(value, {'A', 'B'}, label='tickets')
    return {
        'A': identifier(value['A'], 'tickets.A'),
        'B': identifier(value['B'], 'tickets.B'),
    }


def _source_from_ticket(ticket) -> dict:
    terms = ticket.terms
    return {
        'ticket_id': ticket.ticket_id,
        'proof_id': terms.proof_id,
        'plate': asdict(terms.plate),
        'sheets': terms.sheets,
    }


def _response(round_id: str, swap_id: str, tickets: dict, status: str, evidence: str) -> dict:
    return {
        'round_id': round_id,
        'swap_id': swap_id,
        'tickets': tickets,
        'status': status,
        'evidence': evidence,
    }


def _make_response(key: bytes, round_id: str, swap_id: str, tickets: dict,
                   emitter: str, status: str, source: dict | None) -> dict:
    evidence = make_evidence(key, round_id, swap_id, tickets, emitter, status, source)
    return _response(round_id, swap_id, tickets, status, evidence)


def _require_local_single(db: sqlite3.Connection, round_id: str, station: str, ticket_id: str):
    ticket = find_ticket(db, round_id, ticket_id)
    if ticket is None:
        raise DomainError('NOT_FOUND', f'{station} ticket was not found in this round')
    if ticket.terms.station != station:
        raise DomainError('WRONG_STATION', f'Ticket must be issued by station {station}')
    if ticket.terms.sheets != 1:
        raise DomainError('CONFLICT', 'A swap pair must contain single-sheet tickets')
    return ticket


def _clean_local_single(db: sqlite3.Connection, round_id: str, station: str, ticket_id: str):
    try:
        ticket = _require_local_single(db, round_id, station, ticket_id)
    except DomainError:
        return None, None
    if ticket.state is TicketState.REDEEMED or ticket.impression_id is not None:
        return ticket, None
    return ticket, _source_from_ticket(ticket)


def _insert_new(db: sqlite3.Connection, key: bytes, round_id: str, swap_id: str,
                tickets: dict, station: str, status: str, *,
                local_source: dict | None, peer_source: dict | None) -> dict:
    response = _make_response(
        key, round_id, swap_id, tickets, station, status,
        local_source if status == 'swapped' or status == 'pending' else None,
    )
    record = SwapRecord(
        round_id=round_id, swap_id=swap_id, ticket_a=tickets['A'], ticket_b=tickets['B'],
        status=status, evidence=response['evidence'], response_json=canonical_json(response),
        local_source_json=canonical_json(local_source) if local_source is not None else None,
        peer_source_json=canonical_json(peer_source) if peer_source is not None else None,
    )
    insert_swap(db, record)
    return response


def _apply_peer_terminal(db: sqlite3.Connection, key: bytes, existing: SwapRecord,
                         station: str, evidence) -> dict:
    if evidence.emitter == station or evidence.status == 'pending':
        return existing.response()

    peer_station = 'B' if station == 'A' else 'A'
    if evidence.emitter != peer_station:
        return existing.response()

    peer_source = None
    if evidence.status == 'swapped':
        peer_source = evidence.source
        if peer_source is None:
            raise DomainError('INVALID_SWAP_EVIDENCE', 'Swapped evidence lacks its frozen plate source')

    local_source = existing.local_source()
    response = _make_response(
        key, existing.round_id, existing.swap_id, existing.tickets, station,
        evidence.status, local_source if evidence.status == 'swapped' else None,
    )
    update_swap_terminal(
        db, existing, status=evidence.status, evidence=response['evidence'],
        response=response, peer_source=peer_source,
    )
    return response


def swap_handoff(store: StationStore, key: bytes, round_id_raw: str, swap_id_raw,
                 tickets_raw, evidence_value=None, *, evidence_provided: bool = False) -> dict:
    round_id = identifier(round_id_raw, 'round_id')
    swap_id = identifier(swap_id_raw, 'swap_id')
    tickets = _tickets(tickets_raw)
    evidence = None
    if evidence_provided:
        evidence = parse_evidence(
            key, evidence_value, round_id=round_id, swap_id=swap_id, tickets=tickets,
        )

    with write_transaction(store) as db:
        existing = find_swap_by_round(db, round_id)
        if existing is not None:
            if existing.swap_id != swap_id or existing.tickets != tickets:
                raise DomainError('CONFLICT', 'This round already has another registered swap pair')
            if existing.status != 'pending':
                return existing.response()
            if evidence is None:
                return existing.response()
            return _apply_peer_terminal(db, key, existing, store.station, evidence)

        if store.station == 'B' and evidence is None:
            raise DomainError('NOT_FOUND', 'Station B has no swap record and requires A evidence')
        if store.station == 'B' and (evidence is None or evidence.emitter != 'A'):
            raise DomainError('INVALID_SWAP_EVIDENCE', 'First B handoff requires valid A evidence')

        require_open_round(db, round_id)

        if store.station == 'A':
            ticket = _require_local_single(db, round_id, 'A', tickets['A'])
            source = _source_from_ticket(ticket)
            pressed = ticket.state is TicketState.REDEEMED or ticket.impression_id is not None
            status = 'rejected' if pressed else 'pending'
            return _insert_new(
                db, key, round_id, swap_id, tickets, 'A', status,
                local_source=source, peer_source=None,
            )

        # First B contact must carry A evidence. A terminal result is formal;
        # an A pending certificate asks B to surrender its own qualification.
        if evidence is None or evidence.emitter != 'A':
            raise DomainError('INVALID_SWAP_EVIDENCE', 'First B handoff requires valid A evidence')

        if evidence.status == 'rejected':
            return _insert_new(
                db, key, round_id, swap_id, tickets, 'B', 'rejected',
                local_source=None, peer_source=None,
            )

        ticket, local_source = _clean_local_single(db, round_id, 'B', tickets['B'])
        if local_source is None:
            return _insert_new(
                db, key, round_id, swap_id, tickets, 'B', 'rejected',
                local_source=_source_from_ticket(ticket) if ticket is not None else None,
                peer_source=None,
            )

        peer_source = evidence.source
        if peer_source is None:
            raise DomainError('INVALID_SWAP_EVIDENCE', 'Pending A evidence lacks its frozen plate source')
        return _insert_new(
            db, key, round_id, swap_id, tickets, 'B', 'swapped',
            local_source=local_source, peer_source=peer_source,
        )
