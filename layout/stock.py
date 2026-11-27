from dataclasses import dataclass

from rounds.store import fields, integer


@dataclass(frozen=True)
class PaperStock:
    width: int
    height: int
    left: int
    right: int
    top: int
    bottom: int


def validate_stock(value):
    fields(value, {'width', 'height', 'left', 'right', 'top', 'bottom'}, label='stock')
    return PaperStock(
        width=integer(value['width'], 'stock.width', minimum=1),
        height=integer(value['height'], 'stock.height', minimum=1),
        left=integer(value['left'], 'stock.left'),
        right=integer(value['right'], 'stock.right'),
        top=integer(value['top'], 'stock.top'),
        bottom=integer(value['bottom'], 'stock.bottom'),
    )


def net_print_area(stock: PaperStock) -> tuple[int, int]:
    return (
        stock.width - stock.left - stock.right,
        stock.height - stock.top - stock.bottom,
    )
