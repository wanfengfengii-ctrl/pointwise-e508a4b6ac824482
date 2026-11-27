from rounds.opening import require_open_round
from rounds.store import DomainError, StationStore, write_transaction
from transfer.lookup import HandoffReceipt, find_receive, save_receive
from transfer.manifest import handoff_identity, parse_manifest


def receive_handoff(store: StationStore, key: bytes, round_id: str, value) -> dict:
    manifest = parse_manifest(key, value)
    if (manifest.source, manifest.destination, store.station) != ('A', 'B', 'B'):
        raise DomainError('WRONG_STATION', 'This manifest cannot be received at this station')
    if manifest.round_id != round_id:
        raise DomainError('WRONG_ROUND', 'Manifest belongs to another round')

    with write_transaction(store) as db:
        previous = find_receive(db, handoff_identity(manifest))
        if previous is not None:
            if previous.manifest != manifest:
                raise DomainError('CONFLICT', 'Handoff number already received with different contents')
            return previous.result()

        require_open_round(db, round_id)
        receipt = HandoffReceipt(manifest, f'B:h:{manifest.handoff_id}')
        save_receive(db, receipt)
        return receipt.result()
