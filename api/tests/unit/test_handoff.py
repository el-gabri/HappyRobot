from carrier_api.booking.handoff import HandoffService
from carrier_api.calls.state import CallStore
from tests.fakes import FakeClock, RecordingWriter

ROSTER = ["Dana Whitfield", "Marcus Lee", "Priya Patel"]


async def test_handoff_round_robin_and_row():
    clock, writer = FakeClock(), RecordingWriter()
    state = CallStore(writer, clock).get_or_create("r1", "production", None)
    state.mc_number, state.carrier_name = "765432", "ACME FREIGHT LLC"
    state.agreed_load_id, state.agreed_rate, state.booking_ref = "LD09001", 2300, "BR1"
    service = HandoffService(writer, clock, ROSTER)

    reps = [(await service.create(state, "booking_confirmation", None)).rep_name for _ in range(4)]
    assert reps == ["Dana Whitfield", "Marcus Lee", "Priya Patel", "Dana Whitfield"]

    callback = await service.create(state, "callback", "TMS down during search")
    assert callback.rep_name is None
    assert callback.kind == "callback"

    rows = writer.rows("handoffs")
    assert len(rows) == 5
    first = rows[0]
    assert (first["kind"], first["status"], first["rep_name"]) == ("booking_confirmation", "waiting", "Dana Whitfield")
    assert (first["call_id"], first["load_id"], first["mc_number"], first["carrier_name"]) == (
        "r1", "LD09001", "765432", "ACME FREIGHT LLC",
    )
    assert (first["agreed_rate"], first["booking_ref"]) == (2300, "BR1")
    assert rows[-1]["notes"] == "TMS down during search"
    assert all(op[0] == "insert" and op[1] == "handoffs" for op in writer.critical if op[1] == "handoffs")
