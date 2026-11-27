from dataclasses import asdict, dataclass
import hmac

from rounds.store import DomainError, canonical_json, fields, identifier, integer, station_name


@dataclass(frozen=True)
class HandoffManifest:
    round_id: str
    source: str
    destination: str
    handoff_id: str
    sheets: int
    signature: str
    version: int = 1

    def result(self) -> dict:
        return asdict(self)

    def payload(self) -> dict:
        payload = self.result()
        del payload['signature']
        return payload


def handoff_identity(manifest: HandoffManifest) -> tuple[str, str, str, str]:
    return manifest.round_id, manifest.source, manifest.destination, manifest.handoff_id


def _signature(key: bytes, payload: dict) -> str:
    body = canonical_json(payload).encode('ascii')
    return hmac.digest(key, b'handoff-v1:' + body, 'sha256').hex()


def make_manifest(key: bytes, round_id: str, source: str, destination: str, handoff_id: str,
                  sheets: int) -> HandoffManifest:
    payload = {
        'version': 1, 'round_id': round_id, 'source': source, 'destination': destination,
        'handoff_id': handoff_id, 'sheets': sheets,
    }
    return HandoffManifest(**payload, signature=_signature(key, payload))


def parse_manifest(key: bytes, value) -> HandoffManifest:
    try:
        fields(value, {'version', 'round_id', 'source', 'destination', 'handoff_id', 'sheets', 'signature'},
               label='manifest')
        version = integer(value['version'], 'manifest.version', minimum=1)
        if version != 1:
            raise DomainError('INVALID_MANIFEST', 'Unsupported manifest version')
        manifest = HandoffManifest(
            round_id=identifier(value['round_id'], 'manifest.round_id'),
            source=station_name(value['source']), destination=station_name(value['destination']),
            handoff_id=identifier(value['handoff_id'], 'manifest.handoff_id'),
            sheets=integer(value['sheets'], 'manifest.sheets', minimum=1),
            signature=identifier(value['signature'], 'manifest.signature'), version=version,
        )
        expected = _signature(key, manifest.payload()).encode('ascii')
        if not hmac.compare_digest(expected, manifest.signature.encode('utf-8')):
            raise DomainError('INVALID_MANIFEST', 'Manifest integrity check failed')
    except DomainError as exc:
        if exc.code == 'INVALID_MANIFEST':
            raise
        raise DomainError('INVALID_MANIFEST', 'Invalid manifest fields') from exc
    return manifest
