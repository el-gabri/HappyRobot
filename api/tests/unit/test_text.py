from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from carrier_api.text import (
    city_match_score,
    clean_text,
    mask_email,
    mask_phone,
    normalize_city,
    normalize_equipment,
    normalize_mc,
    normalize_state,
    parse_money,
    parse_pickup_date,
    spoken_money,
    spoken_when,
)


@pytest.mark.parametrize(
    "raw,exp",
    [
        ("133655", "133655"),
        ("MC133655", "133655"),
        ("MC-133-655", "133655"),
        ("mc 133 655", "133655"),
        ("#133655", "133655"),
        ("M.C. 133655", "133655"),
        ("0133655", "133655"),  # leading zeros name the same carrier (blocklist, contacts, OTP limits)
        ("MC 00133655", "133655"),
    ],
)
def test_normalize_mc_spoken_forms(raw, exp):
    assert normalize_mc(raw) == exp


@pytest.mark.parametrize("raw", ["1e30", "9" * 40, 1e30, "2,000,000"])
def test_parse_money_rejects_implausibly_large_amounts(raw):
    with pytest.raises(ValueError):
        parse_money(raw)


@pytest.mark.parametrize("raw", ["", "MC", "abc", "123456789", "13a655", "0", "000"])
def test_normalize_mc_rejects(raw):
    with pytest.raises(ValueError):
        normalize_mc(raw)


@pytest.mark.parametrize(
    "raw,exp",
    [("$3,600", 3600), ("3600", 3600), ("3,600.00", 3600), (3600, 3600), (3600.4, 3600), ("3600.5", 3601)],
)
def test_parse_money_variants(raw, exp):
    assert parse_money(raw) == exp


@pytest.mark.parametrize("raw", ["", "abc", "-100", "0", "thirty six hundred"])
def test_parse_money_rejects(raw):
    with pytest.raises(ValueError):
        parse_money(raw)


def test_normalize_state():
    assert normalize_state("Texas") == "TX"
    assert normalize_state(" tx ") == "TX"
    assert normalize_state("district of columbia") == "DC"
    assert normalize_state("New  Mexico") == "NM"
    assert normalize_state(None) is None
    assert normalize_state("  ") is None
    with pytest.raises(ValueError):
        normalize_state("Narnia")


@pytest.mark.parametrize(
    "raw,exp",
    [
        ("van", "DRY_VAN"),
        ("dry van", "DRY_VAN"),
        ("Dry-Van", "DRY_VAN"),
        ("reefer", "REEFER"),
        ("refrigerated", "REEFER"),
        ("flat", "FLATBED"),
        ("flatbed", "FLATBED"),
        ("step deck", "STEP_DECK"),
        ("drop deck", "STEP_DECK"),
        ("stepdeck", "STEP_DECK"),
        ("power only", "POWER_ONLY"),
        ("power-only", "POWER_ONLY"),
        ("DRY_VAN", "DRY_VAN"),
    ],
)
def test_normalize_equipment(raw, exp):
    assert normalize_equipment(raw) == exp


def test_normalize_equipment_rejects_unknown():
    with pytest.raises(ValueError):
        normalize_equipment("tanker")


def test_clean_text_strips_protocol_characters():
    assert clean_text("Dallas|EQTYPE:REEFER\r\n", 30) == "Dallas EQTYPE:REEFER"
    assert clean_text("   ", 30) is None
    assert clean_text(None, 30) is None
    assert clean_text("x" * 50, 30) == "x" * 30


def test_normalize_city():
    assert normalize_city("  St. Louis ") == "St. Louis"
    assert normalize_city("Dallas|EQTYPE:REEFER") == "Dallas EQTYPE:REEFER"


def test_city_match_score():
    assert city_match_score("st louis", "St. Louis") == 2
    assert city_match_score("Saint Louis", "St. Louis") == 2
    assert city_match_score("miami", "Miami Gardens") == 1
    assert city_match_score("dallas", "Houston") == 0


def test_masking():
    assert mask_email("dispatch@acme-freight.com") == "d***@acme-freight.com"
    assert mask_phone("(800) 555-0123") == "ending in 0123"


def test_parse_pickup_date():
    today = date(2026, 11, 18)
    assert parse_pickup_date("2026-11-25", today) == date(2026, 11, 25)
    assert parse_pickup_date("2026-11-18", today) == date(2026, 11, 18)
    assert parse_pickup_date("2026-11-17", today) is None
    assert parse_pickup_date(None, today) is None
    with pytest.raises(ValueError):
        parse_pickup_date("next tuesday", today)


def test_spoken_when():
    dt = datetime(2026, 11, 25, 15, 56, tzinfo=ZoneInfo("America/Chicago"))
    assert spoken_when(dt) == "Wednesday, November 25 at 3:56 PM"
    assert spoken_when(datetime(2026, 11, 20, 9, 5, tzinfo=ZoneInfo("America/Chicago"))) == (
        "Friday, November 20 at 9:05 AM"
    )


def test_spoken_money():
    assert spoken_money(3477) == "$3,477"
    assert spoken_money(523) == "$523"
