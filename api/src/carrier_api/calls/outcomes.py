"""Canonical call outcomes (stored in calls.outcome; drive the dashboard and KPIs)."""

from enum import StrEnum


class Outcome(StrEnum):
    booked_handed_off = "booked_handed_off"
    booked_pending_handed_off = "booked_pending_handed_off"
    negotiation_failed = "negotiation_failed"
    fmcsa_failed = "fmcsa_failed"
    fmcsa_unavailable = "fmcsa_unavailable"
    otp_failed = "otp_failed"
    otp_unavailable = "otp_unavailable"
    no_match = "no_match"
    tms_unavailable = "tms_unavailable"
    booking_failed = "booking_failed"
    carrier_declined = "carrier_declined"
    caller_hung_up = "caller_hung_up"
    other = "other"
