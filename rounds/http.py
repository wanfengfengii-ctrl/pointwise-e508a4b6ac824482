import argparse
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sqlite3

from layout.proof import create_proof
from press.intake import redeem_ticket
from press.journal import initialize_press_journal
from press.receipts import initialize_press_receipts
from rounds.closeout import close_round, initialize_closeout_schema
from rounds.history import DESK_KINDS, lookup_record
from rounds.opening import initialize_round_schema, open_round
from rounds.store import DomainError, StationStore, fields, identifier, initialize_store, station_name
from swap.records import initialize_swap_schema
from swap.service import swap_handoff
from tickets.commitments import initialize_ticket_schema
from tickets.issue import issue_ticket
from transfer.dispatch import dispatch_handoff
from transfer.intake import receive_handoff
from transfer.lookup import initialize_handoff_schema


@dataclass(frozen=True)
class ServiceContext:
    role: str
    key: bytes
    station: StationStore | None = None
    first: StationStore | None = None
    second: StationStore | None = None


_REQUEST_FIELDS = {
    'open': {'round_id', 'station', 'initial_sheets'},
    'proof': {'round_id', 'stock', 'plate', 'gap', 'target'},
    'issue': {'round_id', 'station', 'proof_id', 'request_id'},
    'redeem': {'round_id', 'station', 'ticket_id', 'request_id'},
    'swap': {'round_id', 'swap_id', 'tickets'},
    'dispatch': {'round_id', 'source', 'destination', 'handoff_id', 'sheets'},
    'receive': {'round_id', 'station', 'manifest'},
    'close': {'round_id', 'close_id'},
    'lookup': {'round_id', 'kind', 'id'},
}
_STATUS = {
    'INVALID_INPUT': 400, 'NOT_FOUND': 404, 'WRONG_STATION': 409,
    'WRONG_ROUND': 409, 'CONFLICT': 409, 'SEALED': 409,
    'INSUFFICIENT': 409, 'SWAP_PENDING': 409, 'NO_FIT': 422,
    'INVALID_PROOF': 422, 'INVALID_MANIFEST': 422,
    'INVALID_SWAP_EVIDENCE': 422, 'UNAVAILABLE': 503,
}
_LOCAL_INITIALIZERS = (
    initialize_round_schema, initialize_ticket_schema, initialize_press_journal,
    initialize_press_receipts, initialize_handoff_schema, initialize_swap_schema,
)
_MAX_BODY = 1024 * 1024


def _lookup(context: ServiceContext, data: dict, round_id: str) -> dict:
    kind = identifier(data['kind'], 'kind')
    number = identifier(data['id'], 'id')
    station = station_name(data['station']) if 'station' in data else None
    if kind in DESK_KINDS:
        if context.role != 'review':
            raise DomainError('WRONG_STATION', 'Use the value desk for this lookup')
        if station is not None:
            raise DomainError('INVALID_INPUT', 'Desk records are scoped to the whole round')
        return lookup_record(round_id, kind, number, first=context.first, second=context.second)

    local = context.station
    if context.role == 'review':
        if station is None:
            raise DomainError('INVALID_INPUT', 'Station is required for a local record at the value desk')
        local = context.first if station == 'A' else context.second
    elif station is not None and station != context.role:
        raise DomainError('WRONG_STATION', 'The record must be queried at its own station')
    return lookup_record(round_id, kind, number, store=local)


def handle_operation(context: ServiceContext, operation: str, data: dict) -> dict:
    required = _REQUEST_FIELDS.get(operation)
    if required is None:
        raise DomainError('NOT_FOUND', 'Unknown operation')
    optional = set()
    if operation == 'lookup':
        optional = {'station'}
    elif operation == 'swap':
        optional = {'evidence', 'station'}
    fields(data, required, optional)
    round_id = identifier(data['round_id'], 'round_id')
    if operation == 'lookup':
        return _lookup(context, data, round_id)
    if operation == 'close':
        if context.role != 'review':
            raise DomainError('WRONG_STATION', 'Use the value desk to close a round')
        return close_round(context.first, context.second, round_id, identifier(data['close_id'], 'close_id'))

    store = context.station
    if store is None:
        raise DomainError('WRONG_STATION', 'This operation requires a station')
    if 'station' in data and station_name(data['station']) != store.station:
        raise DomainError('WRONG_STATION', 'Request station is different from the serving station')
    if operation == 'open':
        return open_round(store, round_id, data['initial_sheets'])
    if operation == 'proof':
        return create_proof(store, context.key, round_id, data['stock'], data['plate'], data['gap'], data['target']).result()
    if operation == 'issue':
        return issue_ticket(store, context.key, round_id, identifier(data['proof_id'], 'proof_id'),
                            identifier(data['request_id'], 'request_id'))
    if operation == 'redeem':
        return redeem_ticket(store, round_id, identifier(data['ticket_id'], 'ticket_id'),
                             identifier(data['request_id'], 'request_id'))
    if operation == 'swap':
        evidence_value = data.get('evidence')
        return swap_handoff(
            store, context.key, round_id, data['swap_id'], data['tickets'],
            evidence_value, evidence_provided=evidence_value is not None,
        )
    if operation == 'dispatch':
        return dispatch_handoff(store, context.key, round_id, station_name(data['source']),
                                station_name(data['destination']), identifier(data['handoff_id'], 'handoff_id'),
                                data['sheets'])
    return receive_handoff(store, context.key, round_id, data['manifest'])


