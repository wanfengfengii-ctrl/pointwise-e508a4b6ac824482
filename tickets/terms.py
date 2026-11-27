from dataclasses import asdict, dataclass

from layout.plates import ReliefPlate
from layout.proof import Proof


@dataclass(frozen=True)
class TicketTerms:
    round_id: str
    station: str
    proof_id: str
    plate: ReliefPlate
    sheets: int

    def result(self) -> dict:
        return asdict(self)


def terms_from_proof(station: str, proof: Proof) -> TicketTerms:
    return TicketTerms(proof.round_id, station, proof.proof_id, proof.plate, proof.sheets)
