"""python -m unittest -v"""
import json
import threading
import time
import unittest
from unittest import mock
from datetime import date, datetime, timezone

import ingest
import store
from sources import common, conflict, gdelt, hazards, keywords, news, places, police, social


def gdelt_row(root="14", geo_type="4", lat="10.5", lng="20.5"):
    r = [""] * 61
    r[0], r[26], r[28], r[51], r[52], r[56], r[57] = "123", root + "1", root, geo_type, "Paris, France", lat, lng
    r[1], r[25], r[33], r[32] = "20261127", "1", "3", "2"  # SQLDATE, IsRootEvent, NumArticles, NumSources
    r[59], r[60] = "20261127154500", "https://example.com/a"
    return r


class Parsers(unittest.TestCase):
    def test_gdelt_keeps_protest_with_city_geo(self):
        e = gdelt.parse_gdelt_row(gdelt_row())
        self.assertEqual((e["category"], e["lat"], e["event_time"]), ("unrest.protest", 10.5, "2026-11-27 15:45:00"))

    def test_gdelt_drops_other_codes_and_country_centroids(self):
        self.assertIsNone(gdelt.parse_gdelt_row(gdelt_row(root="04")))
        self.assertIsNone(gdelt.parse_gdelt_row(gdelt_row(geo_type="1")))
        self.assertIsNone(gdelt.parse_gdelt_row(gdelt_row(lat="")))

    def test_gdelt_splits_assault_and_takes_arrests(self):
        cat = lambda root, code: gdelt.parse_gdelt_row(gdelt_row(root=root) if code is None else
                                                        [*gdelt_row(root=root)[:26], code, *gdelt_row(root=root)[27:]])["category"]
        self.assertEqual(cat("18", "181"), "crime.kidnapping")
        self.assertEqual(cat("18", "1823"), "crime.homicide")
        self.assertEqual(cat("18", "1831"), "conflict.bombing")
        self.assertEqual(cat("14", "145"), "unrest.riot")
        self.assertEqual(cat("18", "182"), "crime.violent")
        self.assertEqual(cat("17", "173"), "crime.arrest")
        self.assertIsNone(gdelt.parse_gdelt_row(gdelt_row(root="17")))  # 171, not an arrest

    def test_headline_from_url_slug(self):
        self.assertEqual(gdelt.headline("https://x.com/2026/11/27/police-arrest-two-after-stabbing.html"), "Police arrest two after stabbing")
        self.assertEqual(gdelt.headline("https://x.co.uk/news/26768250.home-office-responds-to-plans"), "Home office responds to plans")
        self.assertIsNone(gdelt.headline("https://allafrica.com/stories/202611270131.html"))
        self.assertEqual(gdelt.parse_gdelt_row(gdelt_row())["title"], "Demonstration or rally")  # no slug: what happened

    def test_crime_category_keywords(self):
        cases = {"CRIMINAL SEXUAL ASSAULT": "crime.sexual", "BATTERY": "crime.violent", "Motor Vehicle Theft": "crime.vehicle_theft",
                 "Theft From Motor Vehicle": "crime.theft", "DECEPTIVE PRACTICE": "crime.fraud", "CRIMINAL DAMAGE": "crime.vandalism",
                 "Murder and Nonnegligent Manslaughter": "crime.homicide", "Burglary/Breaking and Entering": "crime.burglary",
                 "Warrant": "crime.other", "Lost Property": None, "Non-Criminal": None}
        self.assertEqual({k: police.crime_category(k) for k in cases}, cases)

    def test_police_converts_local_time_and_skips_ungeocoded(self):
        rows = [{"incident_id": "1", "start_date": "2026-11-26T18:12:00.000", "crimename2": "Robbery", "latitude": "39.1", "longitude": "-77.1"},
                {"incident_id": "2", "start_date": "2026-11-26T18:12:00.000", "crimename2": "Robbery", "latitude": "0.0", "longitude": "0.0"},
                {"incident_id": "3", "start_date": "2026-11-26T18:12:00.000", "crimename2": "Rape", "latitude": "REDACTED", "longitude": "REDACTED"},
                {"incident_id": "4", "start_date": "2026-11-26T18:12:00.000", "crimename2": "Robbery", "latitude": "-1.0", "longitude": "-1.0"}]
        (e,) = police.parse_police("montgomery-md", rows)
        self.assertEqual((e["source"], e["category"], e["event_time"]), ("police-montgomery-md", "crime.robbery", "2026-11-26 23:12:00"))
        dallas = {"servnumid": "9", "date1": "2026-07-26 00:00:00.0000000", "nibrs_crime_category": "ROBBERY",
                  "incident_address": "4848 MILITARY PKWY", "geocoded_column": {"latitude": "32.6", "longitude": "-96.7"}}
        (d,) = police.parse_police("dallas", [{**dallas, "time1": "00:40"}])  # date and time are separate fields
        self.assertEqual((d["lat"], d["event_time"], d["time_precision"], d["place"], d["url"]),
                         (32.6, "2026-07-26 05:40:00", "exact", "4848 Military Pkwy", "https://www.dallasopendata.com/d/qv6i-rri7"))
        (d,) = police.parse_police("dallas", [dallas])  # midnight on the dot: only the day is known
        self.assertEqual((d["event_time"], d["time_precision"]), ("2026-07-26 12:00:00", "day"))

    def test_eonet_takes_gdacs_key_and_averages_polygon(self):
        data = {"events": [
            {"id": "A", "title": "fire", "categories": [{"id": "wildfires"}],
             "sources": [{"id": "GDACS", "url": "https://www.gdacs.org/report.aspx?eventtype=WF&eventid=1034058"}],
             "geometry": [{"date": "2026-11-01T00:00:00Z", "type": "Point", "coordinates": [1, 2]}]},
            {"id": "B", "title": "ice", "categories": [{"id": "seaLakeIce"}], "sources": [],
             "geometry": [{"date": "2026-11-01T00:00:00Z", "type": "Polygon",
                           "coordinates": [[[0, 0], [2, 0], [2, 4], [0, 4]]]}]},
        ]}
        a, b = hazards.parse_eonet(data)
        self.assertEqual((a["source"], a["source_id"]), ("gdacs", "WF1034058"))
        self.assertEqual((b["source_id"], b["category"], b["lng"], b["lat"]), ("B", "disaster.other", 1, 2))

    def test_gdacs_rss(self):
        xml = b"""<rss xmlns:gdacs="http://www.gdacs.org" xmlns:geo="http://www.w3.org/2003/01/geo/wgs84_pos#"><channel>
          <item><title>Green forest fire</title><link>https://www.gdacs.org/r?eventid=1</link>
            <gdacs:fromdate>Thu, 26 Nov 2026 15:26:44 GMT</gdacs:fromdate>
            <geo:Point><geo:lat>-17.5</geo:lat><geo:long>128.25</geo:long></geo:Point>
            <gdacs:eventtype>WF</gdacs:eventtype><gdacs:eventid>1034058</gdacs:eventid><gdacs:alertlevel>Green</gdacs:alertlevel></item>
          <item><title>quake</title><gdacs:fromdate>Thu, 26 Nov 2026 15:26:44 GMT</gdacs:fromdate>
            <geo:Point><geo:lat>1</geo:lat><geo:long>2</geo:long></geo:Point><gdacs:eventtype>EQ</gdacs:eventtype></item>
        </channel></rss>"""
        (e,) = hazards.parse_gdacs_rss(xml)  # EQ dropped: USGS covers it
        self.assertEqual((e["source_id"], e["category"], e["lat"], e["lng"], e["event_time"], e["severity"]),
                         ("WF1034058", "disaster.wildfire", -17.5, 128.25, "2026-11-26 15:26:44", "Green alert"))

    def test_firms_drops_low_confidence(self):
        text = ("latitude,longitude,brightness,scan,track,acq_date,acq_time,satellite,confidence,version,bright_t31,frp,daynight\n"
                "8.78987,-66.97878,313.49,1.19,1.08,2026-11-26,0045,T,85,6.1NRT,296.98,10.58,N\n"
                "9.22694,-64.05855,304.64,1.01,1,2026-11-26,0045,T,61,6.1NRT,292.3,4.22,N\n")
        (e,) = hazards.parse_firms(text)
        self.assertEqual((e["category"], e["lat"], e["lng"], e["event_time"]),
                         ("disaster.fire_hotspot", 8.78987, -66.97878, "2026-11-26 00:45:00"))

    def test_gvp_rss_one_row_per_volcano_week(self):
        xml = b"""<rss xmlns:georss="http://www.georss.org/georss"><channel>
          <item><title>Mayon (Philippines) - Report</title><guid>https://volcano.si.edu/reports_weekly.cfm#vn_273030</guid>
            <pubDate>Thu, 19 Nov 2026 03:26:11 -0400</pubDate><georss:point>13.2570 123.6850</georss:point></item>
          <item><title>no point</title><pubDate>Thu, 19 Nov 2026 03:26:11 -0400</pubDate></item>
        </channel></rss>"""
        (e,) = hazards.parse_gvp_rss(xml)
        self.assertEqual((e["source_id"], e["lat"], e["lng"], e["event_time"], e["time_precision"], e["place"]),
                         ("vn_273030:2026-11-19", 13.257, 123.685, "2026-11-19 12:00:00", "week", "Mayon (Philippines)"))

    def test_nws_keeps_polygon_alerts_only(self):
        props = {"id": "urn:1", "event": "Flash Flood Warning", "severity": "Severe", "headline": "FFW",
                 "sent": "2026-11-27T08:09:00-08:00", "onset": None}
        fc = {"features": [
            {"id": "https://api.weather.gov/alerts/urn:1", "properties": props,
             "geometry": {"type": "Polygon", "coordinates": [[[-120, 38], [-118, 38], [-118, 40], [-120, 40]]]}},
            {"id": "x", "properties": {**props, "id": "urn:2"}, "geometry": None},
        ]}
        (e,) = hazards.parse_nws(fc)
        self.assertEqual((e["category"], e["lng"], e["lat"], e["event_time"]),
                         ("disaster.flood", -119, 39, "2026-11-27 16:09:00"))
        self.assertEqual(hazards.nws_category("Tornado Warning"), "disaster.storm")