def _initialize_station(store: StationStore) -> None:
    initializers = _LOCAL_INITIALIZERS
    if store.station == 'A':
        initializers += (initialize_closeout_schema,)
    initialize_store(store, initializers)


def serve(context: ServiceContext, port: int = 0) -> ThreadingHTTPServer:
    if len(context.key) < 32:
        raise ValueError('Use a deployment key of at least 32 bytes')
    if context.role == 'review':
        if context.first is None or context.second is None or context.station is not None:
            raise ValueError('The value desk requires both station stores')
        if (context.first.station, context.second.station) != ('A', 'B'):
            raise ValueError('Value desk stores must be in A, B order')
        a_path = context.first.path
        b_path = context.second.path
        if a_path.resolve() == b_path.resolve() or (a_path.exists() and b_path.exists() and a_path.samefile(b_path)):
            raise ValueError('The stations require separate database files')
        _initialize_station(context.first)
        _initialize_station(context.second)
    elif context.station is None or context.role != station_name(context.station.station):
        raise ValueError('A station service requires its own store')
    else:
        _initialize_station(context.station)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            # The service reports storage failures without logging request bodies.
            if args and str(args[0]).startswith('storage '):
                super().log_message(format, *args)

        def _json(self, status, payload):
            body = json.dumps(payload, ensure_ascii=True, allow_nan=False).encode('utf-8')
            try:
                self.send_response(status)
                self.send_header('Content-Type', 'application/json; charset=utf-8')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                self.close_connection = True

        def do_POST(self):
            try:
                try:
                    length = int(self.headers.get('Content-Length', '0'))
                    if not 0 < length <= _MAX_BODY:
                        raise ValueError('request size')
                    data = json.loads(self.rfile.read(length))
                except (ValueError, UnicodeError, RecursionError) as exc:
                    raise DomainError('INVALID_INPUT', 'Expected a JSON body of at most 1 MiB') from exc
                result = handle_operation(context, self.path.removeprefix('/'), data)
            except DomainError as exc:
                self._json(_STATUS[exc.code], {'error': {'code': exc.code, 'message': str(exc)}})
            except sqlite3.Error as exc:
                self.log_error('%s', f'storage {exc}')
                self._json(503, {'error': {'code': 'UNAVAILABLE', 'message': 'Station database is unavailable'}})
            else:
                self._json(200, {'result': result})

    return ThreadingHTTPServer(('127.0.0.1', port), Handler)


def main() -> None:
    parser = argparse.ArgumentParser(description='Relief proof press service')
    parser.add_argument('role', choices=('A', 'B', 'review'))
    parser.add_argument('--db', type=Path)
    parser.add_argument('--a-db', type=Path)
    parser.add_argument('--b-db', type=Path)
    parser.add_argument('--port', type=int, required=True)
    parser.add_argument('--key', required=True)
    args = parser.parse_args()
    key = args.key.encode('utf-8')
    if args.role == 'review':
        if args.db is not None or args.a_db is None or args.b_db is None:
            parser.error('review requires --a-db and --b-db')
        context = ServiceContext('review', key, first=StationStore('A', args.a_db), second=StationStore('B', args.b_db))
    else:
        if args.db is None or args.a_db is not None or args.b_db is not None:
            parser.error('station service requires --db')
        context = ServiceContext(args.role, key, station=StationStore(args.role, args.db))
    try:
        server = serve(context, args.port)
    except (ValueError, DomainError, OSError, sqlite3.Error) as exc:
        parser.exit(1, f'{exc}\n')
    with server:
        print(f'{args.role} listening on 127.0.0.1:{server.server_port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
