import json
from pathlib import Path

import httpx
import pytest

from carrier_api.fmcsa.census import CensusClient
from carrier_api.fmcsa.models import CarrierRecord, ContactOption
from carrier_api.fmcsa.qcmobile import QCMobileClient
from carrier_api.fmcsa.service import CarrierVerifier
from tests.fakes import FakeClock

FIXTURES = Path(__file__).parents[1] / "fixtures" / "fmcsa"
QC_BASE = "https://mobile.fmcsa.dot.gov/qc/services"
CENSUS = "https://data.transportation.gov/resource/az4n-8mr2.json"
MC = "765432"
QC_URL = f"{QC_BASE}/carriers/docket-number/{MC}"


def fixture(name: str):
    return json.loads((FIXTURES / name).read_text())


class FakeRepo:
    def __init__(self, record: CarrierRecord | None = None, error: Exception | None = None) -> None:
        self.record = record
        self.error = error

    async def get(self, mc: str) -> CarrierRecord | None:
        if self.error:
            raise self.error
        return self.record


def ops_record(status: str = "active") -> CarrierRecord:
    return CarrierRecord(
        mc_number=MC, dot_number=1234567, legal_name="ACME FREIGHT LLC", contact_email="dispatch@acme.test",
        contact_phone="3125550199", contact_source="ops_verified", status=status, block_reason=None,
    )


@pytest.fixture
async def http():
    async with httpx.AsyncClient() as client:
        yield client


@pytest.fixture
def clock():
    return FakeClock()


def make(http, repo, clock) -> CarrierVerifier:
    return CarrierVerifier(QCMobileClient(QC_BASE, "web-key", http), CensusClient(CENSUS, http), repo, clock)


async def test_verifier_eligible_with_census_contacts(respx_mock, http, clock):
    respx_mock.get(QC_URL).mock(return_value=httpx.Response(200, json=fixture("qc_eligible.json")))
    census = respx_mock.get(url__startswith=CENSUS).mock(return_value=httpx.Response(200, json=fixture("census_contact.json")))

    v = await make(http, FakeRepo(), clock).verify(MC)

    assert v.eligibility.eligible is True
    assert v.eligibility.reason_code == "ELIGIBLE"
    assert v.contacts == [
        ContactOption("email", "ops@example.com", "o***@example.com", "fmcsa_census"),
        ContactOption("sms", "8005550123", "ending in 0123", "fmcsa_census"),
    ]
    assert census.calls.last.request.url.params["dot_number"] == "1234567"
    assert v.existing_record is None


async def test_qcmobile_sends_web_key(respx_mock, http, clock):
    route = respx_mock.get(QC_URL).mock(return_value=httpx.Response(200, json=fixture("qc_eligible.json")))
    respx_mock.get(url__startswith=CENSUS).mock(return_value=httpx.Response(200, json=[]))
    await make(http, FakeRepo(), clock).verify(MC)
    assert route.calls.last.request.url.params["webKey"] == "web-key"


async def test_verifier_prefers_ops_verified_contacts(respx_mock, http, clock):
    respx_mock.get(QC_URL).mock(return_value=httpx.Response(200, json=fixture("qc_eligible.json")))
    census = respx_mock.get(url__startswith=CENSUS).mock(return_value=httpx.Response(200, json=fixture("census_contact.json")))

    v = await make(http, FakeRepo(ops_record()), clock).verify(MC)

    assert census.call_count == 0
    assert v.contacts == [
        ContactOption("email", "dispatch@acme.test", "d***@acme.test", "ops_verified"),
        ContactOption("sms", "3125550199", "ending in 0199", "ops_verified"),
    ]
    assert v.existing_record == ops_record()


async def test_verifier_fails_closed_when_fmcsa_down(respx_mock, http, clock):
    route = respx_mock.get(QC_URL).mock(return_value=httpx.Response(503))
    v = await make(http, FakeRepo(), clock).verify(MC)
    assert v.eligibility.eligible is False
    assert v.eligibility.reason_code == "FMCSA_UNAVAILABLE"
    assert v.contacts == []
    assert route.call_count == 3


async def test_verifier_fails_closed_on_network_error(respx_mock, http, clock):
    respx_mock.get(QC_URL).mock(side_effect=httpx.ConnectTimeout("boom"))
    v = await make(http, FakeRepo(), clock).verify(MC)
    assert v.eligibility.reason_code == "FMCSA_UNAVAILABLE"


async def test_verifier_caches_eligible_for_12h(respx_mock, http, clock):
    route = respx_mock.get(QC_URL).mock(return_value=httpx.Response(200, json=fixture("qc_eligible.json")))
    respx_mock.get(url__startswith=CENSUS).mock(return_value=httpx.Response(200, json=fixture("census_contact.json")))
    verifier = make(http, FakeRepo(), clock)
    await verifier.verify(MC)
    await verifier.verify(MC)
    assert route.call_count == 1
    assert verifier.cache_entries() == 1
    clock.advance(43201)
    await verifier.verify(MC)
    assert route.call_count == 2


