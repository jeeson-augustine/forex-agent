"""Market-session clock.

All session opens are defined in *local* exchange time and converted to UTC with
the IANA time-zone database, so daylight-saving changes are handled automatically.

Why this matters: Europe and the US change clocks on different dates.

* Europe (EU/UK): clocks go forward on the last Sunday of March and back on the
  last Sunday of October.
* United States: clocks go forward on the second Sunday of March and back on the
  first Sunday of November.

So for roughly three weeks in March and one week in late October/early November
the gap between London and New York is 4 hours instead of the usual 5, and the
New York open moves by an hour in UTC terms while London's does not (or the
other way round). Hard-coding UTC times gets those weeks wrong; this module does not.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

UTC = timezone.utc


@dataclass(frozen=True)
class Session:
    key: str
    name: str
    tz: str
    open_local: time
    # Extra reference opens that matter for the briefing (shown in the header)
    reference: tuple[tuple[str, str, time], ...] = ()

    def open_utc(self, day: date) -> datetime:
        local = datetime.combine(day, self.open_local, tzinfo=ZoneInfo(self.tz))
        return local.astimezone(UTC)

    def is_dst(self, day: date) -> bool:
        local = datetime.combine(day, self.open_local, tzinfo=ZoneInfo(self.tz))
        return bool(local.dst())


SESSIONS: dict[str, Session] = {
    # London cash FX open, 08:00 London time (GMT in winter, BST in summer).
    # Frankfurt opens an hour earlier (08:00 CET/CEST = 07:00 London).
    "europe": Session(
        key="europe",
        name="European open (London 08:00)",
        tz="Europe/London",
        open_local=time(8, 0),
        reference=(
            ("Frankfurt", "Europe/Berlin", time(8, 0)),
            ("London", "Europe/London", time(8, 0)),
        ),
    ),
    # New York FX session conventionally starts 08:00 ET; equities at 09:30 ET.
    "newyork": Session(
        key="newyork",
        name="New York open (08:00 ET)",
        tz="America/New_York",
        open_local=time(8, 0),
        reference=(
            ("NY FX", "America/New_York", time(8, 0)),
            ("US data (08:30 ET)", "America/New_York", time(8, 30)),
            ("NYSE cash", "America/New_York", time(9, 30)),
        ),
    ),
}


@dataclass(frozen=True)
class BriefingSlot:
    session: Session
    day: date
    open_utc: datetime
    publish_utc: datetime

    def header(self) -> str:
        lines = [
            f"{self.session.name} on {self.day.isoformat()}",
            f"Open: {self.open_utc:%H:%M} UTC/GMT "
            f"({'summer time' if self.session.is_dst(self.day) else 'winter time'} in {self.session.tz})",
            f"Briefing target: {self.publish_utc:%H:%M} UTC/GMT",
        ]
        for label, tz, t in self.session.reference:
            ref = datetime.combine(self.day, t, tzinfo=ZoneInfo(tz)).astimezone(UTC)
            lines.append(f"  {label}: {ref:%H:%M} UTC/GMT")
        return "\n".join(lines)


def briefing_slot(session_key: str, day: date, lead_minutes: int = 60) -> BriefingSlot:
    s = SESSIONS[session_key]
    open_utc = s.open_utc(day)
    return BriefingSlot(s, day, open_utc, open_utc - timedelta(minutes=lead_minutes))


def london_ny_gap_hours(day: date) -> float:
    """Hours between the London and New York 08:00 opens on a given day (normally 5, sometimes 4)."""
    return (SESSIONS["newyork"].open_utc(day) - SESSIONS["europe"].open_utc(day)).total_seconds() / 3600


def due_session(now: datetime | None = None, lead_minutes: int = 60, window_minutes: int = 59) -> str | None:
    """Return the session whose briefing is due at ``now`` (UTC), or None.

    A briefing is due if ``now`` falls in [publish_time, publish_time + window).
    The scheduler can therefore fire on a coarse UTC cron (e.g. every hour on
    weekdays) and this function decides, DST-correctly, whether to run.
    """
    now = (now or datetime.now(UTC)).astimezone(UTC)
    for key in SESSIONS:
        slot = briefing_slot(key, now.date(), lead_minutes)
        if slot.publish_utc <= now < slot.publish_utc + timedelta(minutes=window_minutes):
            if now.weekday() < 5:  # FX briefings on weekdays only
                return key
    return None
