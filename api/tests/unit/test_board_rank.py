from datetime import date, datetime, timedelta

from carrier_api.tms.board import SearchQuery, rank
from carrier_api.tms.models import CHICAGO, Load

NOW = datetime(2026, 11, 18, 9, 0, tzinfo=CHICAGO)


def mk(load_id, *, orig_city="Chicago", orig_state="IL", dest_city="Dallas", dest_state="TX",
       hours=10.0, equipment="DRY_VAN", rate=1000, status="OPEN") -> Load:
    return Load(
        load_id=load_id, orig_city=orig_city, orig_state=orig_state, orig_zip="60601",
        dest_city=dest_city, dest_state=dest_state, dest_zip="75201",
        pickup_at=NOW + timedelta(hours=hours), equipment=equipment, rate=rate, miles=900, status=status,
    )


def test_rank_filters_equipment_state_status_and_past():
    loads = [
        mk("LD1"),
        mk("LD2", equipment="REEFER"),
        mk("LD3", orig_state="WI"),
        mk("LD4", status="BOOKED"),
        mk("LD5", hours=-1),
    ]
    ranked = rank(loads, SearchQuery(origin_state="IL", equipment="DRY_VAN"), NOW)
    assert [load.load_id for load in ranked] == ["LD1"]


def test_rank_orders_city_then_destination_then_pickup_then_rate():
    loads = [
        mk("A", hours=30, rate=1000),
        mk("B", dest_city="Houston", hours=2, rate=3000),
        mk("C", hours=5, rate=900),
        mk("D", orig_city="Joliet", hours=1, rate=5000),
        mk("E", hours=5, rate=1200),
    ]
    q = SearchQuery(origin_state="IL", equipment="DRY_VAN", origin_city="Chicago", dest_state="TX", dest_city="Dallas")
    assert [load.load_id for load in rank(loads, q, NOW)] == ["E", "C", "A"]


def test_rank_destination_state_only_beats_other_states():
    loads = [mk("WEST", dest_state="CA", dest_city="Fresno", hours=1), mk("TEX", dest_city="Austin", hours=40)]
    q = SearchQuery(origin_state="IL", equipment="DRY_VAN", dest_state="TX")
    assert [load.load_id for load in rank(loads, q, NOW)] == ["TEX", "WEST"]


def test_rank_prefers_pickup_closest_to_requested_date():
    loads = [mk("SOON", hours=2), mk("FRI", hours=48), mk("LATE", hours=120)]
    q = SearchQuery(origin_state="IL", equipment="DRY_VAN", pickup_date=date(2026, 11, 20))
    assert [load.load_id for load in rank(loads, q, NOW)][0] == "FRI"


def test_rank_returns_at_most_three():
    loads = [mk(f"LD{i}", hours=i + 1) for i in range(5)]
    assert len(rank(loads, SearchQuery(origin_state="IL", equipment="DRY_VAN"), NOW)) == 3
