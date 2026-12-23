"""Conflict events from UCDP (Uppsala Conflict Data Program), ucdp.uu.se, and ACLED (Armed Conflict Location & Event
Data), acleddata.com, which adds protests and riots.

UCDP: open files, no account, CC BY 4.0 (credited on the map). Only events with deaths, a month or so late.
ACLED is optional: needs a free myACLED account with API access (env ACLED_EMAIL, ACLED_PASSWORD). ACLED's terms allow
non-commercial use only, ask that ACLED be credited on the map itself, and limit publishing raw events.
"""
import csv
import io
import json
import re
import time
from datetime import datetime
from urllib.parse import urlencode

from .common import dedup, get, join, noon

UCDP_FILES = "https://ucdp.uu.se/downloads/"
UCDP_CSV = re.compile(r'href="(https://ucdp\.uu\.se/downloads/candidateged/GEDEvent_[\w.]+\.csv)"', re.I)
UCDP_KIND = re.compile(r" (?:town|city|munici?pality|village|barangay|province)$")
ACLED_TOKEN = "https://acleddata.com/oauth/token"
ACLED_READ = "https://acleddata.com/api/acled/read"
# Strategic developments (agreements, arrests, looting, troop movements) are not violence on the ground: skipped
ACLED_CATS = {"Battles": "conflict.armed", "Explosions/Remote violence": "conflict.armed",
              "Violence against civilians": "conflict.mass_violence", "Protests": "unrest.protest", "Riots": "unrest.riot"}
_tokens = {}  # email -> (access token, monotonic expiry); a token lasts 24 h


def parse_ucdp(text):
    for r in csv.DictReader(io.StringIO(text)):
        # where_prec over 3: only the province or the country is known; date_prec over 2: only the month or the year
        if r["country"] != "Philippines" or int(r["where_prec"]) > 3 or int(r["date_prec"]) > 2:
            continue
        spot, town = (UCDP_KIND.sub("", r[k]) for k in ("where_coordinates", "adm_2"))
        place = spot if not town or town in spot or spot in town else f"{spot}, {town}"
        civilians = r["type_of_violence"] == "3"
        kind = "Attack on civilians" if civilians else "Armed clash"
        yield {
            "source": "ucdp", "source_id": r["id"], "category": "conflict.mass_violence" if civilians else "conflict.armed",
            "event_time": noon(datetime.fromisoformat(r["date_start"])), "time_precision": "day", "time_kind": "occurred",
            "lat": float(r["latitude"]), "lng": float(r["longitude"]), "located": "point" if r["where_prec"] == "1" else "area",
            "title": f"{kind} in {place}", "place": place, "country": r["country"], "deaths": int(r["best"] or 0), "severity": kind,
            # XXX840: a side not identified yet
            "actors": " vs ".join(s for s in (r["side_a"], r["side_b"]) if s and not s.startswith("XXX")) or None,
            "detail": join(r["source_headline"][:800], f"Sources: {r['source_office']}" if r["source_office"] else None),
            # UCDP names the article it read but gives no link to it: this finds it
            "url": "https://www.google.com/search?" + urlencode({"q": f"{r['source_headline'][:150]} {r['source_office']}"})
                   if r["source_headline"] else "https://ucdp.uu.se/",
        }


def fetch_ucdp():
    """This year's events: one file for the finished quarters and one for each month since. An event keeps its id in both."""
    files = sorted(set(UCDP_CSV.findall(get(UCDP_FILES).decode())))
    if not files:
        raise ValueError("no candidate event files on UCDP's download page: the format changed")
    return dedup(r for f in files for r in parse_ucdp(get(f).decode("utf-8-sig")))


def acled_token(email, password):
    tok = _tokens.get(email)
    if tok and time.monotonic() < tok[1]:
        return tok[0]
    body = urlencode({"username": email, "password": password, "grant_type": "password",
                      "client_id": "acled", "scope": "authenticated"}).encode()
    r = json.loads(get(ACLED_TOKEN, tries=1, data=body, headers={"Content-Type": "application/x-www-form-urlencoded"}))
    _tokens[email] = (r["access_token"], time.monotonic() + int(r.get("expires_in", 86400)) - 600)
    return r["access_token"]


def parse_acled(rows):
    for r in rows:
        cat = ACLED_CATS.get(r.get("event_type"))
        if not cat or str(r.get("geo_precision")) == "3" or not r.get("latitude"):  # 3: only the region is known
            continue
        deaths = int(r.get("fatalities") or 0)
        yield {
            "source": "acled", "source_id": r["event_id_cnty"], "category": cat,
            "event_time": noon(datetime.fromisoformat(r["event_date"])), "time_precision": "day", "time_kind": "occurred",
            "lat": float(r["latitude"]), "lng": float(r["longitude"]),
            "located": "point" if str(r.get("geo_precision")) == "1" else "area",  # 2: a nearby town or district
            "title": f"{r.get('sub_event_type') or r['event_type']} in {r.get('location')}",
            "place": r.get("location"), "country": r.get("country"), "deaths": deaths,
            "severity": r.get("sub_event_type") or r["event_type"],
            "actors": " vs ".join(a for a in (r.get("actor1"), r.get("actor2")) if a) or None,
            "detail": join((r.get("notes") or "")[:800], f"Sources: {r['source']}" if r.get("source") else None),
            "url": "https://acleddata.com/",
        }


def fetch_acled(email, password, start, end):
    auth = {"Authorization": f"Bearer {acled_token(email, password)}"}
    rows, cursor = [], 0
    while cursor is not None:  # cursor paging: next_cursor is null on the last page
        q = urlencode({"_format": "json", "country": "Philippines", "event_date": f"{start:%Y-%m-%d}|{end:%Y-%m-%d}", "event_date_where": "BETWEEN",
                       "limit": 5000, "cursor": cursor})
        page = json.loads(get(f"{ACLED_READ}?{q}", headers=auth))
        rows += parse_acled(page.get("data") or [])
        cursor = page.get("next_cursor")
    return rows