async def test_verifier_caches_ineligible_for_1h(respx_mock, http, clock):
    route = respx_mock.get(QC_URL).mock(return_value=httpx.Response(200, json=fixture("qc_no_authority.json")))
    verifier = make(http, FakeRepo(), clock)
    await verifier.verify(MC)
    clock.advance(3599)
    await verifier.verify(MC)
    assert route.call_count == 1
    clock.advance(2)
    await verifier.verify(MC)
    assert route.call_count == 2


async def test_verifier_reads_blocklist_fresh_each_time(respx_mock, http, clock):
    route = respx_mock.get(QC_URL).mock(return_value=httpx.Response(200, json=fixture("qc_eligible.json")))
    respx_mock.get(url__startswith=CENSUS).mock(return_value=httpx.Response(200, json=fixture("census_contact.json")))
    repo = FakeRepo()
    verifier = make(http, repo, clock)
    assert (await verifier.verify(MC)).eligibility.eligible is True
    repo.record = ops_record(status="blocked")
    second = await verifier.verify(MC)
    assert second.eligibility.reason_code == "BLOCKED"
    assert second.contacts == []
    assert route.call_count == 1


async def test_repo_error_counts_as_no_record(respx_mock, http, clock):
    respx_mock.get(QC_URL).mock(return_value=httpx.Response(200, json=fixture("qc_eligible.json")))
    respx_mock.get(url__startswith=CENSUS).mock(return_value=httpx.Response(200, json=fixture("census_contact.json")))
    v = await make(http, FakeRepo(error=RuntimeError("twin down")), clock).verify(MC)
    assert v.eligibility.eligible is True
    assert v.contacts[0].source == "fmcsa_census"


async def test_census_failure_fails_closed_like_fmcsa_down(respx_mock, http, clock):
    # An unreachable contact lookup is an outage, not "no contact on file" (which queues a data fix).
    respx_mock.get(QC_URL).mock(return_value=httpx.Response(200, json=fixture("qc_eligible.json")))
    respx_mock.get(url__startswith=CENSUS).mock(return_value=httpx.Response(500))
    v = await make(http, FakeRepo(), clock).verify(MC)
    assert v.eligibility.eligible is False
    assert v.eligibility.reason_code == "FMCSA_UNAVAILABLE"
    assert v.contacts == []


def census_record() -> CarrierRecord:
    """A carrier row whose contacts came from an earlier census lookup."""
    return CarrierRecord(
        mc_number=MC, dot_number=1234567, legal_name="ACME FREIGHT LLC", contact_email="ops@example.com",
        contact_phone="8005550123", contact_source="fmcsa_census", status="active", block_reason=None,
    )


async def test_census_failure_falls_back_to_the_last_census_contact_in_twin(respx_mock, http, clock):
    respx_mock.get(QC_URL).mock(return_value=httpx.Response(200, json=fixture("qc_eligible.json")))
    respx_mock.get(url__startswith=CENSUS).mock(return_value=httpx.Response(429))
    v = await make(http, FakeRepo(census_record()), clock).verify(MC)
    assert v.eligibility.eligible is True
    assert [(c.channel, c.destination, c.source) for c in v.contacts] == [
        ("email", "ops@example.com", "fmcsa_census"), ("sms", "8005550123", "fmcsa_census"),
    ]


async def test_census_answers_are_cached_per_dot_number(respx_mock, http, clock):
    respx_mock.get(QC_URL).mock(return_value=httpx.Response(200, json=fixture("qc_eligible.json")))
    census = respx_mock.get(url__startswith=CENSUS).mock(
        return_value=httpx.Response(200, json=fixture("census_contact.json"))
    )
    verifier = make(http, FakeRepo(), clock)
    await verifier.verify(MC)
    clock.advance(3600)
    second = await verifier.verify(MC)
    assert census.call_count == 1  # the census throttles shared IPs: don't ask again for the same carrier
    assert second.contacts[0].destination == "ops@example.com"
    clock.advance(43201)
    await verifier.verify(MC)
    assert census.call_count == 2


async def test_census_without_a_row_yields_no_contacts(respx_mock, http, clock):
    respx_mock.get(QC_URL).mock(return_value=httpx.Response(200, json=fixture("qc_eligible.json")))
    respx_mock.get(url__startswith=CENSUS).mock(return_value=httpx.Response(200, json=[]))
    v = await make(http, FakeRepo(), clock).verify(MC)
    assert v.eligibility.eligible is True
    assert v.contacts == []


async def test_unknown_mc_returns_not_found(respx_mock, http, clock):
    respx_mock.get(QC_URL).mock(return_value=httpx.Response(200, json=fixture("qc_empty.json")))
    v = await make(http, FakeRepo(), clock).verify(MC)
    assert v.eligibility.reason_code == "NOT_FOUND"
    assert v.eligibility.eligible is False
