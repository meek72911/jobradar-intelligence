from datetime import date

from app.workers.sourcing import is_low_competition, normalize_company

TODAY = date(2026, 9, 11)


def test_small_team_qualifies():
    assert is_low_competition({"team_size": 45}) is True


def test_big_old_company_rejected():
    assert is_low_competition({"team_size": 5000}) is False


def test_recent_funding_qualifies_despite_size():
    assert (
        is_low_competition({"team_size": 900, "funding_date": "2026-09-10"}, TODAY)
        is True
    )


def test_stale_funding_rejected():
    assert is_low_competition({"team_size": 900, "funding_date": "2020-01-01"}) is False


def test_bad_date_does_not_crash():
    assert is_low_competition({"funding_date": "not-a-date"}) is False


def test_normalize_strips_name():
    c = normalize_company("  Acme ", "https://x", "greenhouse", source="yc")
    assert c["name"] == "Acme" and c["ats_type"] == "greenhouse"
