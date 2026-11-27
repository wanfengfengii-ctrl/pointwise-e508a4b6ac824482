import base64
import binascii
import hmac
import json

from rounds.store import DomainError, canonical_json


def _signature(key: bytes, body: bytes) -> str:
    return hmac.digest(key, b'proof-v1:' + body, 'sha256').hex()


def encode_proof_id(key: bytes, payload: dict) -> str:
    body = canonical_json(payload).encode('ascii')
    encoded = base64.urlsafe_b64encode(body).decode('ascii')
    return f'{encoded}.{_signature(key, body)}'


def decode_proof_id(key: bytes, proof_id: str) -> dict:
    try:
        encoded, signature = proof_id.split('.')
        body = base64.b64decode(encoded, altchars=b'-_', validate=True)
        canonical = base64.urlsafe_b64encode(body).decode('ascii')
        if encoded != canonical or not hmac.compare_digest(_signature(key, body), signature):
            raise ValueError('invalid proof signature')
        payload = json.loads(body)
        if not isinstance(payload, dict):
            raise ValueError('invalid proof payload')
    except (AttributeError, TypeError, ValueError, binascii.Error) as exc:
        raise DomainError('INVALID_PROOF', 'Invalid proof identifier') from exc
    return payload
