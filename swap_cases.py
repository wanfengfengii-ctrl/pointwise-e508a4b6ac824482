import json
import sys
from contextlib import contextmanager

from tests.support import Fleet, ROUND


PLATES = {
    "A": {"plate_id": "松纹", "width": 15, "height": 30},
    "B": {"plate_id": "水纹", "width": 16, "height": 25},
}


def prepare(fleet):
    fleet.open(2, 1)
    pair = {}
    for role, plate in PLATES.items():
        proof = fleet.proof(role=role, plate=plate, target=4)
        pair[role] = fleet.issue(proof, "pair", role)
        assert pair[role]["sheets"] == 1
    proof = fleet.proof(plate={**PLATES["A"], "plate_id": "练习纹"}, target=4)
    ordinary = fleet.issue(proof, "ordinary")
    return pair, ordinary


@contextmanager
def away(fleet, role):
    fleet.stop(role)
    store = fleet.a if role == "A" else fleet.b
    hidden = store.path.with_suffix(".away")
    store.path.rename(hidden)
    try:
        yield
    finally:
        hidden.rename(store.path)
        fleet.start(role)


def swap_body(pair):
    return {"round_id": ROUND, "swap_id": "crossed-plates",
            "tickets": {role: ticket["ticket_id"] for role, ticket in pair.items()}}


def deliver(fleet, role, pair, evidence=None):
    payload = swap_body(pair)
    if evidence is not None:
        payload["evidence"] = evidence
    result = fleet.call(role, "swap", **payload)
    for name in ("round_id", "swap_id", "tickets"):
        assert result[name] == payload[name], result
    assert result["status"] in {"pending", "swapped", "rejected"}, result
    assert isinstance(result["evidence"], str) and result["evidence"], result
    return result


def finish(fleet, pair, replies):
    role = "A" if "B" in replies else "B"
    seen = set()
    while len(replies) < 2 or any(r["status"] == "pending" for r in replies.values()):
        other = "B" if role == "A" else "A"
        evidence = replies[other]["evidence"]
        step = (role, evidence, replies.get(role, {}).get("evidence"))
        assert step not in seen, replies
        seen.add(step)
        if replies[other]["status"] == "pending":
            replies[role] = deliver(fleet, role, pair, evidence)
        else:
            with away(fleet, other):
                replies[role] = deliver(fleet, role, pair, evidence)
                assert replies[role]["status"] == replies[other]["status"], replies
                fleet.restart(role)
                assert deliver(fleet, role, pair) == replies[role], replies
        role = other
    assert replies["A"]["status"] == replies["B"]["status"], replies
    return replies["A"]["status"]


def wait_for_result(fleet, ticket):
    request = {"round_id": ROUND, "station": "A", "ticket_id": ticket["ticket_id"],
               "request_id": "first-press"}
    status, body = fleet.request("A", "redeem", **request)
    assert (status, body["error"]["code"]) == (409, "SWAP_PENDING"), body
    assert fleet.lookup("A", "receipt", ticket["ticket_id"])["status"] == "pending"


def seal(fleet, results, ordinary):
    report = fleet.close_round("swap-shift")
    assert report["status"] == "sealed" and report["actual_sheets"] == 3, report
    for role, result in results.items():
        expected = [result["impression"]]
        if role == "A":
            expected.append(ordinary["impression"])
        actual = report["stations"][role]["impressions"]
        assert sorted(actual, key=lambda row: row["ticket_id"]) == sorted(
            expected, key=lambda row: row["ticket_id"]), actual
    totals = {row["plate"]["plate_id"]: row["sheets"] for row in report["plate_totals"]}
    assert totals == {"松纹": 1, "水纹": 1, "练习纹": 1}, totals
    fleet.restart("review")
    assert fleet.lookup("review", "closeout", "swap-shift") == report
    return report


def ordinary_case():
    with Fleet() as fleet:
        pair, ordinary = prepare(fleet)
        results = {role: fleet.redeem(ticket, "first-press", role) for role, ticket in pair.items()}
        for role, entry in results.items():
            assert entry["impression"]["plate"] == PLATES[role], entry
        return seal(fleet, results, fleet.redeem(ordinary, "ordinary-press"))


