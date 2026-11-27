from dataclasses import asdict, dataclass

from layout.fit import GridFit, fit_plate, required_sheets
from layout.plates import ReliefPlate, validate_plate
from layout.proof_key import decode_proof_id, encode_proof_id
from layout.stock import PaperStock, validate_stock
from rounds.opening import require_open_round
from rounds.store import DomainError, StationStore, fields, integer, read_transaction


@dataclass(frozen=True)
class Proof:
    round_id: str
    proof_id: str
    stock: PaperStock
    plate: ReliefPlate
    gap: int
    target: int
    fit: GridFit
    sheets: int

    def result(self) -> dict:
        return {
            'round_id': self.round_id, 'proof_id': self.proof_id,
            'stock': asdict(self.stock), 'plate': asdict(self.plate),
            'gap': self.gap, 'target': self.target,
            **asdict(self.fit), 'per_sheet': self.fit.per_sheet, 'sheets': self.sheets,
        }


def _calculate(key: bytes, round_id: str, stock, plate, gap, target) -> Proof:
    stock = validate_stock(stock)
    plate = validate_plate(plate)
    gap = integer(gap, 'gap')
    target = integer(target, 'target', minimum=1)
    fit = fit_plate(stock, plate, gap)
    payload = {
        'round_id': round_id, 'stock': asdict(stock), 'plate': asdict(plate),
        'gap': gap, 'target': target,
    }
    return Proof(
        round_id, encode_proof_id(key, payload), stock, plate, gap, target,
        fit, required_sheets(target, fit.per_sheet),
    )


def create_proof(store: StationStore, key: bytes, round_id: str, stock, plate, gap, target) -> Proof:
    with read_transaction(store) as db:
        require_open_round(db, round_id)
        return _calculate(key, round_id, stock, plate, gap, target)


def resolve_proof(key: bytes, round_id: str, proof_id: str) -> Proof:
    payload = decode_proof_id(key, proof_id)
    try:
        fields(payload, {'round_id', 'stock', 'plate', 'gap', 'target'}, label='proof')
        if payload['round_id'] != round_id:
            raise DomainError('WRONG_ROUND', 'The proof belongs to another round')
        proof = _calculate(key, **payload)
        if proof.proof_id != proof_id:
            raise DomainError('INVALID_PROOF', 'Proof identifier is not canonical')
    except DomainError as exc:
        if exc.code == 'WRONG_ROUND':
            raise
        raise DomainError('INVALID_PROOF', 'Invalid proof contents') from exc
    return proof
