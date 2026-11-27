from tests.support import KEY, PLATE_B, ROUND, WorkshopCase, scenario
from transfer.manifest import make_manifest


class HandoffTests(WorkshopCase):
    def test_preserve_issued_ticket(self):
        self.fleet.open(5)
        single = self.fleet.issue(self.fleet.proof(plate=PLATE_B, target=4), 'done')
        old = self.fleet.issue(self.fleet.proof(), 'old')
        self.fleet.redeem(single, 'first')
        before = self.fleet.balance('A')
        status, body = self.fleet.request('A', 'dispatch', round_id=ROUND, source='A', destination='B', handoff_id='H3', sheets=3)
        self.assertEqual((status, body.get('error', {}).get('code')), (409, 'INSUFFICIENT'))
        self.assertEqual(self.fleet.balance('A'), before)
        self.rejects('NOT_FOUND', 'review', 'lookup', round_id=ROUND, kind='handoff', id='H3')
        manifest = self.fleet.dispatch('H2', 2)
        self.assertEqual(self.fleet.dispatch('H2', 2), manifest)
        self.rejects('CONFLICT', 'A', 'dispatch', round_id=ROUND, source='A', destination='B', handoff_id='H2', sheets=1)
        self.assertEqual(self.fleet.balance('A')['available_sheets'], 0)
        late = self.fleet.redeem(old, 'late')
        self.assertEqual(self.fleet.redeem(old, 'late'), late)
        self.assertEqual(late['impression']['ticket_id'], old['ticket_id'])
        actual = {'three': body['error']['code'], 'dispatched': manifest['sheets']}
        balance = self.fleet.balance('A')
        downstream = {'late': late['impression']['sheets'], 'actual': balance['actual_sheets'], 'available': balance['available_sheets']}
        self.assertEqual(downstream, {'late': 2, 'actual': 3, 'available': 0})
        scenario('V5', {'initial': 5, 'actual': 1, 'pending': 2, 'attempt_sheets': [3, 2]},
                 {'three': 'INSUFFICIENT', 'dispatched': 2}, actual,
                 {'late': 2, 'actual': 3, 'available': 0}, downstream,
                 ['transfer/dispatch.py', 'rounds/balances.py', 'press/execute.py'],
                 '5 减实压 1 减承诺 2 得可转 2，原双张仍归甲台兑现')

    def test_in_transit(self):
        self.fleet.open(2)
        proof = self.fleet.proof()
        manifest = self.fleet.dispatch('held', 2)
        self.rejects('INSUFFICIENT', 'B', 'issue', round_id=ROUND, station='B', proof_id=proof['proof_id'], request_id='b-first')
        query = self.fleet.lookup('review', 'handoff', 'held')
        progress = self.fleet.close_round()
        actual = {'status': query['status'], 'destination_available': self.fleet.balance('B')['available_sheets'],
                  'close_status': progress['status'], 'in_transit': progress['transit_sheets']}
        expected = {'status': 'in_transit', 'destination_available': 0, 'close_status': 'pending', 'in_transit': 2}
        self.assertEqual(actual, expected)
        self.assertEqual(progress['in_transit'][0]['handoff_id'], 'held')
        self.assertEqual(self.fleet.lookup('review', 'closeout', 'shift')['status'], 'pending')
        self.fleet.receive(manifest)
        self.assertEqual(self.fleet.lookup('review', 'handoff', 'held')['status'], 'received')
        accepted = self.fleet.issue(proof, 'b-first', 'B')
        self.assertEqual(accepted['sheets'], 2)
        scenario('V6', {'dispatched': 2, 'delivery_held_at_first_check': True}, expected, actual,
                 2, accepted['sheets'], ['transfer/lookup.py', 'rounds/reconcile.py', 'tickets/issue.py'],
                 '在途的两张仅在乙实收后才能签给乙台学员')

    def test_offline_replay(self):
        self.fleet.open(2)
        self.fleet.open(0, round_id='other-round')
        proof = self.fleet.proof()
        manifest = self.fleet.dispatch('offline', 2)
        self.rejects('WRONG_STATION', 'A', 'receive', round_id=ROUND, station='A', manifest=manifest)
        self.rejects('WRONG_ROUND', 'B', 'receive', round_id='other-round', station='B', manifest=manifest)
        wrong_destination = make_manifest(KEY, ROUND, 'B', 'A', 'reverse', 2).result()
        self.rejects('WRONG_STATION', 'B', 'receive', round_id=ROUND, station='B', manifest=wrong_destination)
        self.rejects('INVALID_MANIFEST', 'B', 'receive', round_id=ROUND, station='B', manifest={**manifest, 'sheets': 1})
        self.assertEqual(self.fleet.balance('B')['received_sheets'], 0)
        self.fleet.stop('A')
        source = self.fleet.a.path
        disconnected = source.with_suffix('.offline')
        source.rename(disconnected)
        try:
            status, dropped = self.fleet.request('B', 'receive', discard=True, round_id=ROUND, station='B', manifest=manifest)
            self.assertEqual((status, dropped), (200, None))
            first_balance = self.fleet.balance('B')
            self.fleet.restart('B')
            replay = self.fleet.receive(manifest)
            self.assertEqual(self.fleet.balance('B'), first_balance)
            changed = make_manifest(KEY, ROUND, 'A', 'B', 'offline', 1).result()
            self.rejects('CONFLICT', 'B', 'receive', round_id=ROUND, station='B', manifest=changed)
            self.assertEqual(self.fleet.balance('B'), first_balance)
            ticket = self.fleet.issue(proof, 'next', 'B')
            self.fleet.redeem(ticket, 'b-print', 'B')
            self.rejects('INSUFFICIENT', 'B', 'issue', round_id=ROUND, station='B', proof_id=proof['proof_id'], request_id='overflow')
        finally:
            disconnected.rename(source)
            self.fleet.start('A')

        history = self.fleet.lookup('review', 'handoff', 'offline')
        self.assertEqual(history['receipt'], replay['receipt'])
        closeout = self.fleet.close_round()
        self.assertEqual(len(closeout['stations']['B']['impressions']), 1)
        actual = {'received': first_balance['received_sheets'], 'replayed_sheets': replay['receipt']['sheets']}
        downstream = {'actual': closeout['actual_sheets'], 'left': self.fleet.balance('B')['available_sheets']}
        self.assertEqual(actual, {'received': 2, 'replayed_sheets': 2})
        self.assertEqual(downstream, {'actual': 2, 'left': 0})
        scenario('V7', {'manifest_sheets': 2, 'source_unavailable': True, 'drop_after_commit': True, 'restart': 'B'},
                 {'received': 2, 'replayed_sheets': 2}, actual, {'actual': 2, 'left': 0}, downstream,
                 ['transfer/intake.py', 'transfer/lookup.py', 'tickets/issue.py'],
                 '首次与重投是同一正式移交，乙只能承诺并压印两张')
