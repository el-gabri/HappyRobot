"""Whether a carrier may be booked: FMCSA authority plus the brokerage's block list."""

from carrier_api.fmcsa.models import CarrierRecord, Eligibility


def evaluate(carrier: dict | None, record: CarrierRecord | None) -> Eligibility:
    legal_name = (carrier or {}).get("legalName") or (record.legal_name if record else None)
    dot = (carrier or {}).get("dotNumber") or (record.dot_number if record else None)

    def result(eligible: bool, reason: str) -> Eligibility:
        return Eligibility(eligible, reason, legal_name, int(dot) if dot else None, carrier)

    if record is not None and record.status == "blocked":
        return result(False, "BLOCKED")
    if carrier is None:
        return result(False, "NOT_FOUND")
    if carrier.get("allowedToOperate") != "Y":
        return result(False, "NOT_AUTHORIZED")
    status = carrier.get("statusCode")
    if status is not None and status != "A":
        return result(False, "INACTIVE")
    if carrier.get("oosDate"):
        return result(False, "OUT_OF_SERVICE")
    if "A" not in (carrier.get("commonAuthorityStatus"), carrier.get("contractAuthorityStatus")):
        return result(False, "NO_ACTIVE_AUTHORITY")
    return result(True, "ELIGIBLE")
