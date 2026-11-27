from tests.support import PLATE_A, PLATE_B, ROUND, STOCK, WorkshopCase, scenario


class LayoutTests(WorkshopCase):
    def test_rotated_proof(self):
        self.fleet.open(3)
        proof = self.fleet.proof()
        ticket = self.fleet.issue(proof, 'layout')
        actual = {'orientation': proof['orientation'], 'per_sheet': proof['per_sheet'], 'sheets': proof['sheets']}
        expected = {'orientation': 'rotated', 'per_sheet': 4, 'sheets': 2}
        downstream = {'ticket_sheets': ticket['sheets'], 'available': self.fleet.balance('A')['available_sheets']}
        self.assertEqual(actual, expected)
        self.assertEqual(downstream, {'ticket_sheets': 2, 'available': 1})
        self.assertEqual(ticket['proof_id'], proof['proof_id'])
        scenario('V1', {'stock': STOCK, 'plate': PLATE_A, 'target': 5, 'gap': 0}, expected, actual,
                 {'ticket_sheets': 2, 'available': 1}, downstream,
                 ['layout/fit.py', 'layout/proof.py', 'tickets/issue.py'],
                 '原向 4×1，转向 2×2，同值选转向，5 件用 2 张，甲初值 3 张余 1 张')

    def test_open_retry_and_conflict(self):
        self.fleet.open(3)
        first = self.fleet.call('A', 'open', round_id=ROUND, station='A', initial_sheets=3)
        ticket = self.fleet.issue(self.fleet.proof(), 'kept')
        self.assertEqual(self.fleet.call('A', 'open', round_id=ROUND, station='A', initial_sheets=3), first)
        self.rejects('CONFLICT', 'A', 'open', round_id=ROUND, station='A', initial_sheets=4)
        self.assertEqual(self.fleet.balance('A')['initial_sheets'], 3)
        self.assertEqual(self.fleet.lookup('A', 'ticket', ticket['ticket_id'])['sheets'], 2)
        self.assertEqual(self.fleet.balance('B')['initial_sheets'], 0)

    def test_strict_rotation_and_exact_multiple(self):
        self.fleet.open(3)
        stock = {**STOCK, 'width': 56, 'height': 34}
        partial = self.fleet.proof(stock=stock, plate=PLATE_B, target=7)
        exact = self.fleet.proof(stock=stock, plate=PLATE_B, target=4)
        self.assertEqual((partial['orientation'], partial['columns'], partial['rows']), ('rotated', 2, 2))
        self.assertEqual((partial['per_sheet'], partial['sheets'], exact['per_sheet'], exact['sheets']), (4, 2, 4, 1))
        self.assertEqual(self.fleet.issue(partial, 'seven')['sheets'], 2)
        self.assertEqual(self.fleet.balance('A')['available_sheets'], 1)
        self.assertEqual(self.fleet.issue(exact, 'four')['sheets'], 1)
        self.assertEqual(self.fleet.balance('A')['available_sheets'], 0)

    def test_spacing_and_margins(self):
        self.fleet.open(2)
        stock = {'width': 39, 'height': 20, 'left': 2, 'right': 2, 'top': 2, 'bottom': 2}
        plate = {'plate_id': 'square', 'width': 16, 'height': 16}
        proof = self.fleet.proof(stock=stock, plate=plate, gap=3, target=3)
        self.assertEqual((proof['columns'], proof['rows'], proof['sheets']), (2, 1, 2))
        self.assertEqual(self.fleet.issue(proof, 'spacing')['sheets'], 2)

    def test_issue_retry_and_insufficient(self):
        self.fleet.open(2)
        proof = self.fleet.proof()
        ticket = self.fleet.issue(proof, 'try')
        one = self.fleet.proof(target=4)
        self.assertEqual(self.fleet.issue(proof, 'try'), ticket)
        self.rejects('CONFLICT', 'A', 'issue', round_id=ROUND, station='A', proof_id=one['proof_id'], request_id='try')
        self.rejects('INSUFFICIENT', 'A', 'issue', round_id=ROUND, station='A', proof_id=one['proof_id'], request_id='later')
        self.assertEqual(self.fleet.balance('A')['pending_sheets'], 2)
        self.assertEqual(self.fleet.balance('A')['available_sheets'], 0)
        self.fleet.dispatch if False else None
        self.assertEqual(self.fleet.issue(proof, 'try'), ticket)

    def test_no_fit(self):
        self.fleet.open(2)
        stock = {**STOCK, 'width': 20, 'height': 20}
        plate = {'plate_id': 'large', 'width': 30, 'height': 30}
        status, body = self.fleet.request('A', 'proof', round_id=ROUND, stock=stock, plate=plate, gap=0, target=1)
        self.assertEqual((status, body['error']['code']), (422, 'NO_FIT'))
        self.assertNotIn('result', body)
        self.rejects('NO_FIT', 'A', 'proof', round_id=ROUND, stock={**stock, 'left': 20}, plate=PLATE_A, gap=0, target=1)
        self.rejects('INVALID_PROOF', 'A', 'issue', round_id=ROUND, station='A', proof_id='missing', request_id='bad')
        available = self.fleet.balance('A')['available_sheets']
        self.assertEqual(available, 2)
        scenario('V2', {'stock': stock, 'plate': plate, 'target': 1, 'gap': 0},
                 'NO_FIT', body['error']['code'], 2, available,
                 ['layout/stock.py', 'layout/fit.py', 'tickets/issue.py'],
                 '30 毫米正方形在 20 毫米正方形内无位置，原 2 张额度保持')

    def test_invalid_and_foreign_round_proof(self):
        self.fleet.open(2)
        proof = self.fleet.proof()
        another = 'workshop-2'
        self.fleet.open(2, round_id=another)
        self.rejects('WRONG_ROUND', 'A', 'issue', round_id=another, station='A', proof_id=proof['proof_id'], request_id='second')
        self.rejects('INVALID_PROOF', 'A', 'issue', round_id=ROUND, station='A', proof_id=proof['proof_id'] + '0', request_id='altered')
        self.assertEqual(self.fleet.balance('A', another)['available_sheets'], 2)
        fresh = self.fleet.proof(round_id=another)
        result = self.fleet.issue(fresh, 'second', round_id=another)
        self.assertEqual((result['round_id'], result['sheets']), (another, 2))
        self.assertEqual(self.fleet.balance('A', another)['available_sheets'], 0)

    def test_invalid_inputs(self):
        self.fleet.open(2)
        for changed in ({'target': None}, {'gap': True}, {'stock': {'width': 70}}, {'plate': {**PLATE_A, 'height': 0}}):
            data = {'round_id': ROUND, 'stock': STOCK, 'plate': PLATE_A, 'gap': 0, 'target': 5, **changed}
            with self.subTest(changed=changed):
                self.rejects('INVALID_INPUT', 'A', 'proof', **data)
        self.assertEqual(self.fleet.balance('A')['available_sheets'], 2)
