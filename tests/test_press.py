from tests.support import PLATE_A, PLATE_B, ROUND, WorkshopCase, scenario


class PressTests(WorkshopCase):
    def test_regular_press(self):
        self.fleet.open(3)
        ticket = self.fleet.issue(self.fleet.proof(plate=PLATE_B, target=4), 'b')
        before = self.fleet.balance('A')
        result = self.fleet.redeem(ticket, 'press-b')
        impression = result['impression']
        self.assertEqual((impression['plate'], impression['ticket_id']), (PLATE_B, ticket['ticket_id']))
        self.assertEqual(impression['proof_id'], ticket['proof_id'])
        self.assertEqual(self.fleet.lookup('A', 'impression', impression['impression_id']), impression)
        self.assertEqual(self.fleet.lookup('A', 'receipt', ticket['ticket_id']), result)
        self.assertEqual(self.fleet.lookup('A', 'press_request', 'press-b'), result)
        after = self.fleet.balance('A')
        actual = [impression['sheets'], impression['first_sheet'], impression['last_sheet']]
        downstream = [before['available_sheets'], after['available_sheets'], after['pending_sheets'], after['actual_sheets']]
        self.assertEqual(actual, [1, 1, 1])
        self.assertEqual(downstream, [2, 2, 0, 1])
        scenario('V3', {'initial': 3, 'plate': PLATE_B, 'issued': 1}, [1, 1, 1], actual,
                 [2, 2, 0, 1], downstream,
                 ['press/execute.py', 'press/journal.py', 'rounds/balances.py'],
                 '首笔单张纸号为 1，1 张挂票变成 1 张实压，自由额度保持 2 张')

    def test_two_plates_and_sheet_order(self):
        self.fleet.open(3)
        first = self.fleet.issue(self.fleet.proof(plate=PLATE_A), 'first')
        second = self.fleet.issue(self.fleet.proof(plate=PLATE_B, target=4), 'second')
        earlier = self.fleet.redeem(first, 'old-plate')['impression']
        later = self.fleet.redeem(second, 'other-plate')['impression']
        self.assertEqual((earlier['plate'], earlier['proof_id']), (PLATE_A, first['proof_id']))
        self.assertEqual((later['plate'], later['proof_id']), (PLATE_B, second['proof_id']))
        self.assertEqual((earlier['first_sheet'], earlier['last_sheet'], later['first_sheet'], later['last_sheet']), (1, 2, 3, 3))
        self.assertEqual(self.fleet.lookup('A', 'impression', earlier['impression_id']), earlier)
        self.assertEqual(self.fleet.lookup('A', 'impression', later['impression_id']), later)
        self.assertEqual(self.fleet.balance('A')['actual_sheets'], 3)

    def test_reopen_receipt(self):
        self.fleet.open(2)
        proof = self.fleet.proof(target=4)
        first = self.fleet.issue(proof, 'a1')
        second = self.fleet.issue(proof, 'a2')
        self.assertEqual(self.fleet.lookup('A', 'receipt', first['ticket_id'])['status'], 'pending')
        self.rejects('NOT_FOUND', 'A', 'lookup', round_id=ROUND, kind='receipt', id='unknown')
        self.rejects('WRONG_STATION', 'B', 'redeem', round_id=ROUND, station='B', ticket_id=first['ticket_id'], request_id='wrong')
        status, dropped = self.fleet.request('A', 'redeem', discard=True, round_id=ROUND, station='A',
                                             ticket_id=first['ticket_id'], request_id='lost')
        self.assertEqual((status, dropped), (200, None))
        originally_saved = self.fleet.lookup('A', 'receipt', first['ticket_id'])
        self.fleet.restart('A')
        replay = self.fleet.redeem(first, 'lost')
        self.assertEqual(replay, originally_saved)
        self.rejects('CONFLICT', 'A', 'redeem', round_id=ROUND, station='A', ticket_id=second['ticket_id'], request_id='lost')
        progress = self.fleet.close_round()
        actual = {'original_receipt': replay == originally_saved, 'first_sheet': replay['impression']['first_sheet']}
        downstream = {'actual': progress['actual_sheets'], 'impressions': len(progress['stations']['A']['impressions'])}
        self.assertEqual(actual, {'original_receipt': True, 'first_sheet': 1})
        self.assertEqual(downstream, {'actual': 1, 'impressions': 1})
        scenario('V4', {'ticket_sheets': 1, 'drop_after_commit': True, 'restart': 'A'},
                 {'original_receipt': True, 'first_sheet': 1}, actual,
                 {'actual': 1, 'impressions': 1}, downstream,
                 ['press/intake.py', 'press/receipts.py', 'rounds/history.py'],
                 '同号只领取一次正式印次，另票的同号请求不印纸')
