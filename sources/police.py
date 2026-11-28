"""City police incident data from Socrata open-data portals."""
import json
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

from .common import get, ts

# Times are local wall-clock, so each city carries its standard UTC offset.
# shortcut: fixed standard offset, so summer times are 1 h off; switch to zoneinfo + tzdata if hours matter.
POLICE = {
    "chicago": {"label": "Chicago PD", "url": "https://data.cityofchicago.org/resource/ijzp-q8t2.json", "utc": -6,
                "time": "date", "type": "primary_type", "id": "id", "detail": "description"},
    "sf": {"label": "San Francisco PD", "url": "https://data.sf.gov/resource/wg3w-h783.json", "utc": -8,
           "time": "incident_datetime", "type": "incident_category", "id": "row_id", "detail": "incident_description"},
    "seattle": {"label": "Seattle PD", "url": "https://data.seattle.gov/resource/tazs-3rd5.json", "utc": -8,
                "time": "offense_date", "type": "offense_sub_category", "id": "offense_id",
                "detail": "nibrs_offense_code_description"},
    "montgomery-md": {"label": "Montgomery County (MD) PD", "url": "https://data.montgomerycountymd.gov/resource/icn6-v9z3.json",
                      "utc": -5, "time": "start_date", "type": "crimename2", "id": "incident_id", "detail": "crimename3"},
    "dallas": {"label": "Dallas PD", "url": "https://www.dallasopendata.com/resource/qv6i-rri7.json", "utc": -6,
               "time": "date1", "type": "nibrs_crime_category", "id": "servnumid", "detail": "nibrs_crime"},
}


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
    tz = timezone(timedelta(hours=c["utc"]))
    for r in rows:
        loc = r.get("geocoded_column") or r  # Dallas nests its coordinates
        try:
            lat, lng = float(loc.get("latitude") or 0), float(loc.get("longitude") or 0)
        except ValueError:  # Seattle writes REDACTED for sensitive offenses
            continue
        cat = crime_category(r.get(c["type"]))
        if not cat or not lat or not lng or not r.get(c["time"]) or not r.get(c["id"]):  # 0,0 = not geocoded
            continue
        yield {
            "source": f"police-{name}", "source_id": r[c["id"]], "category": cat,
            "event_time": ts(datetime.fromisoformat(r[c["time"]][:19]).replace(tzinfo=tz)), "lat": lat, "lng": lng,
            "title": f"{(r.get(c['type']) or 'Incident').title()}, {c['label']}", "detail": r.get(c["detail"]),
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
