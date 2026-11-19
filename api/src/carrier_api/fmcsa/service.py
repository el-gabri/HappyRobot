"""Verify a carrier and decide where its verification code may be sent.

The code only ever goes to a contact on record — the brokerage's ops-verified
contact first, otherwise the carrier's FMCSA-registered contact — never to a
destination the caller dictates.
"""

import logging

from carrier_api.clock import Clock
from carrier_api.fmcsa.census import CensusClient, CensusUnavailable
from carrier_api.fmcsa.eligibility import evaluate
from carrier_api.fmcsa.models import (
    CarrierRecord,
    CarrierRepo,
    ContactOption,
    Eligibility,
    FmcsaUnavailable,
    VerifiedCarrier,
)
from carrier_api.fmcsa.qcmobile import QCMobileClient
from carrier_api.text import mask_email, mask_phone

log = logging.getLogger(__name__)


class CarrierVerifier:
    def __init__(
        self,
        qc: QCMobileClient,
        census: CensusClient,
        repo: CarrierRepo,
        clock: Clock,
        eligible_ttl_s: float = 43200,
        failure_ttl_s: float = 3600,
    ) -> None:
        self._qc = qc
        self._census = census
        self._repo = repo
        self._clock = clock
        self._eligible_ttl = eligible_ttl_s
        self._failure_ttl = failure_ttl_s
        self._cache: dict[str, tuple[dict | None, float]] = {}
        self._census_cache: dict[int, tuple[tuple[str | None, str | None], float]] = {}

    def cache_entries(self) -> int:
        return len(self._cache)

    async def verify(self, mc: str) -> VerifiedCarrier:
        record = await self._read_record(mc)
        try:
            carrier = await self._fmcsa_carrier(mc)
        except FmcsaUnavailable as exc:
            log.warning("FMCSA unavailable for MC %s: %s", mc, exc)
            eligibility = Eligibility(
                False,
                "FMCSA_UNAVAILABLE",
                record.legal_name if record else None,
                record.dot_number if record else None,
                None,
            )
            return VerifiedCarrier(eligibility, [], record)
        eligibility = evaluate(carrier, record)
        try:
            contacts = await self._contacts(record, eligibility) if eligibility.eligible else []
        except CensusUnavailable:
            # Without the contact lookup the call can't be verified: fail closed, like an FMCSA outage.
            unavailable = Eligibility(False, "FMCSA_UNAVAILABLE", eligibility.legal_name, eligibility.dot_number, None)
            return VerifiedCarrier(unavailable, [], record)
        return VerifiedCarrier(eligibility, contacts, record)

    async def _read_record(self, mc: str) -> CarrierRecord | None:
        # Read fresh every time so a block or contact change applies on the very next call.
        try:
            return await self._repo.get(mc)
        except Exception as exc:  # the carrier master is advisory; FMCSA is authoritative
            log.warning("carrier master lookup failed for MC %s: %s", mc, exc)
            return None

    async def _fmcsa_carrier(self, mc: str) -> dict | None:
        now = self._clock.monotonic()
        cached = self._cache.get(mc)
        if cached is not None:
            carrier, fetched_at = cached
            ttl = self._eligible_ttl if evaluate(carrier, None).eligible else self._failure_ttl
            if now - fetched_at <= ttl:
                return carrier
        carrier = await self._qc.by_mc(mc)
        self._cache[mc] = (carrier, now)
        return carrier

    async def _census_contact(self, dot_number: int, record: CarrierRecord | None) -> tuple[str | None, str | None]:
        """The carrier's FMCSA-registered (email, phone).

        Cached like an eligible FMCSA answer, because the census throttles shared egress IPs.
        During a census outage, the contact an earlier lookup saved in Twin is used; with none,
        CensusUnavailable propagates and the call fails closed.
        """
        now = self._clock.monotonic()
        cached = self._census_cache.get(dot_number)
        if cached is not None and now - cached[1] <= self._eligible_ttl:
            return cached[0]
        try:
            contact = await self._census.contact(dot_number)
        except CensusUnavailable:
            if record is not None and record.contact_source == "fmcsa_census" and (
                record.contact_email or record.contact_phone
            ):
                return record.contact_email, record.contact_phone
            raise
        self._census_cache[dot_number] = (contact, now)
        return contact

    async def _contacts(self, record: CarrierRecord | None, eligibility: Eligibility) -> list[ContactOption]:
        if record is not None and record.contact_source == "ops_verified" and (
            record.contact_email or record.contact_phone
        ):
            email, phone, source = record.contact_email, record.contact_phone, "ops_verified"
        elif eligibility.dot_number:
            email, phone = await self._census_contact(eligibility.dot_number, record)
            source = "fmcsa_census"
        else:
            return []
        options: list[ContactOption] = []
        if email:
            options.append(ContactOption("email", email, mask_email(email), source))
        if phone:
            options.append(ContactOption("sms", phone, mask_phone(phone), source))
        return options
