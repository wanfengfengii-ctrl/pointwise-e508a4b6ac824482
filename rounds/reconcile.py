from collections import Counter
from dataclasses import asdict, dataclass
import sqlite3

from press.journal import Impression, list_impressions
from rounds.balances import calculate_station_balance
from tickets.commitments import list_pending_tickets
from transfer.lookup import list_dispatches, list_receipts, match_handoff
from transfer.manifest import handoff_identity


@dataclass(frozen=True)
class RoundSummary:
    round_id: str
    stations: dict
    in_transit: list
    plate_totals: list
    initial_sheets: int
    available_sheets: int
    pending_sheets: int
    actual_sheets: int
    transit_sheets: int
    issues: list

    @property
    def ready(self) -> bool:
        return not (self.in_transit or self.pending_sheets or self.issues)

    def result(self) -> dict:
        return asdict(self)


def _plate_totals(impressions: list[Impression]) -> list[dict]:
    sheets = Counter()
    counts = Counter()
    for impression in impressions:
        sheets[impression.plate] += impression.sheets
        counts[impression.plate] += 1
    return [
        {'plate': asdict(plate), 'sheets': sheets[plate], 'impressions': counts[plate]}
        for plate in sorted(sheets)
    ]


def _transfer_progress(db: sqlite3.Connection, round_id: str) -> tuple[list, list]:
    dispatches = list_dispatches(db, round_id, 'main')
    receipts = list_receipts(db, round_id, 'peer')
    issues = []
    if list_dispatches(db, round_id, 'peer') or list_receipts(db, round_id, 'main'):
        issues.append({'code': 'UNEXPECTED_TRANSFER_DIRECTION'})
    unmatched = {handoff_identity(receipt.manifest): receipt for receipt in receipts}
    in_transit = []
    for dispatch in dispatches:
        identity = handoff_identity(dispatch.manifest)
        receipt = unmatched.pop(identity, None)
        if match_handoff(dispatch, receipt):
            continue
        in_transit.append(dispatch.manifest.payload())
        if receipt is not None:
            issues.append({'code': 'TRANSFER_CONTENT_MISMATCH', 'handoff_id': identity[-1]})
    for identity in sorted(unmatched):
        issues.append({'code': 'TRANSFER_WITHOUT_DISPATCH', 'handoff_id': identity[-1]})
    return in_transit, issues


def reconcile_round(db: sqlite3.Connection, round_id: str) -> RoundSummary:
    stations = {}
    balances = []
    all_impressions = []
    in_transit, issues = _transfer_progress(db, round_id)
    for station, schema in (('A', 'main'), ('B', 'peer')):
        balance = calculate_station_balance(db, round_id, schema)
        balances.append(balance)
        if balance.available_sheets < 0:
            issues.append({'code': 'NEGATIVE_BALANCE', 'station': station})
        impressions = list_impressions(db, round_id, schema)
        all_impressions.extend(impressions)
        stations[station] = {
            'balance': balance.result(),
            'pending_tickets': [ticket.status_result() for ticket in list_pending_tickets(db, round_id, schema)],
            'impressions': [entry.result() for entry in impressions],
            'plate_totals': _plate_totals(impressions),
        }

    initial = sum(balance.initial_sheets for balance in balances)
    available = sum(balance.available_sheets for balance in balances)
    pending = sum(balance.pending_sheets for balance in balances)
    actual = sum(impression.sheets for impression in all_impressions)
    transit = sum(manifest['sheets'] for manifest in in_transit)
    if initial != available + pending + actual + transit:
        issues.append({'code': 'PAPER_TOTAL_MISMATCH'})
    return RoundSummary(
        round_id, stations, in_transit, _plate_totals(all_impressions),
        initial, available, pending, actual, transit, issues,
    )
