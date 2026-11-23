import json
from pathlib import Path

import pytest

from carrier_api.fmcsa.eligibility import evaluate
from carrier_api.fmcsa.models import REASON_SAY_HINTS, CarrierRecord

FIXTURES = Path(__file__).parents[1] / "fixtures" / "fmcsa"


def carrier_from(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())["content"][0]["carrier"]


def record(status: str = "active") -> CarrierRecord:
    return CarrierRecord(
        mc_number="765432", dot_number=1234567, legal_name="ACME FREIGHT LLC", contact_email=None,
        contact_phone=None, contact_source=None, status=status, block_reason=None,
    )


@pytest.mark.parametrize(
    "fx,reason",
    [
        ("qc_eligible.json", "ELIGIBLE"),
        ("qc_no_authority.json", "NO_ACTIVE_AUTHORITY"),
        ("qc_out_of_service.json", "OUT_OF_SERVICE"),
    ],
)
def test_evaluate_fixtures(fx, reason):
    result = evaluate(carrier_from(fx), None)
    assert result.reason_code == reason
    assert result.eligible is (reason == "ELIGIBLE")
    assert result.legal_name == "ACME FREIGHT LLC"
    assert result.dot_number == 1234567


def test_evaluate_edge_rules():
    base = carrier_from("qc_eligible.json")
    assert evaluate({**base, "allowedToOperate": "N"}, None).reason_code == "NOT_AUTHORIZED"
    assert evaluate({**base, "statusCode": "I"}, None).reason_code == "INACTIVE"
    assert evaluate(None, None).reason_code == "NOT_FOUND"
    assert evaluate(base, record("blocked")).reason_code == "BLOCKED"
    assert evaluate(None, record("blocked")).reason_code == "BLOCKED"
    contract_only = {**base, "commonAuthorityStatus": "N", "contractAuthorityStatus": "A"}
    assert evaluate(contract_only, None).reason_code == "ELIGIBLE"
    no_status = {key: value for key, value in base.items() if key != "statusCode"}
    assert evaluate(no_status, None).reason_code == "ELIGIBLE"


def test_reason_say_hints_exact_copy():
    assert REASON_SAY_HINTS["ELIGIBLE"].format(legal_name="ACME FREIGHT LLC") == "Thanks, I've got ACME FREIGHT LLC."
    assert REASON_SAY_HINTS["NO_ACTIVE_AUTHORITY"] == (
        "FMCSA doesn't show active operating authority for that MC, so I can't book you on a load today. "
        "Once that's updated, give us a call back."
    )
    assert REASON_SAY_HINTS["NOT_AUTHORIZED"] == REASON_SAY_HINTS["INACTIVE"] == REASON_SAY_HINTS["NO_ACTIVE_AUTHORITY"]
    assert REASON_SAY_HINTS["FMCSA_UNAVAILABLE"] == (
        "I can't reach FMCSA to verify right now. I'll have a rep call you back shortly."
    )