class Social(unittest.TestCase):
    def setUp(self):  # stub gazetteer: no GeoNames download in tests
        places._gazetteer = {"paris": (2_100_000, 48.85, 2.35, "Paris"), "paris hills": (20_000, 1.0, 1.0, "Paris Hills"),
                             "new york city": (8_000_000, 40.71, -74.0, "New York City")}

    def tearDown(self):
        places._gazetteer = None

    def test_locate_prefers_post_coordinates_then_biggest_city(self):
        self.assertEqual(places.locate("Flood in Paris", '<a href="https://maps.google.com/maps?q=10.5,-20.25">'),
                         (10.5, -20.25, "point", None))
        self.assertEqual(places.locate("Riot near Paris Hills and New York City"), (40.71, -74.0, "name", "New York City"))
        self.assertIsNone(places.locate("protest in paris today"))  # lowercase names are not matched
        self.assertIsNone(places.locate("Big earthquake", "geo:95.0,10.0"))  # out-of-range coords ignored

    def test_locate_skips_a_name_inside_a_longer_one(self):
        places._gazetteer["mexico"] = places._gazetteer["hermosa"] = (30_000, 15.0, 120.7, "Mexico")
        self.assertIsNone(places.locate("Storm hits New Mexico"))
        self.assertIsNone(places.locate("Quake near Hermosa Beach"))

    def test_gazetteer_keeps_a_region_name_only_in_its_country(self):
        row = lambda name, cc: "\t".join(["1", name, name, "", "1.0", "2.0", "", "", cc] + [""] * 5 + ["30000"]) + "\n"
        import os, tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as f:
            f.write(row("Albania", "CO") + row("Singapore", "SG") + row("Lebanon", "US") + row("Washington", "US"))
        try:
            with mock.patch.object(places, "GEONAMES_FILE", f.name):
                gaz = places._load_gazetteer()
        finally:
            os.remove(f.name)
        self.assertEqual(sorted(gaz), ["singapore", "washington"])  # Albania (Colombia), Lebanon (Tennessee) dropped

    def test_mastodon_strips_html_and_drops_unplaced(self):
        statuses = [{"uri": "u1", "url": "https://m.s/@a/1", "created_at": "2026-11-27T10:00:00.000Z",
                     "content": "<p>Big <a href='#'>#flood</a> in Paris &amp; suburbs</p>"},
                    {"uri": "u2", "url": None, "created_at": "2026-11-27T10:00:00.000Z", "content": "<p>no place</p>"}]
        e, none = social.parse_mastodon(statuses, "disaster.flood")
        self.assertIsNone(none)
        self.assertEqual((e["title"], e["lat"], e["event_time"], e["category"]),
                         ("Big #flood in Paris & suburbs", 48.85, "2026-11-27 10:00:00", "disaster.flood"))

    def test_bluesky_and_reddit_rows(self):
        (b,) = social.parse_bluesky([{"uri": "at://did:plc:x/app.bsky.feed.post/3kabc", "author": {"handle": "a.bsky.social"},
                                      "indexedAt": "2026-11-27T10:00:00.123Z", "record": {"text": "Shooting in Paris"}}], "crime.violent")
        self.assertEqual(b["url"], "https://bsky.app/profile/a.bsky.social/post/3kabc")
        listing = {"data": {"children": [
            {"data": {"id": "r1", "title": "Protest in Paris", "permalink": "/r/x/1", "created_utc": 1795780800, "over_18": False}},
            {"data": {"id": "r2", "title": "Protest in Paris", "permalink": "/r/x/2", "created_utc": 1795780800, "over_18": True}}]}}
        (r,) = social.parse_reddit(listing, "unrest.protest")
        self.assertEqual((r["source_id"], r["url"]), ("r1", "https://www.reddit.com/r/x/1"))

    def test_social_skips_bots_hidden_posts_and_the_past(self):
        status = {"uri": "u", "url": None, "created_at": "2026-11-27T10:00:00Z", "content": "Flood in Paris"}
        self.assertEqual(list(social.parse_mastodon([status | {"account": {"acct": "b", "bot": True}}], "disaster.flood")), [])
        post = {"uri": "at://did:plc:x/app.bsky.feed.post/1", "indexedAt": "2026-11-27T10:00:00Z", "record": {"text": "Flood in Paris"}}
        for label in ("bot", "!no-unauthenticated"):
            self.assertEqual(list(social.parse_bluesky([post | {"author": {"handle": "a", "labels": [{"val": label}]}}], "x")), [])
        when = "2026-11-27 10:00:00"
        for old in ("Flood in Paris 10 years ago", "Anniversary of the Paris flood", "Paris flood worse than 2016"):
            self.assertIsNone(social.social_row("mastodon", "1", "disaster.flood", when, old, None), old)
        self.assertIsNotNone(social.social_row("mastodon", "1", "disaster.flood", when, "Paris flood, 30 Nov 2026", None))
        for relay in ("M 4.9 - 10 km N of Paris", "Mww 5.00 earthquake near Paris", "Mag: 4.3 Place : Paris"):
            self.assertIsNone(social.social_row("mastodon", "1", "disaster.earthquake", when, relay, None), relay)
        self.assertIsNotNone(social.social_row("mastodon", "1", "disaster.earthquake", when, "Felt a strong earthquake in Paris", None))

    def test_bluesky_searches_logged_out_then_falls_back_to_login(self):
        import urllib.error
        since = datetime(2026, 11, 30, 3, tzinfo=timezone.utc)
        reply = json.dumps({"posts": [{"uri": "at://d/app.bsky.feed.post/1", "author": {"handle": "a"},
                                       "indexedAt": "2026-11-30T03:30:00Z", "record": {"text": "Flood in Paris"}}]}).encode()
        calls = []

        def fake_get(url, tries=3, headers=None, data=None):
            calls.append(url)
            if url.startswith("https://api.bsky.app") and refuse:
                raise urllib.error.HTTPError(url, 403, "Forbidden", {}, None)
            return b'{"accessJwt": "t"}' if "createSession" in url else reply
        with mock.patch.object(social, "get", fake_get):
            refuse = False
            self.assertEqual(len(social.fetch_bluesky(since)), 1)
            self.assertIn("since=2026-11-30T03%3A00%3A00Z", calls[0])  # only posts newer than the window
            refuse = True
            with self.assertRaises(urllib.error.HTTPError):
                social.fetch_bluesky(since)  # refused and no app password: the Sources tab shows the error
            calls.clear()
            self.assertEqual(len(social.fetch_bluesky(since, "me.bsky.social", "app-pw")), 1)
        self.assertEqual([u.split("?")[0] for u in calls[:3]], ["https://api.bsky.app/xrpc/app.bsky.feed.searchPosts",
                                     "https://bsky.social/xrpc/com.atproto.server.createSession",
                                     "https://bsky.social/xrpc/app.bsky.feed.searchPosts"])

    def test_telegram_keeps_keyword_posts_only(self):
        page = ('<div data-post="chan/1"><div class="tgme_widget_message_text js-message_text" dir="auto">Earthquake felt in'
                ' <b>Paris</b></div><time datetime="2026-11-27T10:00:00+00:00"></time></div>'
                '<div data-post="chan/2"><div class="tgme_widget_message_text">Hello Paris</div>'
                '<time datetime="2026-11-27T10:00:00+00:00"></time></div>')
        (e,) = social.parse_telegram(page)
        self.assertEqual((e["source_id"], e["category"], e["url"], e["title"]),
                         ("chan/1", "disaster.earthquake", "https://t.me/chan/1", "Earthquake felt in Paris"))

    def test_facebook_and_instagram_pages(self):
        feed = b"""<rss><channel><title>City Disaster Office</title>
          <item><title>Flood warning...</title><description>Flood warning for &lt;b&gt;Paris&lt;/b&gt; tonight, stay alert</description>
            <link>https://www.facebook.com/p/1</link><pubDate>Fri, 27 Nov 2026 10:00:00 +01:00</pubDate></item>
          <item><title>Happy holidays from Paris</title><link>https://www.facebook.com/p/2</link>
            <pubDate>Fri, 27 Nov 2026 10:00:00 GMT</pubDate></item></channel></rss>"""
        (f,) = social.parse_page_feed(feed, "facebook")  # no search word in the second post: dropped
        self.assertEqual((f["source_id"], f["category"], f["event_time"], f["actors"], f["title"]),
                         ("https://www.facebook.com/p/1", "disaster.flood", "2026-11-27 09:00:00", "City Disaster Office",
                          "Flood warning for Paris tonight, stay alert"))
        reply = {"id": "1", "business_discovery": {"username": "cityoffice", "id": "2", "media": {"data": [
            {"id": "a", "caption": "Protest in\nParis today", "timestamp": "2026-11-27T10:00:00+0000",
             "permalink": "https://www.instagram.com/p/a/"},
            {"id": "b", "caption": None, "timestamp": "2026-11-27T10:00:00+0000", "permalink": "https://www.instagram.com/p/b/"}]}}}
        (i,) = social.parse_instagram(reply)
        self.assertEqual((i["source"], i["source_id"], i["category"], i["event_time"], i["actors"], i["title"]),
                         ("instagram", "https://www.instagram.com/p/a/", "unrest.protest", "2026-11-27 10:00:00",
                          "@cityoffice", "Protest in Paris today"))


    def test_word_category_needs_word_start(self):
        self.assertIsNone(keywords.word_category("Patriots win in Paris"))  # "riot" inside "patriot"
        self.assertEqual(keywords.word_category("Floods hit Paris"), "disaster.flood")
        self.assertIsNone(keywords.word_category("Gunman held"))  # news-only word
        self.assertEqual(keywords.word_category("Gunman held", keywords.NEWS_WORDS), "crime.violent")
        self.assertEqual(set(keywords.NEWS_WORDS.values()) - set(store.CATEGORIES), set())  # every word files to a real category

    def test_news_rss_rdf_and_atom(self):
        rss = b"""<rss><channel>
          <item><title>Flood hits Paris - Le Monde</title><link>https://g.co/1</link><pubDate>Fri, 27 Nov 2026 10:00:00 GMT</pubDate></item>
          <item><title>Flood hits Paris - Le Monde</title><link>https://g.co/2</link><pubDate>Fri, 27 Nov 2026 10:00:00 GMT</pubDate></item>
          <item><title>Election results</title><link>https://g.co/3</link><pubDate>Fri, 27 Nov 2026 10:00:00 GMT</pubDate></item>
          <item><title>Gunman arrested in Paris</title><description>Police in &lt;b&gt;Paris&lt;/b&gt; said</description>
            <link>https://g.co/4</link><pubDate>Fri, 27 Nov 2026 10:00:00 GMT</pubDate></item>
        </channel></rss>"""
        rows = common.dedup(news.parse_news(rss, "google-news"))  # same headline from two editions: one row
        self.assertEqual([(r["category"], r["event_time"], r["lat"]) for r in rows],
                         [("disaster.flood", "2026-11-27 10:00:00", 48.85), ("crime.violent", "2026-11-27 10:00:00", 48.85)])
        rdf = b"""<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" xmlns="http://purl.org/rss/1.0/"
                   xmlns:dc="http://purl.org/dc/elements/1.1/"><item><title>Protest in Paris</title><link>https://dw.com/a</link>
                   <dc:date>2026-11-27T11:00:00Z</dc:date></item></rdf:RDF>"""
        atom = b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Earthquake near Paris</title>
                   <link href="https://x.org/b"/><updated>2026-11-27T12:00:00+01:00</updated></entry></feed>"""
        (d,) = news.parse_news(rdf, "rss-dw")
        (a,) = news.parse_news(atom, "rss-x")
        self.assertEqual((d["source_id"], d["category"], d["event_time"]), ("https://dw.com/a", "unrest.protest", "2026-11-27 11:00:00"))
        self.assertEqual((a["url"], a["event_time"]), ("https://x.org/b", "2026-11-27 11:00:00"))
        self.assertEqual(next(news.parse_news(rdf, "rss-dw", "DW"))["actors"], "DW")  # outlet name from NEWS_FEEDS
        other = b"<rss><item><title>Budget vote in Paris</title><link>https://x.org/c</link><pubDate>Fri, 27 Nov 2026 10:00:00 GMT</pubDate></item></rss>"
        self.assertEqual(next(news.parse_news(other, "rss-x"))["category"], "news.other")  # no crisis word: still kept
        outlet_city = b"""<rss><item><title>Clinic named among best - The Manila Times</title><link>https://g.co/5</link>
          <description>Clinic named among best &lt;font&gt;The Manila Times&lt;/font&gt;</description>
          <pubDate>Fri, 27 Nov 2026 10:00:00 GMT</pubDate></item></rss>"""
        self.assertEqual(list(news.parse_news(outlet_city, "google-news")), [])  # the outlet's name is not where it happened
        zoned = b"<rss><item><title>Flood in Paris</title><pubDate>Sun, 29 Nov 2026 20:35:45 +09:00</pubDate></item></rss>"
        self.assertEqual(next(news.parse_news(zoned, "rss-x"))["event_time"], "2026-11-29 11:35:45")  # "+09:00" offset applied
        manila = b"<rss><item><title>Flood in Paris</title><pubDate>Sun, 29 Nov 2026 20:10:00 +0000</pubDate></item></rss>"
        self.assertEqual(next(news.parse_news(manila, "rss-inquirer", None, 8))["event_time"], "2026-11-29 12:10:00")


class NewSources(unittest.TestCase):
    def test_emsc_drops_quakes_usgs_has(self):
        def feat(unid, auth, t, lat):
            return {"properties": {"unid": unid, "auth": auth, "time": t, "lat": lat, "lon": 20.0, "mag": 3.1, "flynn_region": "GREECE"}}
        fc = {"features": [feat("a", "NEIC", "2026-11-28T03:00:00Z", 38.0),     # USGS's own solution
                           feat("b", "EMSC", "2026-11-28T03:01:00Z", 38.3),     # same quake, EMSC's solution
                           feat("c", "EMSC", "2026-11-28T05:00:00Z", 38.3)]}    # only EMSC has it
        usgs = [{"event_time": "2026-11-28 03:00:10", "lat": 38.1, "lng": 20.1}]
        (e,) = hazards.parse_emsc(fc, usgs)
        self.assertEqual((e["source_id"], e["title"], e["event_time"]), ("c", "Greece", "2026-11-28 05:00:00"))

    def test_alerthub_places_by_polygon_or_circle_and_skips_nws(self):
        info = {"event": "Flood Warning", "category": "MET", "severityDisplay": "Severe", "headline": "River flood", "senderName": "BoM"}
        items = [
            {"id": "1", "sent": "2026-11-28T03:13:09+00:00", "url": "https://x/1", "admin1s": [],
             "info": {**info, "areas": [{"areaDesc": "Yarra", "polygons": [{"value": "-37,145 -37,146 -38,146 -38,145"}]}]}},
            {"id": "2", "sent": "2026-11-28T03:13:09+00:00", "url": "https://x/2", "admin1s": [],
             "info": {**info, "event": "Wildfire", "category": "FIRE", "areas": [{"circles": [{"value": "-33.5,150.2 10"}]}]}},
            {"id": "3", "sent": "2026-11-28T03:13:09+00:00", "url": "https://x/3", "admin1s": [], "info": {**info, "areas": [{}]}},
            {"id": "4", "sent": "2026-11-28T03:13:09+00:00", "url": "https://api.weather.gov/alerts/x", "admin1s": [],
             "info": {**info, "areas": [{"circles": [{"value": "35,-78 5"}]}]}},
        ]
        a, b = hazards.parse_alerthub(items)  # 3: country-wide, no place; 4: the NWS source has it
        self.assertEqual((a["category"], a["lat"], a["lng"]), ("disaster.flood", -37.5, 145.5))
        self.assertEqual((b["category"], b["lat"], b["lng"]), ("disaster.wildfire", -33.5, 150.2))

    def test_acled_maps_types_and_skips_vague_places(self):
        rows = [{"event_id_cnty": "SDN1", "event_date": "2026-11-20", "event_type": "Battles", "sub_event_type": "Armed clash",
                 "latitude": "13.6", "longitude": "25.3", "geo_precision": "1", "location": "El Fasher", "country": "Sudan",
                 "fatalities": "4", "notes": "Clashes.", "source": "Radio Dabanga"},
                {"event_id_cnty": "SDN2", "event_date": "2026-11-20", "event_type": "Protests", "latitude": "13", "longitude": "25",
                 "geo_precision": "3"},
                {"event_id_cnty": "SDN3", "event_date": "2026-11-20", "event_type": "Strategic developments", "latitude": "13",
                 "longitude": "25", "geo_precision": "1"}]
        (e,) = conflict.parse_acled(rows)
        self.assertEqual((e["category"], e["event_time"], e["time_precision"], e["title"], e["country"], e["deaths"]),
                         ("conflict.armed", "2026-11-20 12:00:00", "day", "Armed clash in El Fasher", "Sudan", 4))
        self.assertTrue(e["detail"].startswith("Clashes."))


class Times(unittest.TestCase):
    def test_naive_times_are_utc_and_offsets_convert(self):
        self.assertEqual(common.ts(datetime(2026, 11, 27, 10, 0)), "2026-11-27 10:00:00")  # not shifted by local tz
        self.assertEqual(common.iso("2026-11-27T15:00:00+05:00"), "2026-11-27 10:00:00")
        self.assertEqual(common.iso("2026-11-27T10:00:00Z"), "2026-11-27 10:00:00")

    def test_get_retries_connection_errors(self):
        calls = []
        def boom(*a, **k):
            calls.append(1)
            raise common.urllib.error.URLError("reset")
        with mock.patch.object(common.urllib.request, "urlopen", boom), mock.patch.object(common.time, "sleep"):
            with self.assertRaises(common.urllib.error.URLError):
                common.get("https://example.invalid", tries=3)
        self.assertEqual(len(calls), 3)


class History(unittest.TestCase):
    def test_catch_up_covers_the_gap_since_newest_event(self):
        import collector
        con = store.connect(":memory:")
        now = datetime(2026, 11, 28, 12, tzinfo=timezone.utc)
        self.assertEqual(collector.catch_up(con, now), (30, 168))  # empty store: full live window
        base = {"category": "unrest.protest", "lat": 1, "lng": 1, "title": None, "detail": None, "url": None}
        store.upsert(con, [{**base, "source": "usgs", "source_id": "a", "event_time": "2026-11-26 12:00:00"},
                           {**base, "source": "gdelt", "source_id": "b", "event_time": "2026-11-28 09:30:00"}])
        self.assertEqual(collector.catch_up(con, now), (3, 4))
        con.close()

    def test_history_month_is_fetched_once_per_run(self):
        import collector
        c = collector.Collector()
        s = datetime(2026, 11, 1, tzinfo=timezone.utc)
        job = ("usgs", s, datetime(2026, 11, 28, tzinfo=timezone.utc))  # the current month: never marked covered
        real = store.connect
        with mock.patch.object(collector.store, "connect", lambda: real(":memory:")), \
             mock.patch.object(collector.ingest, "history_jobs", lambda *a: [job]):
            c.request_history(date(2020, 1, 1))
            self.assertEqual(list(c.queue), [job])
            c.request_history(date(2019, 1, 1))  # queued already: not twice
            self.assertEqual(list(c.queue), [job])
            c.queue.clear()
            c.retry_at[("usgs", "2026-11")] = 0  # as after a failure, once RETRY_S has passed
            c.request_history(date(2020, 1, 1))
            self.assertEqual(list(c.queue), [job])

    def test_a_slow_pull_does_not_hold_up_a_fast_one(self):
        import collector
        c, release, calls = collector.Collector(), threading.Event(), []
        jobs = {"police-x": lambda: calls.append("police-x") or release.wait(5) and [],
                "usgs": lambda: calls.append("usgs") or []}
        real = store.connect

        def settle(names):  # wait until none of these is running
            for _ in range(500):
                with c.lock:
                    if not c.running & names:
                        return
                time.sleep(0.01)
            self.fail(f"still running: {c.running}")
        with mock.patch.object(collector.store, "connect", lambda: real(":memory:")), \
             mock.patch.object(collector.ingest, "live_jobs", lambda *a, **k: (jobs, {})):
            c._start_due()
            settle({"usgs"})  # usgs finished while police-x is still running
            self.assertEqual((c.sources["usgs"]["state"], c.status()["live"]["running"]), ("ok", True))
            c._start_due()  # police-x is still running and usgs is not due yet: nothing starts twice
            release.set()
            settle({"police-x"})
        self.assertEqual(sorted(calls), ["police-x", "usgs"])

    def test_region_keeps_philippine_land_and_nearby_sea_only(self):
        import region
        for name, (lat, lng), want in [("Manila", (14.6, 121.0), True), ("Philippine Sea", (15, 125), True),
                                       ("Jolo, south of PAR", (6.05, 121.0), True), ("Paris", (48.85, 2.35), False),
                                       ("Kaohsiung, inside PAR", (22.6, 120.3), False), ("Sandakan, coast on 1:50m", (5.84, 118.12), False)]:
            self.assertEqual(region.keep(lat, lng), want, name)
        con = store.connect(":memory:")
        base = {"source": "usgs", "category": "disaster.earthquake", "event_time": "2026-11-30 01:00:00"}
        n, err = ingest.pull(con, "usgs", lambda: [base | {"source_id": "ph", "lat": 14.6, "lng": 121.0},
                                                   base | {"source_id": "fr", "lat": 48.85, "lng": 2.35}])
        self.assertEqual((n, err, con.execute("SELECT source_id FROM events").fetchall()), (1, None, [("ph",)]))
        jobs, skipped = ingest.live_jobs(1, 1, 2.5)
        self.assertTrue("nws" in skipped and "police-chicago" in skipped and "nws" not in jobs)
        con.close()

    def test_upsert_keeps_first_seen_and_clamps_future_times(self):
        con = store.connect(":memory:")
        row = {"source": "usgs", "source_id": "a", "category": "disaster.earthquake", "lat": 1, "lng": 1,
               "event_time": "2026-11-30 04:00:00"}
        store.upsert(con, [row], "2026-11-30 03:50:00.000001")
        self.assertEqual(store.delay_min(con, "2026-11-30 03:50:00.000001", {"usgs"}), 0)
        store.upsert(con, [row | {"event_time": "2026-11-30 03:30:00"}], "2026-11-30 03:55:00.000001")
        self.assertEqual(con.execute("SELECT event_time, seen_at FROM events").fetchall(),
                         [("2026-11-30 03:30:00", "2026-11-30 03:50:00.000001")])  # updated, first arrival kept
        self.assertIsNone(store.delay_min(con, "2026-11-30 03:55:00.000001", {"usgs"}))  # no new rows in that pull
        con.close()

    def test_dedup_keeps_same_id_from_two_sources(self):
        rows = [{"source": "rss-a", "source_id": "Flood"}, {"source": "rss-b", "source_id": "Flood"}, {"source": "rss-a", "source_id": "Flood"}]
        self.assertEqual(len(common.dedup(rows)), 2)

    def test_history_jobs_skip_stored_months(self):
        con = store.connect(":memory:")
        store.mark_covered(con, "usgs", "2026-10")
        jobs = ingest.history_jobs(con, datetime(2026, 10, 1, tzinfo=timezone.utc), ["usgs", "eonet"])
        con.close()
        months = {(n, f"{s:%Y-%m}") for n, s, e in jobs}
        self.assertIn(("eonet", "2026-10"), months)
        self.assertNotIn(("usgs", "2026-10"), months)

    def test_history_jobs_fetch_whole_months(self):
        # a mid-month start must not fetch half a month and then mark the whole month covered
        con = store.connect(":memory:")
        jobs = ingest.history_jobs(con, datetime(2026, 8, 15, tzinfo=timezone.utc), ["usgs"])
        con.close()
        self.assertEqual(jobs[-1][1], datetime(2026, 8, 1, tzinfo=timezone.utc))

    def test_env_file_fills_unset_variables_only(self):
        import os
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, ".env")
            with open(path, "w", encoding="utf-8") as f:
                f.write("# comment\nHM_TEST_A=one\nHM_TEST_B = 'two'\n\nHM_TEST_C=three\n")
            with mock.patch.dict(os.environ, {"HM_TEST_C": "set"}):
                ingest.load_env(path)
                self.assertEqual((os.environ["HM_TEST_A"], os.environ["HM_TEST_B"], os.environ["HM_TEST_C"]),
                                 ("one", "two", "set"))
            ingest.load_env(os.path.join(d, "missing"))  # no file: nothing happens

    def test_months_newest_first_clipped_to_since(self):
        utc = timezone.utc
        w = list(ingest.months(datetime(2025, 12, 15, tzinfo=utc), datetime(2026, 2, 10, 12, tzinfo=utc)))
        self.assertEqual([(s.date().isoformat(), e.date().isoformat()) for s, e in w],
                         [("2026-02-01", "2026-02-10"), ("2026-01-01", "2026-02-01"), ("2025-12-15", "2026-01-01")])

    def test_gdelt_v1_row_needs_articles(self):
        r = [""] * 58
        r[0], r[1], r[26], r[28], r[33], r[49], r[50], r[53], r[54] = "9", "20150301", "141", "14", "12", "4", "Kyiv", "50.4", "30.5"
        r[25], r[32], r[56] = "1", "4", "20150301"
        r[57] = "https://example.com/news/thousands-march-in-kyiv-today"
        e = gdelt.parse_gdelt_row(r, gdelt.GDELT1)
        self.assertEqual((e["category"], e["event_time"], e["time_precision"], e["time_kind"], e["lat"], e["title"]),
                         ("unrest.protest", "2015-03-01 12:00:00", "day", "reported", 50.4, "Thousands march in kyiv today"))
        self.assertEqual((e["place"], e["severity"]), ("Kyiv", "12 articles, 4 sources"))
        r[1] = "20100101"  # an article looking back at 2010: not a current event
        self.assertIsNone(gdelt.parse_gdelt_row(r, gdelt.GDELT1))
        r[1], r[33] = "20150301", "3"
        self.assertIsNone(gdelt.parse_gdelt_row(r, gdelt.GDELT1))
        r[33], r[25] = "12", "0"  # not the article's main event
        self.assertIsNone(gdelt.parse_gdelt_row(r, gdelt.GDELT1))

    def test_police_pages_past_cap(self):
        row = {"incident_id": "1", "start_date": "2026-11-26T18:12:00.000", "crimename2": "Robbery", "latitude": "39.1", "longitude": "-77.1"}
        pages = [[{**row, "incident_id": str(i)} for i in range(3)], [row]]
        urls = []
        with mock.patch.object(police, "SOCRATA_LIMIT", 3), \
             mock.patch.object(police, "get", lambda u: urls.append(u) or json.dumps(pages[len(urls) - 1]).encode()):
            rows = police.fetch_police("montgomery-md", datetime(2026, 1, 1), datetime(2026, 2, 1))
        self.assertEqual(len(rows), 4)
        self.assertIn("%24offset=3", urls[1])
        self.assertIn("start_date+%3C+%272026-02-01%27", urls[0])


class Store(unittest.TestCase):
    def setUp(self):
        self.con = store.connect(":memory:")
        base = {"source": "t", "title": None, "detail": None, "url": None}
        store.upsert(self.con, [
            {**base, "source_id": "1", "category": "unrest.protest", "event_time": "2026-11-20 10:00:00", "lat": 10.01, "lng": 20.01},
            {**base, "source_id": "2", "category": "unrest.protest", "event_time": "2026-11-20 23:59:59", "lat": 10.02, "lng": 20.02},
            {**base, "source_id": "3", "category": "disaster.flood", "event_time": "2026-11-21 00:00:00", "lat": 10.0, "lng": 20.0},
            {**base, "source_id": "1", "category": "unrest.protest", "event_time": "2026-11-20 10:00:00", "lat": 10.01, "lng": 20.01},
        ])

    def tearDown(self):
        self.con.close()

    def f(self, **qs):
        return store.parse_filters({k: [v] for k, v in qs.items()})

    def test_days_follow_the_viewers_time_zone(self):
        # UTC+8 (tz=-480): local 2026-11-21 runs from 2026-11-20 16:00 to 2026-11-21 16:00 UTC
        self.assertEqual(store.utc_bounds(self.f(start="2026-11-21", end="2026-11-21", tz="-480")),
                         ("2026-11-20 16:00:00", "2026-11-21 16:00:00"))
        cells = store.heatmap(self.con, self.f(start="2026-11-21", end="2026-11-21", tz="-480"))
        self.assertEqual(sum(c[2] for c in cells), 2)  # 23:59:59 and 00:00:00 UTC are both Nov 21 in UTC+8
        with self.assertRaises(ValueError):
            self.f(tz="9999")

    def test_hours_limits_the_range_to_the_last_hours(self):
        now = datetime(2026, 11, 21, 6, tzinfo=timezone.utc)
        with mock.patch.object(store, "datetime", wraps=datetime) as dt:
            dt.now.return_value = now
            lo, hi = store.utc_bounds(self.f(start="2026-11-20", end="2026-11-21", hours="24"))
        self.assertEqual((lo, hi), ("2026-11-20 06:00:00", "2026-11-22 00:00:00"))  # not 2026-11-20 00:00
        with self.assertRaises(ValueError):
            self.f(hours="-1")

    def test_old_table_is_kept_and_new_columns_default(self):
        import sqlite3
        con = sqlite3.connect(":memory:")
        con.execute("CREATE TABLE events (source, source_id, category, event_time, lat, lng, title, detail, url)")
        con.execute("INSERT INTO events VALUES ('t', '1', 'unrest.protest', '2026-01-01 00:00:00', 1, 1, 'x', 'y', 'z')")
        store._migrate(con)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM events_v1").fetchone()[0], 1)
        store.upsert(con, [{"source": "t", "source_id": "2", "category": "unrest.protest", "event_time": "2026-01-01 00:00:00",
                            "lat": 1, "lng": 1}])
        self.assertEqual(con.execute("SELECT time_kind, time_precision, located FROM events").fetchone(), ("occurred", "exact", "point"))
        con.close()

    def test_upgrade_keeps_old_rows_when_connections_race(self):
        import os, sqlite3, tempfile, threading
        path = os.path.join(tempfile.mkdtemp(), "old.db")
        old = sqlite3.connect(path)
        old.execute("CREATE TABLE events (source, source_id, category, event_time, lat, lng, title, detail, url)")
        old.executemany("INSERT INTO events VALUES ('t', ?, 'unrest.protest', '2026-01-01 00:00:00', 1, 1, 'x', 'y', 'z')",
                        [(str(i),) for i in range(50)])
        old.commit()
        old.close()
        errors = []
        def open_store():
            try:
                store.connect(path).close()
            except Exception as e:
                errors.append(e)
        threads = [threading.Thread(target=open_store) for _ in range(8)]  # the server opens several at once
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        con = sqlite3.connect(path)
        self.assertEqual((errors, con.execute("SELECT COUNT(*) FROM events_v1").fetchone()[0]), ([], 50))
        self.assertEqual(con.execute("SELECT COUNT(*) FROM sqlite_master WHERE name LIKE 'events_v1%'").fetchone()[0], 1)
        con.close()

    def test_meta_counts_within_range(self):
        m = store.meta(self.con, self.f(start="2026-11-21", end="2026-11-21"))
        counts = {c["id"]: c["count"] for c in m["categories"]}
        self.assertEqual((counts["unrest.protest"], counts["disaster.flood"]), (0, 1))

    def test_upsert_dedups_by_source_id(self):
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM events").fetchone()[0], 3)

    def test_heatmap_aggregates_and_filters(self):
        cells = store.heatmap(self.con, self.f(start="2026-11-20", end="2026-11-20", zoom="2"))
        self.assertEqual([c[2] for c in cells], [2])  # end date is inclusive, next day excluded
        cells = store.heatmap(self.con, self.f(start="2026-11-20", end="2026-11-21", categories="disaster.flood"))
        self.assertEqual([c[2] for c in cells], [1])
        self.assertEqual(store.heatmap(self.con, self.f(start="2026-11-20", end="2026-11-21", bbox="0,0,5,5")), [])

    def test_parse_filters_rejects_bad_input(self):
        for qs in ({"categories": "drop table"}, {"start": "2026-13-01"}, {"start": "2026-11-02", "end": "2026-11-01"},
                   {"bbox": "1,2,3"}, {"zoom": "x"}):
            with self.assertRaises(ValueError):
                self.f(**qs)

    def test_evidence_comes_from_the_source_and_filters(self):
        base = {"category": "conflict.armed", "event_time": "2026-11-22 10:00:00", "lat": 30, "lng": 30}
        store.upsert(self.con, [{**base, "source": s, "source_id": s} for s in ("gdelt", "rss-bbc", "google-news", "mastodon", "usgs")])
        ev = dict(self.con.execute("SELECT source, evidence FROM events WHERE event_time = '2026-11-22 10:00:00'"))
        self.assertEqual(ev, {"gdelt": "coded", "rss-bbc": "headline", "google-news": "headline", "mastodon": "social", "usgs": "official"})
        day = {"start": "2026-11-22", "end": "2026-11-22"}
        self.assertEqual(sum(c[2] for c in store.heatmap(self.con, self.f(**day, evidence="official,coded"))), 2)
        armed = next(c for c in store.meta(self.con, self.f(**day))["categories"] if c["id"] == "conflict.armed")
        self.assertEqual((armed["topic"], armed["count"], armed["evidence"]["headline"]), ("conflict", 5, 2))
        with self.assertRaises(ValueError):
            self.f(evidence="rumour")

    def test_v2_rows_are_refiled_by_topic(self):
        import sqlite3
        con = sqlite3.connect(":memory:")
        con.execute("CREATE TABLE events (source, source_id, category, event_time, time_kind, title, detail, severity, lat, lng)")
        con.executemany("INSERT INTO events VALUES (?, ?, ?, '2026-01-01 00:00:00', 'reported', ?, ?, NULL, 1, 1)", [
            ("rss-bbc", "1", "headline.crime", "Gunman kills two in Paris", None),
            ("rss-bbc", "2", "headline.crime", "Two held in Paris", None),  # no word left: the old kind decides
            ("mastodon", "3", "social.disaster", "Big flood in Paris", None),
            ("google-news", "4", "headline.other", "Budget vote", None),
            ("gdelt", "5", "civil.protest", "x", "Coded as: Violent protest or riot"),
            ("gdelt", "6", "crime.bombing", "x", None)])
        con.execute("PRAGMA user_version = 2")
        store._migrate(con)
        self.assertEqual(con.execute("SELECT category, evidence FROM events ORDER BY source_id").fetchall(),
                         [("crime.violent", "headline"), ("crime.other", "headline"), ("disaster.flood", "social"),
                          ("news.other", "headline"), ("unrest.riot", "coded"), ("conflict.bombing", "coded")])
        self.assertEqual(con.execute("PRAGMA user_version").fetchone()[0], store.SCHEMA_VERSION)
        self.assertIn("seen_at", {r[1] for r in con.execute("PRAGMA table_info(events)")})
        con.close()

    def test_meta_counts(self):
        m = store.meta(self.con)
        self.assertEqual({c["id"]: c["count"] for c in m["categories"]}["unrest.protest"], 2)
        self.assertEqual(date.fromisoformat(m["last"][:10]), date(2026, 11, 21))


if __name__ == "__main__":
    unittest.main()
