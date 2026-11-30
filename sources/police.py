"""City police incident data from Socrata open-data portals."""
import json
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

from .common import get, noon, ts

# Times are local wall-clock: each city has its standard UTC offset, and us_local_to_utc adds US daylight saving.
# place / area: street or block and neighbourhood; report: when the incident was reported, if the city publishes it;
# clock: a separate time-of-day field (Dallas keeps date and time apart, so its date field alone reads as midnight).
POLICE = {
    "chicago": {"label": "Chicago PD", "url": "https://data.cityofchicago.org/resource/ijzp-q8t2.json", "utc": -6,
                "time": "date", "type": "primary_type", "id": "id", "detail": "description",
                "place": "block", "area": "location_description"},
    "sf": {"label": "San Francisco PD", "url": "https://data.sf.gov/resource/wg3w-h783.json", "utc": -8,
           "time": "incident_datetime", "type": "incident_category", "id": "row_id", "detail": "incident_description",
           "place": "intersection", "area": "analysis_neighborhood", "report": "report_datetime"},
    "seattle": {"label": "Seattle PD", "url": "https://data.seattle.gov/resource/tazs-3rd5.json", "utc": -8,
                "time": "offense_date", "type": "offense_sub_category", "id": "offense_id",
                "detail": "nibrs_offense_code_description", "place": "block_address", "area": "neighborhood",
                "report": "report_date_time"},
    "montgomery-md": {"label": "Montgomery County (MD) PD", "url": "https://data.montgomerycountymd.gov/resource/icn6-v9z3.json",
                      "utc": -5, "time": "start_date", "type": "crimename2", "id": "incident_id", "detail": "crimename3",
                      "place": "location", "area": "city"},
    "dallas": {"label": "Dallas PD", "url": "https://www.dallasopendata.com/resource/qv6i-rri7.json", "utc": -6,
               "time": "date1", "clock": "time1", "type": "nibrs_crime_category", "id": "servnumid", "detail": "nibrs_crime",
               "place": "incident_address", "area": "premise", "report": "reporteddate"},
}


def us_local_to_utc(local, std_hours):
    """Naive US local time -> aware UTC, with daylight saving: 2nd Sunday of March to 1st Sunday of November
    since 2007, 1st Sunday of April to last Sunday of October before (Chicago history reaches 2001)."""
    def sunday_on_or_after(d):
        return d + timedelta(days=(6 - d.weekday()) % 7)
    y = local.year
    if y >= 2007:
        start, end = sunday_on_or_after(datetime(y, 3, 8)), sunday_on_or_after(datetime(y, 11, 1))
    else:
        start, end = sunday_on_or_after(datetime(y, 4, 1)), sunday_on_or_after(datetime(y, 10, 25))
    dst = start.replace(hour=2) <= local < end.replace(hour=2)
    return local.replace(tzinfo=timezone(timedelta(hours=std_hours + dst))).astimezone(timezone.utc)


SOCRATA_LIMIT = 50000


CRIME_WORDS = (  # matched against each city's offense name; first match wins, so specific words come first
    (None, ("non-criminal", "not a crime", "missing", "lost property", "recovered", "courtesy", "case closure", "impounded",
            "misplaced", "fire report", "collision", "suicide", "runaway", "miscellaneous", "traffic violation", "suspicious")),
    ("crime.homicide", ("homicide", "murder", "manslaughter")),
    ("crime.sexual", ("sex", "rape", "fondling")),
    ("crime.kidnapping", ("kidnap", "abduct", "trafficking")),
    ("crime.robbery", ("robbery",)),
    ("crime.violent", ("assault", "battery", "intimidation", "stalking")),
    ("crime.burglary", ("burglary", "breaking")),
    ("crime.vehicle_theft", ("motor vehicle theft",)),
    ("crime.theft", ("theft", "larceny", "shoplift", "stolen", "pocket", "purse")),
    ("crime.fraud", ("fraud", "deceptive", "forgery", "counterfeit", "embezz", "swindle", "extortion", "impersonat",
                     "brib", "hacking")),
    ("crime.vandalism", ("arson", "damage", "vandalism", "mischief", "destruction")),
    ("crime.drugs", ("drug", "narcotic")),
    ("crime.weapons", ("weapon", "concealed carry")),
)


def crime_category(offense):
    """Police offense name -> crime.* id, or None for non-crime reports (lost property, collisions...)."""
    o = (offense or "").lower()
    return next((cat for cat, words in CRIME_WORDS if any(w in o for w in words)), "crime.other")


def parse_police(name, rows):
    c = POLICE[name]
    for r in rows:
        loc = r.get("geocoded_column") or r  # Dallas nests its coordinates
        try:
            lat, lng = float(loc.get("latitude") or 0), float(loc.get("longitude") or 0)
        except ValueError:  # Seattle writes REDACTED for sensitive offenses
            continue
        cat = crime_category(r.get(c["type"]))
        # every city here is north of the equator and west of Greenwich: 0,0 and Seattle's -1,-1 mean not geocoded
        if not cat or lat <= 0 or lng >= 0 or not r.get(c["time"]) or not r.get(c["id"]):
            continue
        local = datetime.fromisoformat(r[c["time"]][:19])
        if c.get("clock") and r.get(c["clock"]):
            hh, mm = r[c["clock"]].split(":")[:2]
            local = local.replace(hour=int(hh), minute=int(mm))
        day_only = local.hour == local.minute == local.second == 0  # midnight on the dot: the time was not recorded
        reported = r.get(c.get("report") or "")
        place = r.get(c["place"]) if r.get(c["place"]) != "REDACTED" else None
        yield {
            "source": f"police-{name}", "source_id": r[c["id"]], "category": cat,
            "event_time": noon(local) if day_only else ts(us_local_to_utc(local, c["utc"])),
            "time_precision": "day" if day_only else "exact", "time_kind": "occurred",
            "reported_time": ts(us_local_to_utc(datetime.fromisoformat(reported[:19]), c["utc"])) if reported else None,
            "lat": lat, "lng": lng, "title": (r.get(c["type"]) or "Incident").title(),
            "place": ", ".join(x.title() for x in (place, r.get(c["area"])) if x and x != "REDACTED") or None,
            "country": "United States", "detail": (r.get(c["detail"]) or "").capitalize() or None, "actors": c["label"],
            "url": c["url"].replace("/resource/", "/d/").removesuffix(".json"),
        }


def fetch_police(name, start, end=None):
    c = POLICE[name]
    where = f"{c['time']} >= '{start:%Y-%m-%d}'" + (f" AND {c['time']} < '{end:%Y-%m-%d}'" if end else "")
    rows = []
    while True:  # page past Socrata's per-request cap; :id keeps the order stable between pages
        q = urlencode({"$where": where, "$order": f"{c['time']} DESC, :id", "$limit": SOCRATA_LIMIT, "$offset": len(rows)})
        page = json.loads(get(f"{c['url']}?{q}"))
        rows += page
        if len(page) < SOCRATA_LIMIT:
            return list(parse_police(name, rows))
