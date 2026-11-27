from contextlib import closing, contextmanager
from dataclasses import dataclass
import json
from pathlib import Path
import sqlite3


class DomainError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def fields(value, required: set[str], optional=(), *, label: str = 'request') -> None:
    if not isinstance(value, dict):
        raise DomainError('INVALID_INPUT', f'{label} must be an object')
    missing = required - value.keys()
    extra = value.keys() - required - set(optional)
    if missing or extra:
        raise DomainError('INVALID_INPUT', f'{label} fields missing {sorted(missing)}, unexpected {sorted(extra)}')


def identifier(value, label: str) -> str:
    if not isinstance(value, str) or not value.strip() or value != value.strip() or '\x00' in value:
        raise DomainError('INVALID_INPUT', f'{label} must be nonempty text without surrounding whitespace')
    try:
        value.encode('utf-8')
    except UnicodeError as exc:
        raise DomainError('INVALID_INPUT', f'{label} must contain valid Unicode') from exc
    return value


def integer(value, label: str, *, minimum: int = 0) -> int:
    if type(value) is not int or value < minimum:
        raise DomainError('INVALID_INPUT', f'{label} must be an integer at least {minimum}')
    return value


def station_name(value) -> str:
    if value not in ('A', 'B'):
        raise DomainError('INVALID_INPUT', 'station must be A or B')
    return value


def canonical_json(value) -> str:
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(',', ':'), allow_nan=False)


@dataclass(frozen=True)
class StationStore:
    station: str
    path: Path

    def uri(self, *, create: bool = False) -> str:
        mode = 'rwc' if create else 'rw'
        return f'{self.path.resolve().as_uri()}?mode={mode}'


def open_station_db(store: StationStore, *, create: bool = False) -> sqlite3.Connection:
    db = sqlite3.connect(store.uri(create=create), uri=True, isolation_level=None, timeout=5)
    try:
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys = ON')
        db.execute('PRAGMA synchronous = FULL')
    except BaseException:
        db.close()
        raise
    return db


@contextmanager
def _transaction(db: sqlite3.Connection):
    # A reserved lock serializes a balance check with the writes it authorizes.
    db.execute('BEGIN IMMEDIATE')
    try:
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise


def initialize_store(store: StationStore, initializers) -> None:
    with closing(open_station_db(store, create=True)) as db:
        mode = db.execute('PRAGMA journal_mode = DELETE').fetchone()[0]
        if mode != 'delete':
            raise DomainError('UNAVAILABLE', 'Database requires DELETE journal mode')
        with _transaction(db):
            db.execute('''
                CREATE TABLE IF NOT EXISTS station_binding (
                    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
                    station TEXT NOT NULL CHECK (station IN ('A', 'B'))
                )
            ''')
            db.execute('INSERT OR IGNORE INTO station_binding VALUES (1, ?)', (store.station,))
            actual = db.execute('SELECT station FROM station_binding WHERE singleton = 1').fetchone()[0]
            if actual != store.station:
                raise DomainError('WRONG_STATION', 'Database belongs to the other station')
            for initialize in initializers:
                initialize(db)


@contextmanager
def read_transaction(store: StationStore):
    with closing(open_station_db(store)) as db:
        db.execute('BEGIN')
        try:
            yield db
        finally:
            db.rollback()


@contextmanager
def write_transaction(store: StationStore):
    with closing(open_station_db(store)) as db, _transaction(db):
        yield db


@contextmanager
def review_transaction(first: StationStore, second: StationStore):
    # Use the same lock order for every value-desk operation.
    with closing(open_station_db(first)) as db:
        db.execute('ATTACH DATABASE ? AS peer', (second.uri(),))
        for schema, store in (('main', first), ('peer', second)):
            if db.execute(f'PRAGMA {schema}.journal_mode').fetchone()[0] != 'delete':
                raise DomainError('UNAVAILABLE', 'Review requires DELETE journal mode in both databases')
            db.execute(f'PRAGMA {schema}.synchronous = FULL')
        with _transaction(db):
            for schema, store in (('main', first), ('peer', second)):
                row = db.execute(f'SELECT station FROM {schema}.station_binding WHERE singleton = 1').fetchone()
                if row is None or row['station'] != store.station:
                    raise DomainError('UNAVAILABLE', 'Review database bindings do not match the stations')
            yield db