def press_before_swap(fleet, role, ticket):
    status, response = fleet.request(role, "redeem", discard=True, round_id=ROUND,
                                     station=role, ticket_id=ticket["ticket_id"],
                                     request_id="first-press")
    assert (status, response) == (200, None)
    return fleet.lookup(role, "press_request", "first-press")


def reject_case(first):
    with Fleet() as fleet:
        fleet.stop("review")
        pair, ordinary = prepare(fleet)
        if first == "A":
            original = press_before_swap(fleet, first, pair[first])
            initial = deliver(fleet, "A", pair)
        else:
            initial = deliver(fleet, "A", pair)
            assert initial["status"] == "pending", initial
            original = press_before_swap(fleet, first, pair[first])
            wait_for_result(fleet, pair["A"])
        fleet.restart(first)
        assert finish(fleet, pair, {"A": initial}) == "rejected"
        results = {role: fleet.redeem(ticket, "first-press", role) for role, ticket in pair.items()}
        assert results[first] == original
        for role, entry in results.items():
            assert entry["impression"]["plate"] == PLATES[role], entry
        fleet.start("review")
        return seal(fleet, results, fleet.redeem(ordinary, "ordinary-press"))


def swapped_case():
    with Fleet() as fleet:
        fleet.stop("review")
        pair, ordinary = prepare(fleet)
        with away(fleet, "B"):
            initial = deliver(fleet, "A", pair)
            assert initial["status"] == "pending", initial
            fleet.restart("A")
            wait_for_result(fleet, pair["A"])
            other = fleet.redeem(ordinary, "ordinary-press")
            changed = swap_body({**pair, "A": ordinary})
            status, body = fleet.request("A", "swap", **changed)
            assert (status, body["error"]["code"]) == (409, "CONFLICT"), body
        with away(fleet, "A"):
            payload = {**swap_body(pair), "evidence": initial["evidence"]}
            assert fleet.request("B", "swap", discard=True, **payload) == (200, None)
            fleet.restart("B")
            second = deliver(fleet, "B", pair, initial["evidence"])
        replies = {"A": initial, "B": second}
        assert finish(fleet, pair, replies) == "swapped"
        results = {}
        for role, peer in (("A", "B"), ("B", "A")):
            with away(fleet, peer):
                assert deliver(fleet, role, pair, replies[peer]["evidence"]) == replies[role]
                ticket = pair[role]
                result = fleet.redeem(ticket, "first-press", role)
                fleet.restart(role)
                assert fleet.redeem(ticket, "first-press", role) == result
                assert fleet.lookup(role, "receipt", ticket["ticket_id"]) == result
                old = fleet.lookup(role, "ticket", ticket["ticket_id"])
                assert all(old[key] == value for key, value in ticket.items()), old
                assert fleet.issue({"proof_id": ticket["proof_id"]}, "pair", role) == ticket
                row = result["impression"]
                expected = {"plate": PLATES[peer], "proof_id": pair[peer]["proof_id"],
                            "ticket_id": ticket["ticket_id"], "sheets": 1,
                            "source_ticket_id": pair[peer]["ticket_id"],
                            "swap_id": "crossed-plates"}
                assert all(row.get(k) == v for k, v in expected.items()), row
                assert fleet.lookup(role, "impression", row["impression_id"]) == row
                results[role] = result
        fleet.start("review")
        return seal(fleet, results, other)


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in {"baseline", "verify", "demo"}:
        raise SystemExit("usage: python3 -B swap_cases.py baseline|verify|demo")
    mode = sys.argv[1]
    if mode == "baseline":
        print(json.dumps(ordinary_case(), ensure_ascii=False))
        return
    if mode == "demo":
        print(json.dumps(swapped_case(), ensure_ascii=False, indent=2))
        return
    reject_case("A")
    reject_case("B")
    swapped_case()


if __name__ == "__main__":
    main()
