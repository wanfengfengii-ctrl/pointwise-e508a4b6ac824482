from rounds.balances import calculate_station_balance
from rounds.opening import require_open_round
from rounds.store import DomainError, StationStore, integer, write_transaction
from transfer.lookup import DispatchRecord, find_dispatch, save_dispatch
from transfer.manifest import handoff_identity, make_manifest


def dispatch_handoff(store: StationStore, key: bytes, round_id: str, source: str,
                     destination: str, handoff_id: str, sheets: int) -> dict:
    if (store.station, source, destination) != ('A', 'A', 'B'):
        raise DomainError('WRONG_STATION', 'Dispatch is from A to B at station A')
    sheets = integer(sheets, 'sheets', minimum=1)
    manifest = make_manifest(key, round_id, source, destination, handoff_id, sheets)
    with write_transaction(store) as db:
        prior = find_dispatch(db, handoff_identity(manifest))
        if prior is not None:
            if prior.manifest.sheets != sheets:
                raise DomainError('CONFLICT', 'Handoff number already has a different sheet count')
            return prior.result()

        require_open_round(db, round_id)
        balance = calculate_station_balance(db, round_id)
        if sheets > balance.available_sheets:
            raise DomainError('INSUFFICIENT', 'Not enough uncommitted sheets to dispatch')
        record = DispatchRecord(manifest)
        save_dispatch(db, record)
        return record.result()
