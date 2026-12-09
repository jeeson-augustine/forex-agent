from datetime import date, datetime, timezone

from forex_agent.sessions import briefing_slot, due_session, london_ny_gap_hours


def utc(y, m, d, h, mi=0):
    return datetime(y, m, d, h, mi, tzinfo=timezone.utc)


def test_winter_times():
    # 9 Dec 2026: London on GMT, New York on EST
    assert briefing_slot("europe", date(2026, 12, 9)).open_utc == utc(2026, 12, 9, 8)
    assert briefing_slot("newyork", date(2026, 12, 9)).open_utc == utc(2026, 12, 9, 13)
    assert london_ny_gap_hours(date(2026, 12, 9)) == 5


def test_summer_times():
    # 15 Jul 2027: BST and EDT
    assert briefing_slot("europe", date(2027, 7, 15)).open_utc == utc(2027, 7, 15, 7)
    assert briefing_slot("newyork", date(2027, 7, 15)).open_utc == utc(2027, 7, 15, 12)


def test_march_mismatch_week():
    # US moves to EDT on 14 Mar 2027, UK to BST on 28 Mar 2027: gap is 4h in between
    d = date(2027, 3, 17)
    assert briefing_slot("europe", d).open_utc == utc(2027, 3, 17, 8)
    assert briefing_slot("newyork", d).open_utc == utc(2027, 3, 17, 12)
    assert london_ny_gap_hours(d) == 4


def test_autumn_mismatch_week():
    # UK back to GMT on 31 Oct 2027, US back to EST on 7 Nov 2027
    d = date(2027, 11, 3)
    assert briefing_slot("europe", d).open_utc == utc(2027, 11, 3, 8)
    assert briefing_slot("newyork", d).open_utc == utc(2027, 11, 3, 12)
    assert london_ny_gap_hours(d) == 4


def test_due_session_with_lead():
    assert due_session(utc(2026, 12, 9, 7, 5)) == "europe"
    assert due_session(utc(2026, 12, 9, 12, 5)) == "newyork"
    assert due_session(utc(2026, 12, 9, 9, 5)) is None
    assert due_session(utc(2027, 7, 15, 6, 5)) == "europe"
    assert due_session(utc(2027, 7, 15, 11, 5)) == "newyork"
    assert due_session(utc(2026, 12, 12, 7, 5)) is None  # Saturday
