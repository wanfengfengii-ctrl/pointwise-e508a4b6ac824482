import http.client
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest

from rounds.http import ServiceContext, serve
from rounds.store import StationStore


ROUND = 'workshop-1'
KEY = b'local-press-fixture-key-0123456789'
STOCK = {'width': 70, 'height': 40, 'left': 0, 'right': 0, 'top': 0, 'bottom': 0}
PLATE_A = {'plate_id': 'A', 'width': 15, 'height': 30}
PLATE_B = {'plate_id': 'B', 'width': 16, 'height': 25}


def scenario(case_id, inputs, expected, actual, downstream_expected, downstream_actual, code_paths, oracle):
    print('POINTWISE_SCENARIO ' + json.dumps({
        'case_id': case_id, 'input': inputs, 'expected': expected, 'actual': actual,
        'downstream_expected': downstream_expected, 'downstream_actual': downstream_actual,
        'code_paths': code_paths, 'oracle': oracle,
    }, sort_keys=True, ensure_ascii=False))


class Fleet:
    def __init__(self):
        self.directory = TemporaryDirectory(prefix='relief-press-')
        root = Path(self.directory.name)
        self.a = StationStore('A', root / 'alpha.sqlite')
        self.b = StationStore('B', root / 'beta.sqlite')
        self.contexts = {
            'A': ServiceContext('A', KEY, station=self.a),
            'B': ServiceContext('B', KEY, station=self.b),
            'review': ServiceContext('review', KEY, first=self.a, second=self.b),
        }
        self.services = {}
        try:
            for role in ('A', 'B', 'review'):
                self.start(role)
        except BaseException:
            self.close()
            raise

    def start(self, role):
        if role in self.services:
            raise AssertionError(f'{role} is already running')
        server = serve(self.contexts[role])
        thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.01}, daemon=True)
        thread.start()
        self.services[role] = server, thread

    def stop(self, role):
        service = self.services.pop(role, None)
        if service is not None:
            server, thread = service
            server.shutdown()
            server.server_close()
            thread.join()

    def restart(self, role):
        self.stop(role)
        self.start(role)

    def close(self):
        for role in list(self.services):
            self.stop(role)
        self.directory.cleanup()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()

    def request(self, role, operation, *, discard=False, **payload):
        server, _ = self.services[role]
        connection = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=5)
        try:
            connection.request('POST', f'/{operation}', json.dumps(payload), {'Content-Type': 'application/json'})
            with connection.getresponse() as response:
                if discard:
                    # Result headers follow the commit. Give the caller no response body.
                    return response.status, None
                return response.status, json.loads(response.read())
        finally:
            connection.close()

    def call(self, role, operation, **payload):
        status, body = self.request(role, operation, **payload)
        if status != 200:
            raise AssertionError(f'{role} {operation} returned {status}: {body}')
        return body['result']

    def open(self, a, b=0, *, round_id=ROUND):
        for station, initial in (('A', a), ('B', b)):
            self.call(station, 'open', round_id=round_id, station=station, initial_sheets=initial)

    def proof(self, *, role='A', round_id=ROUND, stock=None, plate=None, gap=0, target=5):
        return self.call(role, 'proof', round_id=round_id, stock=STOCK if stock is None else stock,
                         plate=PLATE_A if plate is None else plate, gap=gap, target=target)

    def issue(self, proof, request_id, station='A', *, round_id=ROUND):
        return self.call(station, 'issue', round_id=round_id, station=station,
                         proof_id=proof['proof_id'], request_id=request_id)

    def redeem(self, ticket, request_id, station='A'):
        return self.call(station, 'redeem', round_id=ticket['round_id'], station=station,
                         ticket_id=ticket['ticket_id'], request_id=request_id)

    def dispatch(self, handoff_id, sheets):
        return self.call('A', 'dispatch', round_id=ROUND, source='A', destination='B',
                         handoff_id=handoff_id, sheets=sheets)['manifest']

    def receive(self, manifest):
        return self.call('B', 'receive', round_id=ROUND, station='B', manifest=manifest)

    def lookup(self, role, kind, number, *, round_id=ROUND):
        return self.call(role, 'lookup', round_id=round_id, kind=kind, id=number)

    def balance(self, station, round_id=ROUND):
        return self.lookup(station, 'balance', round_id, round_id=round_id)

    def close_round(self, close_id='shift'):
        return self.call('review', 'close', round_id=ROUND, close_id=close_id)


class WorkshopCase(unittest.TestCase):
    def setUp(self):
        self.fleet = Fleet()
        self.addCleanup(self.fleet.close)

    def rejects(self, code, role, operation, **payload):
        expected_status = {
            'INVALID_INPUT': 400, 'NOT_FOUND': 404, 'WRONG_STATION': 409, 'WRONG_ROUND': 409,
            'CONFLICT': 409, 'SEALED': 409, 'INSUFFICIENT': 409, 'SWAP_PENDING': 409,
            'NO_FIT': 422, 'INVALID_PROOF': 422, 'INVALID_MANIFEST': 422,
            'INVALID_SWAP_EVIDENCE': 422,
        }
        status, response = self.fleet.request(role, operation, **payload)
        self.assertEqual(status, expected_status[code], response)
        self.assertEqual(response['error']['code'], code, response)
