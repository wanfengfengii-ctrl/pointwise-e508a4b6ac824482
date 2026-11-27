import json

from tests.support import Fleet, PLATE_B, ROUND


def main():
    with Fleet() as fleet:
        fleet.open(5)
        proof_a = fleet.proof()
        proof_b = fleet.proof(plate=PLATE_B, target=4)
        assert (proof_a['per_sheet'], proof_a['sheets'], proof_b['per_sheet'], proof_b['sheets']) == (4, 2, 4, 1)
        ticket_b = fleet.issue(proof_b, 'b-one')
        old_ticket = fleet.issue(proof_a, 'a-two')
        first = fleet.redeem(ticket_b, 'first')['impression']
        assert (first['first_sheet'], first['last_sheet']) == (1, 1)
        status, rejected = fleet.request('A', 'dispatch', round_id=ROUND, source='A', destination='B', handoff_id='H3', sheets=3)
        assert (status, rejected['error']['code']) == (409, 'INSUFFICIENT')
        manifest = fleet.dispatch('H2', 2)
        held = fleet.close_round()
        assert (held['status'], held['transit_sheets'], fleet.balance('B')['available_sheets']) == ('pending', 2, 0)
        fleet.stop('A')
        status, body = fleet.request('B', 'receive', discard=True, round_id=ROUND, station='B', manifest=manifest)
        assert (status, body) == (200, None)
        fleet.restart('B')
        receipt = fleet.receive(manifest)['receipt']
        assert receipt['sheets'] == fleet.balance('B')['available_sheets'] == 2
        destination_ticket = fleet.issue(proof_a, 'new-a', 'B')
        destination = fleet.redeem(destination_ticket, 'destination', 'B')['impression']
        assert (destination['first_sheet'], destination['last_sheet']) == (1, 2)
        fleet.start('A')
        late = fleet.redeem(old_ticket, 'late')
        assert fleet.redeem(old_ticket, 'late') == late
        assert (late['impression']['first_sheet'], late['impression']['last_sheet']) == (2, 3)
        snapshot = fleet.close_round()
        assert (snapshot['status'], snapshot['actual_sheets'], snapshot['available_sheets']) == ('sealed', 5, 0)
        assert [snapshot['stations'][station]['balance']['actual_sheets'] for station in ('A', 'B')] == [3, 2]
        assert [(item['plate']['plate_id'], item['sheets']) for item in snapshot['plate_totals']] == [('A', 4), ('B', 1)]
        fleet.restart('review')
        fleet.open(5)
        assert fleet.lookup('review', 'closeout', 'shift') == snapshot
        print(json.dumps(snapshot, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
