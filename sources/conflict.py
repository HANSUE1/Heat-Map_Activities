"""Conflict and protest events from ACLED (Armed Conflict Location & Event Data), acleddata.com.

Optional: needs a free myACLED account with API access (env ACLED_EMAIL, ACLED_PASSWORD). ACLED's terms allow
non-commercial use only, ask that ACLED be credited on the map itself, and limit publishing raw events.
"""
import json
import time
from datetime import datetime, timezone
from urllib.parse import urlencode

from .common import get, ts

ACLED_TOKEN = "https://acleddata.com/oauth/token"
ACLED_READ = "https://acleddata.com/api/acled/read"
# Strategic developments (agreements, arrests, looting, troop movements) are not violence on the ground: skipped
ACLED_CATS = {"Battles": "conflict.armed", "Explosions/Remote violence": "conflict.armed",
              "Violence against civilians": "conflict.mass_violence", "Protests": "civil.protest", "Riots": "civil.protest"}
_tokens = {}  # email -> (access token, monotonic expiry); a token lasts 24 h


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
            "event_time": ts(datetime.fromisoformat(r["event_date"]).replace(tzinfo=timezone.utc)),  # a day, no time
            "lat": float(r["latitude"]), "lng": float(r["longitude"]),
            "title": f"{r.get('sub_event_type') or r['event_type']} in {r.get('location')}, {r.get('country')}",
            "detail": "; ".join(x for x in (f"{deaths} killed" if deaths else "", (r.get("notes") or "")[:300],
                                            f"Source: {r.get('source')}" if r.get("source") else "") if x),
            "url": "https://acleddata.com/",
        }


def fetch_acled(email, password, start, end):
    auth = {"Authorization": f"Bearer {acled_token(email, password)}"}
    rows, cursor = [], 0
    while cursor is not None:  # cursor paging: next_cursor is null on the last page
        q = urlencode({"_format": "json", "event_date": f"{start:%Y-%m-%d}|{end:%Y-%m-%d}", "event_date_where": "BETWEEN",
                       "limit": 5000, "cursor": cursor})
        page = json.loads(get(f"{ACLED_READ}?{q}", headers=auth))
        rows += parse_acled(page.get("data") or [])
        cursor = page.get("next_cursor")
    return rows
