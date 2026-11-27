import base64
import binascii
from dataclasses import asdict, dataclass
import hmac
import json

from layout.plates import validate_plate
from rounds.store import DomainError, canonical_json, fields, identifier, integer


STATUSES = frozenset({'pending', 'swapped', 'rejected'})
EMITTERS = frozenset({'A', 'B'})


@dataclass(frozen=True)
class SwapEvidence:
    round_id: str
    swap_id: str
    tickets: dict
    emitter: str
    status: str
    source: dict | None = None

    def token(self, key: bytes) -> str:
        payload = {
            'version': 1,
            'round_id': self.round_id,
            'swap_id': self.swap_id,
            'tickets': self.tickets,
            'emitter': self.emitter,
            'status': self.status,
        }
        if self.source is not None:
            payload['source'] = self.source
        body = canonical_json(payload).encode('ascii')
        encoded = base64.urlsafe_b64encode(body).decode('ascii')
        signature = hmac.new(key, b'swap-evidence-v1:' + body, 'sha256').hexdigest()
        return f'{encoded}.{signature}'


def make_evidence(key: bytes, round_id: str, swap_id: str, tickets: dict,
                  emitter: str, status: str, source: dict | None = None) -> str:
    return SwapEvidence(round_id, swap_id, tickets, emitter, status, source).token(key)


def _valid_source(value, expected_ticket_id: str) -> dict:
    fields(value, {'ticket_id', 'proof_id', 'plate', 'sheets'}, label='evidence.source')
    source = {
        'ticket_id': identifier(value['ticket_id'], 'evidence.source.ticket_id'),
        'proof_id': identifier(value['proof_id'], 'evidence.source.proof_id'),
        'plate': asdict(validate_plate(value['plate'])),
        'sheets': integer(value['sheets'], 'evidence.source.sheets', minimum=1),
    }
    if source['ticket_id'] != expected_ticket_id:
        raise DomainError('INVALID_SWAP_EVIDENCE', 'Evidence source belongs to another ticket')
    return source


def parse_evidence(key: bytes, value, *, round_id: str, swap_id: str, tickets: dict) -> SwapEvidence:
    try:
        if not isinstance(value, str) or not value:
            raise ValueError('evidence must be a nonempty string')
        encoded, signature = value.split('.', 1)
        body = base64.b64decode(encoded, altchars=b'-_', validate=True)
        canonical = base64.urlsafe_b64encode(body).decode('ascii')
        if encoded != canonical:
            raise ValueError('evidence encoding is not canonical')
        expected_signature = hmac.new(
            key, b'swap-evidence-v1:' + body, 'sha256',
        ).hexdigest().encode('ascii')
        if not hmac.compare_digest(expected_signature, signature.encode('ascii')):
            raise DomainError('INVALID_SWAP_EVIDENCE', 'Swap evidence integrity check failed')

        payload = json.loads(body)
        fields(payload, {'version', 'round_id', 'swap_id', 'tickets', 'emitter', 'status'},
               {'source'}, label='evidence')
        if payload['version'] != 1:
            raise DomainError('INVALID_SWAP_EVIDENCE', 'Unsupported swap evidence version')
        parsed = SwapEvidence(
            round_id=identifier(payload['round_id'], 'evidence.round_id'),
            swap_id=identifier(payload['swap_id'], 'evidence.swap_id'),
            tickets=payload['tickets'],
            emitter=payload['emitter'],
            status=payload['status'],
            source=None,
        )
        if (parsed.round_id != round_id or parsed.swap_id != swap_id
                or parsed.tickets != tickets or parsed.emitter not in EMITTERS
                or parsed.status not in STATUSES):
            raise DomainError('INVALID_SWAP_EVIDENCE', 'Swap evidence does not match this handoff')
        if 'source' in payload:
            parsed = SwapEvidence(
                parsed.round_id, parsed.swap_id, parsed.tickets, parsed.emitter, parsed.status,
                _valid_source(payload['source'], tickets[parsed.emitter]),
            )
        return parsed
    except DomainError as exc:
        if exc.code == 'INVALID_SWAP_EVIDENCE':
            raise
        raise DomainError('INVALID_SWAP_EVIDENCE', 'Invalid swap evidence contents') from exc
    except (AttributeError, TypeError, ValueError, binascii.Error, UnicodeError) as exc:
        raise DomainError('INVALID_SWAP_EVIDENCE', 'Invalid swap evidence identifier') from exc
