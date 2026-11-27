from tests.support import PLATE_A, PLATE_B, ROUND, WorkshopCase, scenario


class RoundTests(WorkshopCase):
    def test_handoff_closeout(self):
        self.fleet.open(3)
        proof_a = self.fleet.proof(plate=PLATE_A, target=4)
        proof_b = self.fleet.proof(plate=PLATE_B, target=4)
        ticket_a = self.fleet.issue(proof_a, 'first-a')
        pressed_a = self.fleet.redeem(ticket_a, 'press-a')
        manifest = self.fleet.dispatch('clear', 2)
        received = self.fleet.receive(manifest)
        ticket_b = self.fleet.issue(proof_b, 'first-b', 'B')
        pending = self.fleet.close_round()
        self.assertEqual((pending['status'], pending['actual_sheets'], pending['pending_sheets']), ('pending', 1, 1))
        self.assertEqual(pending['stations']['B']['pending_tickets'][0]['ticket_id'], ticket_b['ticket_id'])
        self.assertEqual(self.fleet.lookup('review', 'closeout', 'shift')['status'], 'pending')
        pressed_b = self.fleet.redeem(ticket_b, 'press-b', 'B')
        snapshot = self.fleet.close_round()
        self.assertEqual(snapshot['status'], 'sealed')
        self.assertEqual(snapshot['stations']['A']['impressions'], [pressed_a['impression']])
        self.assertEqual(snapshot['stations']['B']['impressions'], [pressed_b['impression']])
        self.assertEqual(snapshot['plate_totals'], [
            {'plate': PLATE_A, 'sheets': 1, 'impressions': 1}, {'plate': PLATE_B, 'sheets': 1, 'impressions': 1},
        ])
        actual = {'A': snapshot['stations']['A']['balance']['actual_sheets'],
                  'B': snapshot['stations']['B']['balance']['actual_sheets'], 'total': snapshot['actual_sheets']}
        expected = {'A': 1, 'B': 1, 'total': 2}
        self.assertEqual(actual, expected)
        remaining = snapshot['stations']['B']['balance']['available_sheets']
        self.assertEqual(remaining, 1)
        self.assertEqual((snapshot['pending_sheets'], snapshot['transit_sheets'], snapshot['issues']), (0, 0, []))
        for role in ('A', 'B', 'review'):
            self.fleet.restart(role)
        self.fleet.open(3)
        self.assertEqual(self.fleet.lookup('review', 'closeout', 'shift'), snapshot)
        self.assertEqual(self.fleet.close_round(), snapshot)
        self.assertEqual(self.fleet.redeem(ticket_b, 'press-b', 'B'), pressed_b)
        self.assertEqual(self.fleet.dispatch('clear', 2), manifest)
        self.assertEqual(self.fleet.receive(manifest), received)
        self.assertEqual(self.fleet.issue(proof_b, 'first-b', 'B'), ticket_b)
        self.rejects('SEALED', 'B', 'issue', round_id=ROUND, station='B', proof_id=proof_b['proof_id'], request_id='new')
        self.rejects('SEALED', 'A', 'dispatch', round_id=ROUND, source='A', destination='B', handoff_id='new', sheets=1)
        self.rejects('SEALED', 'review', 'close', round_id=ROUND, close_id='new')
        self.rejects('CONFLICT', 'A', 'open', round_id=ROUND, station='A', initial_sheets=4)
        self.assertEqual(self.fleet.lookup('review', 'closeout', 'shift'), snapshot)
        scenario('V8', {'initial_a': 3, 'initial_b': 0, 'dispatched': 2, 'printed': [1, 1]},
                 expected, actual, {'remaining_at_b': 1, 'reopen_same': True},
                 {'remaining_at_b': remaining, 'reopen_same': self.fleet.lookup('review', 'closeout', 'shift') == snapshot},
                 ['press/journal.py', 'rounds/reconcile.py', 'rounds/closeout.py'],
                 '甲乙各一笔单张印次，乙实收的 2 张只为余额来源，乙用 1 张余 1 张')

    def test_waits_for_both_round_registrations(self):
        self.fleet.call('A', 'open', round_id=ROUND, station='A', initial_sheets=1)
        progress = self.fleet.close_round('before-b')
        self.assertEqual((progress['status'], progress['missing_stations']), ('pending', ['B']))
        self.assertEqual(self.fleet.lookup('review', 'closeout', 'before-b')['status'], 'pending')
        self.fleet.call('B', 'open', round_id=ROUND, station='B', initial_sheets=0)
        signed = self.fleet.close_round('after-b')
        self.assertEqual((signed['status'], signed['available_sheets']), ('sealed', 1))
        state = self.fleet.lookup('review', 'closeout', 'before-b')
        self.assertEqual((state['status'], state['signed_close_id']), ('superseded', 'after-b'))
