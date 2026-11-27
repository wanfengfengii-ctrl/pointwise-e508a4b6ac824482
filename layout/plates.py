from dataclasses import dataclass

from rounds.store import fields, identifier, integer


@dataclass(frozen=True, order=True)
class ReliefPlate:
    plate_id: str
    width: int
    height: int


def validate_plate(value) -> ReliefPlate:
    fields(value, {'plate_id', 'width', 'height'}, label='plate')
    return ReliefPlate(
        plate_id=identifier(value['plate_id'], 'plate.plate_id'),
        width=integer(value['width'], 'plate.width', minimum=1),
        height=integer(value['height'], 'plate.height', minimum=1),
    )
