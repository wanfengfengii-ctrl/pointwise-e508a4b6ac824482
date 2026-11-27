from dataclasses import dataclass

from layout.plates import ReliefPlate
from layout.stock import PaperStock, net_print_area
from rounds.store import DomainError


@dataclass(frozen=True)
class GridFit:
    orientation: str
    columns: int
    rows: int

    @property
    def per_sheet(self) -> int:
        return self.columns * self.rows


def fit_plate(stock: PaperStock, plate: ReliefPlate, gap: int) -> GridFit:
    width, height = net_print_area(stock)
    if width <= 0 or height <= 0:
        raise DomainError('NO_FIT', 'The paper has no net print area')
    normal = GridFit(
        'original', (width + gap) // (plate.width + gap),
        (height + gap) // (plate.height + gap),
    )
    rotated = GridFit(
        'rotated', (width + gap) // (plate.height + gap),
        (height + gap) // (plate.width + gap),
    )
    best = rotated if rotated.per_sheet >= normal.per_sheet else normal
    if best.per_sheet == 0:
        raise DomainError('NO_FIT', 'The plate fits in neither orientation')
    return best


def required_sheets(target: int, per_sheet: int) -> int:
    return (target + per_sheet - 1) // per_sheet
