"""python -m unittest -v"""
import csv
import http.client
import io
import json
import math
import socket
import sqlite3
import threading
import time
import unittest
import zipfile
from unittest import mock
from datetime import date, datetime, timedelta, timezone

import ingest
import store
from sources import common, conflict, gdelt, hazards, keywords, news, places, social, traffic


def gdelt_row(root="14", geo_type="4", lat="10.5", lng="20.5"):
    r = [""] * 61
    r[0], r[26], r[28], r[51], r[52], r[56], r[57] = "123", root + "1", root, geo_type, "Manila, Philippines", lat, lng
    r[1], r[25], r[33], r[32] = "20261127", "1", "3", "2"  # SQLDATE, IsRootEvent, NumArticles, NumSources
    r[59], r[60] = "20261127154500", "https://example.com/a"
    return r


class Parsers(unittest.TestCase):
    def test_gdelt_keeps_protest_with_city_geo(self):
        e = gdelt.parse_gdelt_row(gdelt_row())
        self.assertEqual((e["source_id"], e["country"], e["event_time"]), ("123", "Philippines", "2026-11-27 15:45:00"))

    def test_gdelt_drops_other_codes_and_country_centroids(self):
        self.assertIsNone(gdelt.parse_gdelt_row(gdelt_row(root="04")))
        self.assertIsNone(gdelt.parse_gdelt_row(gdelt_row(geo_type="1")))
        self.assertIsNone(gdelt.parse_gdelt_row(gdelt_row(lat="")))

    def test_gdelt_file_with_a_stray_quote_keeps_its_other_rows(self):
        a, b = gdelt_row(), gdelt_row()
        a[6], b[0], b[60] = '"MAYOR', "124", "https://example.com/b"  # GDELT does not quote: this is a plain character
        packed = io.BytesIO()
        with zipfile.ZipFile(packed, "w") as z:
            z.writestr("x.CSV", "\n".join("\t".join(r) for r in (a, b)))
        with mock.patch.object(gdelt, "get", lambda url: packed.getvalue()):
            self.assertEqual([r["source_id"] for r in gdelt._gdelt_file("x")], ["123", "124"])

    def test_gdelt_drops_villages_found_in_national_words_and_foreign_places(self):
        at = lambda place: gdelt.parse_gdelt_row([*gdelt_row()[:52], place, *gdelt_row()[53:]])
        for place in ("Philippine, Benguet, Philippines", "Malaca, Pangasinan, Philippines", "Labuan, Labuan, Malaysia",
                      "South China Sea, Brunei (general), Brunei", ""):
            self.assertIsNone(at(place), place)
        self.assertIsNotNone(at("Davao City, Davao City, Philippines"))
        con = store.connect(":memory:")  # stored before the rule: a restart drops them, as a pull would
        row = {"source": "gdelt", "category": "crime.arrest", "event_time": "2026-12-13 10:00:00", "lat": 16.45, "lng": 120.55}
        store.upsert(con, [row | {"source_id": "1", "place": "Philippine, Benguet, Philippines", "url": "https://x.org/senate-hears-budget"},
                           row | {"source_id": "2", "place": "Baguio, Benguet, Philippines", "url": "https://x.org/2-shot-dead-in-manila"}])
        with mock.patch.object(places, "_gazetteer", {"manila": (1_600_000, 14.6, 121.0, "Manila")}):
            self.assertEqual(store.replace_all(con), (1, 1))  # the headline in the link files and places it
            self.assertEqual(con.execute("SELECT source_id, place, category FROM events").fetchall(), [("2", "Manila", "crime.homicide")])
            self.assertEqual(store.replace_all(con), (0, 0))
            self.assertIsNone(gdelt.confirmed(row | {"url": "https://x.org/two-shot-dead"}))  # no place in it
            self.assertIsNone(gdelt.confirmed(row | {"url": "https://x.org/123456"}))  # no headline at all
        con.close()

    def test_gdelt_takes_assaults_and_arrests(self):
        taken = lambda code: gdelt.parse_gdelt_row([*gdelt_row()[:26], code, *gdelt_row()[27:]]) is not None
        self.assertEqual([c for c in ("145", "171", "173", "1823", "190", "204", "042") if taken(c)], ["145", "173", "1823", "190", "204"])

    def test_headline_from_url_slug(self):
        self.assertEqual(gdelt.headline("https://x.com/2026/11/27/police-arrest-two-after-stabbing.html"), "Police arrest two after stabbing")
        self.assertEqual(gdelt.headline("https://x.co.uk/news/26768250.home-office-responds-to-plans"), "Home office responds to plans")
        self.assertIsNone(gdelt.headline("https://allafrica.com/stories/202611270131.html"))
        # the counts are part of the headline, ids are not, and an escaped sign is read
        self.assertEqual(gdelt.headline("https://x.com/7-hurt-cotabato-town-gun-attack"), "7 hurt cotabato town gun attack")
        self.assertEqual(gdelt.headline("https://x.com/girl-killed-in-suspected-robbery-1840462"), "Girl killed in suspected robbery")
        self.assertEqual(gdelt.headline("https://x.com/davao-fires-in-2026-reach-%E2%82%B1270-million/"), "Davao fires in 2026 reach ₱270 million")
        self.assertIsNone(gdelt.headline("https://x.com/2026-12-24-news-123"))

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

    def test_gdacs_dates_are_the_same_day_from_either_feed(self):
        feed = """<rss xmlns:gdacs="http://www.gdacs.org" xmlns:geo="http://www.w3.org/2003/01/geo/wgs84_pos#"><item><title>Flood</title>
            <gdacs:fromdate>Sun, 27 Dec 2026 01:00:00 GMT</gdacs:fromdate><geo:Point><geo:lat>15</geo:lat><geo:long>121</geo:long></geo:Point>
            <gdacs:eventtype>FL</gdacs:eventtype><gdacs:eventid>1104332</gdacs:eventid></item></rss>"""
        copy = {"events": [{"id": "A", "title": "Flood", "categories": [{"id": "floods"}],
                            "sources": [{"id": "GDACS", "url": "https://www.gdacs.org/report.aspx?eventtype=FL&eventid=1104332"}],
                            "geometry": [{"date": "2026-12-26T20:00:00Z", "type": "Point", "coordinates": [121, 15]}]}]}
        for (e,) in (hazards.parse_gdacs_rss(feed), hazards.parse_eonet(copy)):
            self.assertEqual((e["source_id"], e["event_time"], e["time_precision"]), ("FL1104332", "2026-12-27 12:00:00", "day"))
        con = store.connect(":memory:")  # one stored before: a restart puts it on its day, once
        store.upsert(con, [{**e, "event_time": "2026-11-28 20:00:00", "time_precision": "exact"}])
        for _ in range(2):
            store.replace_all(con)
            self.assertEqual(con.execute("SELECT event_time, time_precision FROM events").fetchall(), [("2026-11-29 12:00:00", "day")])
        con.close()

    def test_headlines_dated_to_the_day_claim_no_clock_time(self):
        def feed(when):
            return f"<rss><item><title>Two killed in Manila fire - Inquirer</title><link>https://x.org/a</link><pubDate>{when}</pubDate></item></rss>"

        def precision(when, source):
            return next(news.parse_news(feed(when), source))["time_precision"]
        self.assertEqual(precision("Tue, 29 Dec 2026 00:00:00 +0800", "rss-philstar"), "day")
        self.assertEqual(precision("Tue, 29 Dec 2026 09:12:00 +0800", "rss-philstar"), "exact")
        self.assertEqual(precision("Thu, 10 Jul 2025 07:00:00 GMT", "google-news"), "day")
        self.assertEqual(precision("Thu, 10 Jul 2025 07:00:00 GMT", "rss-gma"), "exact")  # 15:00 in Manila: a real time
        con = store.connect(":memory:")
        stored = lambda: con.execute("SELECT event_time, time_precision FROM events").fetchall()
        store.upsert(con, list(news.parse_news(feed("Tue, 08 Dec 2026 05:12:00 GMT"), "google-news")))
        store.upsert(con, list(news.parse_news(feed("Tue, 08 Dec 2026 08:00:00 GMT"), "google-news")))
        self.assertEqual(stored(), [("2026-12-08 05:12:00", "exact")])  # listed again by date only: the first time stays, and stays exact
        con.execute("UPDATE events SET event_time = '2026-12-08 08:00:00'")
        store.replace_all(con)
        self.assertEqual(stored(), [("2026-12-08 08:00:00", "day")])  # stored before the rule
        con.close()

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
        self.assertEqual(e["url"], "https://firms.modaps.eosdis.nasa.gov/map/#d:2026-11-26;@-66.97878,8.78987,12.0z")  # that day and spot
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

    def test_alert_category_reads_the_event_words(self):
        self.assertEqual([hazards.alert_category(e) for e in ("Typhoon Warning", "Flood Advisory", "Grass Fire", "Tsunami")],
                         ["disaster.storm", "disaster.flood", "disaster.wildfire", "disaster.other"])

class Social(unittest.TestCase):
    def setUp(self):  # stub gazetteer: no GeoNames download in tests
        places._gazetteer = {"manila": (1_600_000, 14.6, 120.98, "Manila"), "manila hills": (20_000, 1.0, 1.0, "Manila Hills"),
                             "quezon city": (3_000_000, 14.65, 121.05, "Quezon City")}
        places._areas = {}

    def tearDown(self):
        places._gazetteer = places._areas = None
        places._local = {}

    def test_locate_reads_joined_names_whole_and_towns_within_their_province(self):
        bataan_pilar, bohol_pilar = (40_000, 14.66, 120.57, "Pilar"), (12_000, 9.83, 124.33, "Pilar")
        places._areas = {"agusan del sur": (700_000, 8.5, 125.9, "Agusan del Sur", "13.03"),
                         "davao oriental": (590_042, 7.3, 126.3, "Davao Oriental", "11.26"),
                         "bohol": (1_300_000, 9.85, 124.2, "Bohol", "07.11"), "cebu": (1_412_726, 10.4, 123.8, "Cebu", "07.21")}
        places._gazetteer |= {"cagayan de oro": (741_617, 8.48, 124.65, "Cagayan de Oro"), "pilar": bataan_pilar,
                              "davao": (1_848_947, 7.07, 125.61, "Davao"), "mati": (105_908, 6.96, 126.22, "Mati"),
                              "cebu": (965_332, 10.32, 123.89, "Cebu City"), "toledo city": (206_692, 10.38, 123.64, "Toledo")}
        places._local = {("pilar", "07.11"): bohol_pilar, ("pilar", "03.07"): bataan_pilar,
                         ("mati", "11.26"): (105_908, 6.96, 126.22, "Mati"),
                         ("toledo city", "07.21"): (206_692, 10.38, 123.64, "Toledo"),
                         ("cebu", "07.21"): (965_332, 10.32, 123.89, "Cebu City")}
        where = lambda text: (places.locate(text) or (None,) * 4)[2:]
        self.assertEqual(where("Dengue cases in Agusan del Sur reach 4,800"), ("area", "Agusan del Sur"))
        self.assertEqual(where("Flood in Cagayan de Oro"), ("name", "Cagayan de Oro"))
        self.assertEqual(where("Fire in Mati, Davao Oriental"), ("name", "Mati"))  # "Davao Oriental" is not Davao City
        self.assertEqual(places.locate("Shooting in Pilar, Bohol")[:2], (9.83, 124.33))  # not the bigger Pilar, Bataan
        self.assertEqual(places.locate("Shooting in Pilar")[:2], (14.66, 120.57))
        self.assertEqual(where("Landslide in Toledo City, Cebu"), ("name", "Toledo"))  # the province, not Cebu City
        self.assertEqual(where("Robbery in Pilar, Agusan del Sur"), ("area", "Agusan del Sur"))  # no such Pilar listed
        places._gazetteer["san jose"] = (143_495, 12.35, 121.07, "San Jose")
        self.assertEqual(where("Fire in San Jose, Bohol"), ("area", "Bohol"))  # "Jose" of a place is not "Jose Rizal"
        self.assertEqual(where("Fire hits QC building"), ("name", "Quezon City"))
        self.assertEqual(where("Weak mag. 2.5 earthquake - 36 km E of Mati (Davao Oriental), 10:30 pm (Manila time)"),
                         ("name", "Mati"))  # a clock is not a place

    def test_a_report_sits_in_the_barangay_it_names(self):
        places._gazetteer |= {"bacolod": (600_000, 10.676, 122.951, "Bacolod City"), "cebu": (965_332, 10.3167, 123.8907, "Cebu City"),
                              "kipit": (2_000, 1.0, 1.0, "Kipit"), "banilad": (3_000, 13.97, 120.71, "Banilad"),
                              "dasmariñas": (700_000, 14.3294, 120.9367, "Dasmariñas"), "baguio": (366_358, 16.4164, 120.5931, "Baguio")}
        places._areas = {"laguna": (3_000_000, 14.2, 121.4, "Laguna", "40.33"), "nueva ecija": (2_300_000, 15.6, 121.0, "Nueva Ecija", "03.47")}
        place = lambda title, text="": (news.place_of(title, text) or (None,) * 4)[3]
        # the town after the barangay beats the dateline
        self.assertEqual(place("Truck hits bus in Negros", "BACOLOD CITY, Philippines — A truck slammed into a bus in Barangay Bulwang, Mabinay, "
                               "Negros Oriental, on Saturday"), "Bulwang, Mabinay")
        lat, lng, located, _ = news.place_of("Sunog sa Brgy. Paliparan 1, Dasmariñas City", "")  # "1" is "I" in the list
        self.assertEqual((lat, lng, located), (14.2894, 120.9888, "name"))
        self.assertEqual(place("Fire in Cebu City", "A fire hit Barangay Pasil on Monday"), "Pasil, Cebu City")
        self.assertEqual(place("Banilad house fire", "CEBU CITY, Philippines — A fire in Barangay Banilad, Cebu City"), "Banilad, Cebu City")
        self.assertEqual(place("Cop killed", "Nabaril sa Brgy. Kipit, Labason, Zamboanga del Norte"), "Kipit, Labason")  # not the Kipit elsewhere
        # whose barangay it is; a town elsewhere of the same name; a barangay the list does not have
        self.assertEqual(place("Man shot in Manila", "The victim, a resident of Purok 2, Barangay Tondo, died"), "Manila")
        self.assertIsNone(places.in_barangay("shot in Barangay San Vicente, Santa Cruz, Laguna", None, None))
        self.assertEqual(place("Fire in Cebu City", "A fire hit Barangay Nowhere on Monday"), "Cebu City")
        self.assertEqual(place("7 die in Baguio, Nueva Ecija fires"), "Baguio")  # two places, not one in the other
        self.assertIsNone(news.file_headline("rss-bombo-iloilo", "Bombo", None, "34 patay sa landslide sa Peru", "Barangay Pasil, Cebu City"))

    def test_locate_falls_back_to_a_named_province(self):
        places._areas = {"pampanga": (2_586_446, 15.07, 120.66, "Pampanga"), "leyte": (2_626_970, 10.86, 124.88, "Leyte"),
                         "cebu": (1_412_726, 10.4, 123.8, "Cebu")}
        places._gazetteer |= {"angeles": (462_928, 15.15, 120.58, "Angeles City"), "leyte": (40_000, 11.37, 124.48, "Leyte"),
                              "cebu": (965_332, 10.32, 123.89, "Cebu City"), "general santos": (722_059, 6.11, 125.17, "General Santos")}
        where = lambda text: (places.locate(text) or (None,) * 4)[2:]
        self.assertEqual(where("10 vehicles collide on SCTEX in Pampanga"), ("area", "Pampanga"))
        self.assertEqual(where("Shooting in Angeles, Pampanga"), ("name", "Angeles City"))  # a town beats its province
        self.assertEqual(where("Flood in Leyte"), ("area", "Leyte"))  # a small namesake town yields to the province
        self.assertEqual(where("Fire in Cebu"), ("name", "Cebu City"))  # a big city keeps its name
        self.assertEqual(where("Rider killed sa GenSan"), ("name", "General Santos"))
        self.assertEqual(where("Crowds at Pampanga Park"), (None, None))

    def test_download_keeps_towns_and_provinces(self):
        import io, os, tempfile, zipfile
        row = lambda name, cls, code, pop: "\t".join(["1", name, name, "", "1.0", "2.0", cls, code, "PH"] + [""] * 5 + [pop]) + "\n"
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("PH.txt", row("Cebu City", "P", "PPLA", "965332") + row("Tiny", "P", "PPL", "10")
                       + row("Province of Pampanga", "A", "ADM2", "2586446") + row("Capital District", "A", "ADM2", "0")
                       + row("Cotabato City", "A", "ADM2", "383383"))
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(places, "GEONAMES_FILE", os.path.join(d, "towns.txt")), \
                mock.patch.object(places, "AREAS_FILE", os.path.join(d, "provinces.txt")), \
                mock.patch.object(places, "get", lambda url: buf.getvalue()):
            towns, provinces = places._load_gazetteer(), places._load_areas()  # the first load downloads both
        self.assertEqual(sorted(towns), ["cebu", "cebu city"])
        self.assertEqual(provinces, {"pampanga": (2586446, 1.0, 2.0, "Pampanga", ".")})  # districts and cities are not provinces

    def test_headlines_with_no_place_go_nationwide_or_nowhere(self):
        places._gazetteer |= {"cebu": (965_332, 10.32, 123.89, "Cebu City"), "iloilo": (473_728, 10.7, 122.56, "Iloilo")}

        def where(title, source="rss-inquirer", link="https://x.ph/news/a"):
            rss = (f"<rss><item><title>{title}</title><link>{link}</link>"
                   "<pubDate>Fri, 27 Nov 2026 10:00:00 GMT</pubDate></item></rss>").encode()
            rows = list(news.parse_news(rss, source))
            return (rows[0]["located"], rows[0]["place"]) if rows else None
        self.assertIsNone(where("Senate OKs P7.2-T budget for 2027"))  # the government at work is not bad news
        self.assertEqual(where("DOH records 170 HIV deaths"), ("country", "Nationwide"))
        self.assertEqual(where("Philippines, Vietnam hunt drug smugglers after 3 killed"), ("country", "Nationwide"))
        self.assertIsNone(where("US Senate aide shot dead"))  # an institution abroad
        self.assertIsNone(where("Israel confirms Hamas leader killed in Gaza airstrike"))
        self.assertEqual(where("Two boys drown in river"), ("country", "Nationwide"))  # names no place: the shelf
        self.assertIsNone(where("OIL PRICE WATCH as of Dec. 8"))  # not serious news
        self.assertIsNone(where("EDITORIAL — Give them help, not threats", "rss-freeman"))
        self.assertIsNone(where("Looking away", "rss-freeman", "https://www.philstar.com/opinion/2026/12/08/1/looking-away"))
        self.assertIsNone(where("SOUTH OF THE 8TH PARALLEL | Beyond the Island", "rss-mindanews"))
        # a regional paper's story naming no place is not pinned on the paper's city: it names no place
        self.assertEqual(where("Two hurt in food park fire", "rss-panaynews"), ("country", "Nationwide"))
        self.assertEqual(where("Two hurt in food park fire", "rss-sunstar", "https://www.sunstar.com.ph/superbalita-cebu/x"),
                         ("country", "Nationwide"))
        self.assertIsNone(where("Chile nabs 14 French athletes", "rss-panaynews"))  # world news from a regional paper
        for section in ("sports/basketball", "entertainment", "business", "world"):  # what the outlet itself files elsewhere
            self.assertIsNone(where("Man shot dead in Manila", link=f"https://x.ph/{section}/a"), section)
        self.assertIsNone(where("Weak mag. 2.1 earthquake - Manila"))  # USGS and EMSC have the quake at its exact point

    def test_google_news_takes_only_philippine_stories(self):
        def got(title, outlet):
            rss = (f"<rss><item><title>{title} - {outlet}</title><link>https://g.co/1</link>"
                   "<pubDate>Fri, 27 Nov 2026 10:00:00 GMT</pubDate></item></rss>").encode()
            return bool(list(news.parse_news(rss, "google-news")))
        self.assertFalse(got("Lake Cumberland reports first measles cases", "WKYT"))
        self.assertFalse(got("Man shot dead at market", "Chicago Tribune"))
        self.assertTrue(got("Man shot dead at market", "Daily Tribune"))
        self.assertTrue(got("Fire in Manila kills three", "Reuters"))  # an outlet abroad, a place here

    def test_gma_stories_keep_one_id_and_a_link_that_opens(self):
        link = "https://www.gmanetwork.com/news/topstories/metro/123456/fire-in-manila/story/"
        rss = (f"<rss><item><title>Fire in Manila</title><guid>tag:x</guid><link>{link}</link>"
               "<pubDate>Fri, 27 Nov 2026 10:00:00 GMT</pubDate></item></rss>").encode()
        (r,) = news.parse_news(rss, "rss-gma")
        self.assertEqual((r["source_id"], r["url"]), ("tag:gmanetwork.com:news_story-123456", link))

    def test_an_article_places_a_story_its_feed_does_not(self):
        body = "A man was shot dead in Manila on Monday night, police said, and the gunman fled on a motorcycle toward the river."
        page = f'<script type="application/ld+json">{json.dumps({"@graph": [{"articleBody": body}]})}</script>'
        self.assertEqual(news.article_lead(page), body)
        escaped = "&amp;amp;lt;!-- wp:image --&amp;amp;gt;&amp;amp;lt;p&amp;amp;gt;" + body
        self.assertEqual(news.article_lead(page.replace(body, escaped)), body)
        self.assertEqual(news.article_lead(f"<nav><p>{'menu ' * 20}</p></nav><p>{body}</p><p>Short.</p>"), body)
        self.assertEqual(news.article_lead("<script type='application/ld+json'>{bad</script>"), "")
        row = {"source": "rss-abscbn", "source_id": "1", "category": "crime.homicide", "event_time": "2026-12-10 10:00:00",
               "lat": 12.8797, "lng": 121.774, "located": "country", "place": "Nationwide", "title": "Man shot dead by gunman",
               "actors": "ABS-CBN", "url": "https://x.ph/a", "detail": None}
        self.assertTrue(news.wants_article(row))
        self.assertFalse(news.wants_article(row | {"title": "Senate probes killing of man"}))  # told in the capital
        town = row | {"located": "name", "place": "Manila", "title": "Man shot dead by gunman in Manila"}
        self.assertTrue(news.wants_article(town))  # the article may name the barangay
        self.assertFalse(news.wants_article(town | {"detail": "x" * 400}) or news.wants_article(town | {"place": "Pasil, Cebu City"}))
        self.assertEqual(news.placed_by_article(town, body), town)  # it does not
        self.assertEqual(news.placed_by_article(row, body)["place"], "Manila")
        self.assertEqual(news.placed_by_article(row, "Fire razes homes in Manila while residents slept, officials say."), row)  # another story
        con = store.connect(":memory:")
        with mock.patch.object(ingest, "read_leads", return_value={"https://x.ph/a": body}) as read:
            for _ in range(2):  # the second pull has it stored
                self.assertEqual(ingest.with_articles(con, [row])[0]["place"], "Manila")
            self.assertEqual([c.args[0] for c in read.call_args_list], [["https://x.ph/a"], []])
        con.close()

    def test_articles_are_read_only_where_robots_txt_allows(self):
        def get(url, **_):
            if url.endswith("robots.txt"):
                if "down" in url:
                    raise OSError("timed out")
                return b"User-agent: *\nDisallow: /private/"
            return b"<p>" + b"A man was shot dead in Manila on Monday night, police said on Tuesday." + b"</p>"
        with mock.patch.object(news, "get", get), mock.patch.object(news, "_robots", {}), mock.patch.object(news.time, "sleep"):
            got = news.read_leads(["https://a.ph/news/1", "https://a.ph/private/2", "https://down.ph/3"])
        self.assertEqual(list(got), ["https://a.ph/news/1"])

    def test_locate_prefers_post_coordinates_then_biggest_city(self):
        self.assertEqual(places.locate("Flood in Manila", '<a href="https://maps.google.com/maps?q=10.5,-20.25">'),
                         (10.5, -20.25, "point", None))
        self.assertEqual(places.locate("Riot near Manila Hills and Quezon City"), (14.65, 121.05, "name", "Quezon City"))
        self.assertIsNone(places.locate("protest in manila today"))  # lowercase names are not matched
        self.assertIsNone(places.locate("Big earthquake", "geo:95.0,10.0"))  # out-of-range coords ignored
        places._gazetteer |= {"lucena": (270_000, 13.9, 121.6, "Lucena"), "batangas": (330_000, 13.75, 121.05, "Batangas")}
        self.assertEqual(news.place_of("Rider caught with shabu in Batangas City", "LUCENA CITY — Police arrested")[3],
                         "Batangas")  # the headline's town beats where the reporter filed
        self.assertEqual(news.place_of("Rider caught with shabu", "LUCENA CITY — Police arrested")[3], "Lucena")
        # a map link in the summary is a point with no place name: the title's town stands, nothing crashes
        self.assertEqual(news.place_of("Fire in Lucena", "Site: https://maps.google.com/?q=14.6,121.0")[3], "Lucena")

    def test_a_manila_district_beats_the_city_but_not_another_town(self):
        self.assertEqual(places.locate("Student slashed at a bar in Intramuros, Manila"),
                         (14.5904, 120.97533, "name", "Intramuros, Manila"))
        self.assertEqual(places.locate("Fire in TONDO")[3], "Tondo, Manila")
        places._gazetteer |= {"santa ana": (30_000, 18.4, 122.1, "Santa Ana")}
        self.assertEqual(places.locate("Flood in Santa Ana, Cagayan")[3], "Santa Ana")  # the town, not the district
        self.assertEqual(places.locate("Flood in Santa Ana, Manila")[3], "Santa Ana, Manila")
        self.assertTrue(social.philippine("Fire in Tondo tonight", "Tondo, Manila"))  # a district stands as Manila
        # a weather bot writes in capitals: its foreign cities still sink its "MANILA"
        self.assertFalse(social.philippine("ALERT: HOT NIGHT 26C MANILA, 26C DILI; HAZARDOUS SMOKE BEIJING", "Manila"))

    def test_locate_skips_a_name_inside_a_longer_one(self):
        places._gazetteer["san jose"] = places._gazetteer["san fernando"] = (30_000, 15.0, 120.7, "San Jose")
        self.assertIsNone(places.locate("Storm hits San Jose del Monte"))
        self.assertIsNone(places.locate("Arrests in the San Fernando Valley"))
        places._gazetteer["angeles"] = (400_000, 15.15, 120.58, "Angeles City")
        self.assertIsNone(places.locate("Quake reported in Los Angeles"))

    def test_gazetteer_drops_the_city_suffix_and_stop_words(self):
        row = lambda name, pop: "\t".join(["1", name, name, "", "1.0", "2.0", "P", "PPL", "PH"] + [""] * 5 + [pop]) + "\n"
        import os, tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as f:
            f.write(row("Cebu City", "965332") + row("Poblacion", "124554") + row("Jordan", "40000") + row("Ilo", "5000"))
        try:
            with mock.patch.object(places, "GEONAMES_FILE", f.name):
                gaz = places._load_gazetteer()
        finally:
            os.remove(f.name)
        # Poblacion and Jordan are stop words, reachable only as "... City"; Ilo is too short
        self.assertEqual(sorted(gaz), ["cebu", "cebu city", "jordan city", "poblacion city"])
    def test_mastodon_strips_html_and_drops_unplaced(self):
        statuses = [{"uri": "u1", "url": "https://m.s/@a/1", "created_at": "2026-11-27T10:00:00.000Z",
                     "content": "<p>Big <a href='#'>#flood</a> in Manila &amp; suburbs</p>"},
                    {"uri": "u2", "url": None, "created_at": "2026-11-27T10:00:00.000Z", "content": "<p>no place</p>"}]
        e, none = social.parse_mastodon(statuses, "disaster.flood")
        self.assertIsNone(none)
        self.assertEqual((e["title"], e["lat"], e["event_time"], e["category"]),
                         ("Big #flood in Manila & suburbs", 14.6, "2026-11-27 10:00:00", "disaster.flood"))

    def test_links_and_ids_hold_no_handle(self):
        fb = "https://www.facebook.com/"
        for source, sid, url, want in (
                ("mastodon", "https://m.s/users/ana/statuses/12", "https://m.s/@ana/12", "https://m.s/statuses/12"),
                ("mastodon", "https://m.s/users/ana/statuses/12", "https://m.s/users/ana/statuses/12", "https://m.s/statuses/12"),
                ("mastodon", "https://p.x/p/ana/12", "https://p.x/p/ana/12", None),
                ("telegram", "12", None, None),
                ("bluesky", "at://did:plc:x/app.bsky.feed.post/3k", "https://bsky.app/profile/ana.b/post/3k", "https://bsky.app/profile/did:plc:x/post/3k"),
                ("bluesky", "at://ana.b/app.bsky.feed.post/3k", None, None),
                ("facebook", fb + "ana/posts/12", fb + "ana/posts/12", fb + "12"),
                ("facebook", fb + "ana/videos/a-title/12/", fb + "ana/videos/a-title/12/", fb + "12"),
                ("facebook", fb + "permalink.php?story_fbid=12&id=99", fb + "permalink.php?story_fbid=12&id=99", fb + "12"),
                ("facebook", fb + "99/about", fb + "99/about", None)):  # 99 is the page, not the post
            row = social.without_handle(source, sid, url)
            self.assertEqual(row[1], want)
            self.assertNotIn("ana", " ".join(filter(None, row)))
            self.assertEqual(social.without_handle(source, *row), row)  # a later upgrade runs it again
        # a listed page's post has no other link than one with the page's name
        for source, sid, url, want in (("telegram", "chan/12", None, "https://t.me/chan/12"),
                                       ("facebook", fb + "gma/posts/pfbid0x?ref=embed_page", fb + "gma/posts/pfbid0x?ref=embed_page", fb + "gma/posts/pfbid0x")):
            row = social.without_handle(source, sid, url)
            self.assertEqual(row[1], want)
            self.assertEqual(social.without_handle(source, *row), row)
        self.assertEqual(social.without_handle("instagram", "https://www.instagram.com/p/A/", "u"), ("https://www.instagram.com/p/A/", "u"))

    def test_every_form_of_a_mastodon_address_gives_one_key(self):
        uri, web, plain = "https://m.s/users/ana/statuses/12", "https://m.s/@ana/12", "https://m.s/statuses/12"
        forms = [(uri, web), (web, web), (plain, plain), (uri, None), ("https://m.s/ap/users/7/statuses/12", web),
                 ("0" * 32, plain)]  # the last: a row v11 keyed by its uri
        self.assertEqual(len({social.without_handle("mastodon", *f) for f in forms}), 1)
        self.assertNotEqual(social.without_handle("mastodon", uri, web), social.without_handle("mastodon", "https://n.s/statuses/12", None))

    def test_bluesky_and_reddit_rows(self):
        (b,) = social.parse_bluesky([{"uri": "at://did:plc:x/app.bsky.feed.post/3kabc", "author": {"handle": "a.bsky.social"},
                                      "indexedAt": "2026-11-27T10:00:00.123Z", "record": {"text": "Shooting in Manila"}}], "crime.violent")
        self.assertEqual(b["url"], "https://bsky.app/profile/did:plc:x/post/3kabc")
        listing = {"data": {"children": [
            {"data": {"id": "r1", "title": "Protest in Manila", "permalink": "/r/x/1", "created_utc": 1795780800, "over_18": False}},
            {"data": {"id": "r2", "title": "Protest in Manila", "permalink": "/r/x/2", "created_utc": 1795780800, "over_18": True}}]}}
        (r,) = social.parse_reddit(listing, "unrest.protest")
        self.assertEqual((r["source_id"], r["url"]), ("r1", "https://www.reddit.com/r/x/1"))

    def test_reddit_posts_come_from_google_news(self):
        item = "<item><title>{}</title><link>https://news.google.com/rss/articles/{}</link><pubDate>Sat, 19 Dec 2026 05:00:00 GMT</pubDate></item>"
        feed = "<rss>" + item.format("Loud explosion in Manila - Reddit", "a") + item.format("Best ramen in Manila? - Reddit", "b") + "</rss>"
        with mock.patch.object(social.time, "sleep"), mock.patch.object(social, "get", lambda url, **k: feed):
            (r,) = social.fetch_reddit_index(["makati", " "])  # both searches list it: stored once
        self.assertEqual((r["title"], r["category"], r["place"]), ("Loud explosion in Manila", "conflict.bombing", "Manila"))
        self.assertEqual(r["url"], "https://news.google.com/rss/articles/a")
        with mock.patch.object(social.time, "sleep"), mock.patch.object(social, "get", lambda url, **k: "<rss></rss>"):
            self.assertRaises(ValueError, social.fetch_reddit_index, ["makati"])  # nothing listed at all is a fault, not a quiet day
        self.assertEqual(list(news.parse_news(feed, "google-news")), [])  # a post is not an outlet's report

    def test_social_skips_bots_hidden_posts_and_the_past(self):
        status = {"uri": "u", "url": None, "created_at": "2026-11-27T10:00:00Z", "content": "Flood in Manila"}
        self.assertEqual(list(social.parse_mastodon([status | {"account": {"acct": "b", "bot": True}}], "disaster.flood")), [])
        post = {"uri": "at://did:plc:x/app.bsky.feed.post/1", "indexedAt": "2026-11-27T10:00:00Z", "record": {"text": "Flood in Manila"}}
        for label in ("bot", "!no-unauthenticated"):
            self.assertEqual(list(social.parse_bluesky([post | {"author": {"handle": "a", "labels": [{"val": label}]}}], "x")), [])
        when = "2026-11-27 10:00:00"
        for old in ("Flood in Manila 10 years ago", "Anniversary of the Manila flood", "Manila flood worse than 2016"):
            self.assertIsNone(social.social_row("mastodon", "1", "disaster.flood", when, old, None), old)
        self.assertIsNotNone(social.social_row("mastodon", "1", "disaster.flood", when, "Manila flood, 30 Nov 2026", "https://m.s/@a/1"))
        self.assertIsNone(social.social_row("mastodon", "1", "disaster.flood", when, "Manila flood, 30 Nov 2026", None))  # no link, no proof
        self.assertIsNone(social.social_row("mastodon", "1", "disaster.flood", when, "@ana flood in Manila again?", "https://m.s/@a/1"))  # a reply
        for relay in ("M 4.9 - 10 km N of Manila", "Mww 5.00 earthquake near Manila", "Mag: 4.3 Place : Manila"):
            self.assertIsNone(social.social_row("mastodon", "1", "disaster.earthquake", when, relay, None), relay)
        self.assertIsNotNone(social.social_row("mastodon", "1", "disaster.earthquake", when, "Felt a strong earthquake in Manila", "https://m.s/@a/1"))

    def test_posts_naming_a_small_town_need_a_philippine_word(self):
        places._gazetteer |= {"san antonio": (30_000, 14.95, 120.09, "San Antonio")}
        row = lambda text: social.social_row("bluesky", "at://did:plc:d/app.bsky.feed.post/1", "crime.violent", "2026-12-07 10:00:00", text, None)
        self.assertIsNone(row("ICE officer shoots man in San Antonio"))  # Texas, not Zambales
        self.assertIsNotNone(row("Shooting in San Antonio, Zambales, Philippines"))
        self.assertIsNotNone(row("Shooting in Manila tonight"))  # a big city stands on its own
        self.assertIsNone(row("US Embassy in Manila? no, Manila Hills, USA"))  # a foreign word sinks even a big city
        # a Philippine name ("Marcos") does not outweigh a foreign place: José Marcos Izaguirre was shot in Texas
        self.assertIsNone(row("ICE agent shot José Marcos Izaguirre in San Antonio, Texas"))
        self.assertIsNone(row("ICE shot José Marcos Izaguirre at a mall in San Antonio, TX"))  # capitals only: "ice" is no country

    def test_bluesky_searches_logged_out_then_falls_back_to_login(self):
        import urllib.error
        since = datetime(2026, 11, 30, 3, tzinfo=timezone.utc)
        reply = json.dumps({"posts": [{"uri": "at://did:plc:d/app.bsky.feed.post/1", "author": {"handle": "a"},
                                       "indexedAt": "2026-11-30T03:30:00Z", "record": {"text": "Flood in Manila"}}]}).encode()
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
                ' <b>Manila</b></div><time datetime="2026-11-27T10:00:00+00:00"></time></div>'
                '<div data-post="chan/2"><div class="tgme_widget_message_text">Hello Manila</div>'
                '<time datetime="2026-11-27T10:00:00+00:00"></time></div>')
        (e,) = filter(None, social.parse_telegram(page))
        self.assertEqual((e["source_id"], e["category"], e["url"], e["title"]),
                         (*social.without_handle("telegram", "chan/1", None)[:1], "disaster.earthquake", "https://t.me/chan/1", "Earthquake felt in Manila"))

    def test_facebook_and_instagram_pages(self):
        feed = b"""<rss><channel><title>City Disaster Office</title>
          <item><title>Flood warning...</title><description>Flood warning for &lt;b&gt;Manila&lt;/b&gt; tonight, stay alert</description>
            <link>https://www.facebook.com/cityoffice/posts/1</link><pubDate>Fri, 27 Nov 2026 10:00:00 +01:00</pubDate></item>
          <item><title>Happy holidays from Manila</title><link>https://www.facebook.com/p/2</link>
            <pubDate>Fri, 27 Nov 2026 10:00:00 GMT</pubDate></item></channel></rss>"""
        (f,) = social.parse_page_feed(feed, "facebook")  # no search word in the second post: dropped
        self.assertEqual((f["source_id"], f["category"], f["event_time"], f["title"]),
                         ("1", "disaster.flood", "2026-11-27 09:00:00",
                          "Flood warning for Manila tonight, stay alert"))
        reply = {"id": "1", "business_discovery": {"username": "cityoffice", "id": "2", "media": {"data": [
            {"id": "a", "caption": "Protest in\nManila today", "timestamp": "2026-11-27T10:00:00+0000",
             "permalink": "https://www.instagram.com/p/a/"},
            {"id": "b", "caption": None, "timestamp": "2026-11-27T10:00:00+0000", "permalink": "https://www.instagram.com/p/b/"}]}}}
        (i,) = social.parse_instagram(reply)
        self.assertEqual((i["source"], i["source_id"], i["category"], i["event_time"], i["title"]),
                         ("instagram", "https://www.instagram.com/p/a/", "unrest.protest", "2026-11-27 10:00:00",
                          "Protest in Manila today"))

    def test_page_posts_must_be_bad_news_in_a_named_place(self):
        gaz = {"antipolo": (900_000, 14.6, 121.2, "Antipolo"), "butuan": (370_000, 8.9, 125.5, "Butuan"),
               "manila": (1_600_000, 14.6, 121.0, "Manila")}

        def filed(text):
            r = social.page_row("facebook", "https://www.facebook.com/p/posts/1", "2026-12-23 00:00:00", text, "https://www.facebook.com/p/posts/1")
            return r and (r["category"], r["place"])
        with mock.patch.object(places, "_gazetteer", gaz):
            self.assertEqual(filed("Babae, patay nang masagasaan sa Antipolo City")[1], "Antipolo")
            self.assertEqual(filed("\U0001d5e7\U0001d604\U0001d5fc shot dead in Manila"), ("crime.homicide", "Manila"))  # "bold" letters
            for text in ("Merry Christmas, Manila!", "Two shot dead by police",  # good news; no place
                         "10 KA TAO, PATAY SA UKRAINE - BOMBO RADYO BUTUAN",  # the station's city
                         "Manila weather outlook: chance of flood", "PBA star in Manila eyes championship",
                         "EARTHQUAKE in Manila. Magnitude = 3.8", None):
                self.assertIsNone(filed(text), text)

    def test_facebook_widget_and_instagram_embed(self):
        box = ('<div class="userContentWrapper"><a href="/gmanews/posts/12?ref=embed_page"><abbr data-utime="1798000000">x</abbr></a>'
               '<div data-testid="post_message"><p>Two shot<br>dead</p><span class="text_exposed_hide">... See more</span>'
               '<div class="text_exposed_show"><p>in Manila</p></div></div></div>')
        reply = "for (;;);" + json.dumps({"payload": {"content": {"markup": {"__html": box + box.replace("Two shot", "Hello").replace("dead", "")}}}})
        media = [{"shortcode_media": {"shortcode": "AB", "taken_at_timestamp": 1798000000,
                                      "edge_media_to_caption": {"edges": [{"node": {"text": 'Two "robbers"\nshot dead in Manila'}}]}}},
                 {"shortcode_media": {"shortcode": "CD", "taken_at_timestamp": 1798000000, "edge_media_to_caption": {"edges": []}}}]
        page = '<script>{"contextJSON":' + json.dumps(json.dumps({"context": {"graphql_media": media}})) + "}</script>"
        with mock.patch.object(places, "_gazetteer", {"manila": (1_600_000, 14.6, 121.0, "Manila")}):
            (f,) = filter(None, social.parse_facebook(reply))
            (i,) = filter(None, social.parse_instagram_embed(page))
        self.assertEqual((f["source_id"], f["title"], f["event_time"], f["url"]),
                         ("12", "Two shot dead in Manila", "2026-12-23 04:26:40", "https://www.facebook.com/12"))
        self.assertEqual((i["title"], i["event_time"], i["url"]),
                         ('Two "robbers" shot dead in Manila', "2026-12-23 04:26:40", "https://www.instagram.com/p/AB/"))
        for parse, dead in ((social.parse_facebook, ""), (social.parse_facebook, reply.replace("userContentWrapper", "x")),
                            (social.parse_instagram_embed, '"contextJSON":null')):
            with self.assertRaises(ValueError):  # a page that is gone says so in the log
                list(parse(dead))

    def test_a_site_that_refuses_is_not_asked_again_this_pull(self):
        asked = []

        def fetch(name):
            asked.append(name)
            if name == "b":
                raise social.urllib.error.HTTPError("u", 429, "Too Many Requests", None, None)
            return [{"source": "facebook", "source_id": name}]
        with mock.patch.object(social.time, "sleep"), mock.patch("sys.stderr"):
            rows = social.each_page("facebook", ["a", "b", "c"], fetch)
        self.assertEqual((asked, [r["source_id"] for r in rows]), (["a", "b"], ["a"]))

    def test_x_capture_reads_timeline_tweets_reposts_and_long_posts(self):
        def tweet(rid, text, user="pagasa", ms=1796731200000, **extra):  # 2026-12-08 12:00:00 UTC
            return {"__typename": "Tweet", "rest_id": rid, "details": {"full_text": text, "created_at_ms": ms},
                    "core": {"user_results": {"result": {"core": {"screen_name": user}}}}, "legacy": {}, **extra}

        def entry(result, promoted=False):
            content = {"__typename": "TimelineTweet", "tweet_results": {"rest_id": result.get("rest_id"), "result": result}}
            if promoted:
                content["promotedMetadata"] = {"advertiser_results": {}}
            return {"entry_id": "tweet-x", "content": {"__typename": "TimelineTimelineItem", "content": content}}

        long_post = tweet("3", "Signal no. 3 raised over…", note_tweet={"note_tweet_results": {"result": {"text": "Signal no. 3 raised over Quezon City as the typhoon nears"}}})
        repost = tweet("4", "RT @news: Earthquake…", user="someone",
                       legacy={"retweeted_status_results": {"result": tweet("5", "Earthquake felt in Manila", user="news")}})
        hidden = {"__typename": "TweetWithVisibilityResults", "tweet": tweet("6", "Protest at Manila city hall")}
        payload = {"data": {"home": {"home_timeline_urt": {"instructions": [{"entries": [
            entry(tweet("1", "Flood in Manila now https://t.co/a", url_entities=[{"expanded_url": "https://maps.google.com/?q=14.5,121.0"}])),
            entry(tweet("2", "Good morning Manila")),  # no search word
            entry(tweet("7", "Flood sale in Manila!"), promoted=True),  # an ad
            entry(long_post), entry(repost), entry(hidden)]}]}}}}
        rows = {r["source_id"]: r for r in social.parse_capture("https://api.x.com/graphql/abc/HomeTimeline", payload)}
        self.assertEqual(sorted(rows), ["1", "3", "5", "6"])
        flood = rows["1"]
        self.assertEqual((flood["source"], flood["category"], flood["event_time"], flood["url"], flood["located"]),
                         ("x", "disaster.flood", "2026-12-08 12:00:00", "https://x.com/i/status/1", "point"))
        self.assertEqual((flood["lat"], flood["lng"]), (14.5, 121.0))  # the expanded link's coordinates
        self.assertEqual(rows["3"]["title"], "Signal no. 3 raised over Quezon City as the typhoon nears")  # the long post's full text
        self.assertEqual(rows["5"]["url"], "https://x.com/i/status/5")  # the original
        self.assertNotIn("pagasa", json.dumps(flood))  # the author is not stored
        self.assertEqual(rows["6"]["category"], "unrest.protest")
        self.assertEqual(store.evidence_of("x"), "social")

    def test_storm_posts_without_a_storm_are_dropped(self):
        row = lambda text: social.social_row("x", "1", "disaster.storm", "2026-12-13 00:00:00", text, "https://x.com/i/status/1")
        for text in ("WEATHER UPDATE Walang binabantayan na anumang low pressure area o bagyo sa Manila",
                     "Walang namo-monitor na Low Pressure Area (LPA) na posibleng maging bagyo sa Davao",
                     "No low pressure area or typhoon near Manila today",
                     "[Manila] Top 20 Countdown | 2. Ako Ang Bagyo"):
            self.assertIsNone(row(text), text)
        for text in ("Walang pasok sa Manila dahil sa bagyo", "Wala pang kuryente sa Manila matapos ang bagyo",
                     "No classes in Manila due to the typhoon"):
            self.assertIsNotNone(row(text), text)

    def test_x_page_replies_reads_the_posts_embedded_in_a_search_page(self):
        tweet = {"__typename": "Tweet", "rest_id": "1", "core": {"user_results": {"result": {"core": {"screen_name": "pagasa"}}}},
                 "details": {"full_text": 'Flood in Manila: "stay <home>" \\o/', "created_at_ms": 1796731200000}}
        reply = json.dumps({"data": {"search_by_raw_query": {"entries": [{"tweet_results": {"result": tweet}}]}}})
        script = json.dumps(reply).replace("<", "\\x3C")  # as X writes it
        html = f'<a title="5" wide">x</a><script>$R[1]={{kind:0,value:"{{}}"}};$R[2]={{kind:0,value:{script}}}</script>'
        (payload,) = social.x_page_replies(html)
        (row,) = social.parse_capture("https://x.com/search?q=flood", payload)
        self.assertEqual((row["source_id"], row["title"]), ("1", 'Flood in Manila: "stay <home>" \\o/'))
        self.assertEqual(social.x_page_replies("<html>value:1</html>"), [])

    def test_instagram_capture_reads_feed_and_suggested_posts_not_ads(self):
        def media(code, caption, taken_at=1796731200, location=None):
            return {"pk": code, "code": code, "taken_at": taken_at, "user": {"username": "mmda"},
                    "caption": {"text": caption} if caption is not None else None, "location": location,
                    "carousel_media": [{"pk": "slide", "code": "slide", "taken_at": taken_at, "user": {"username": "mmda"},
                                        "caption": {"text": "Flood slide in Manila"}}]}
        payload = {"data": {"xdt_api__v1__feed__timeline__connection": {"edges": [
            {"node": {"__typename": "XDTFeedItem", "media": media("A1", "Flood on\nEspaña, Manila")}},
            {"node": {"__typename": "XDTFeedItem", "explore_story": {"media": media(
                "B2", "Protest today", location={"lat": 14.6, "lng": 121.0, "name": "Mendiola"})}}},
            {"node": {"__typename": "XDTFeedItem", "media": media("C3", None)}},  # no caption
            {"node": {"__typename": "XDTFeedItem", "ad": {"items": [media("D4", "Flood insurance Manila")]}}}]}}}
        rows = {r["source_id"]: r for r in social.parse_capture("https://www.instagram.com/graphql/query", payload)}
        self.assertEqual(sorted(rows), ["https://www.instagram.com/p/A1/", "https://www.instagram.com/p/B2/"])
        a = rows["https://www.instagram.com/p/A1/"]
        self.assertEqual((a["source"], a["category"], a["event_time"], a["title"], a["located"]),
                         ("instagram", "disaster.flood", "2026-12-08 12:00:00", "Flood on España, Manila", "name"))
        b = rows["https://www.instagram.com/p/B2/"]
        self.assertEqual((b["lat"], b["lng"], b["located"]), (14.6, 121.0, "point"))  # placed by its location tag
        self.assertEqual(social.parse_capture("https://www.instagram.com/ads/igwww_ads_graphql/", {"data": {}}), [])

    def test_facebook_capture_reads_stories_from_json_lines(self):
        def story(post_id, text, when=1796731200, sponsored=None, attached=None):
            return {"__typename": "Story", "post_id": post_id, "sponsored_data": sponsored, "comet_sections": {
                "content": {"story": {"wwwURL": f"https://www.facebook.com/cdrrmo/posts/{post_id}",
                                      "actors": [{"__typename": "Page", "name": "City DRRMO"}],
                                      "message": {"text": text} if text else None, "attached_story": attached}},
                "context_layout": {"story": {"comet_sections": {"metadata": [{"story": {"creation_time": when}}]}}}}}
        payload = [  # ndjson saved as an array by core/interceptor.py: the first page, then streamed stories
            {"data": {"viewer": {"news_feed": {"edges": [{"node": story("1", "Flood warning for Manila tonight")}]}}}},
            {"label": "feed$stream", "data": {"node": story("2", "Earthquake felt in Quezon City", sponsored={"id": "ad"})}},
            {"label": "feed$stream", "data": {"node": story("3", "Shared this", attached=story("4", "Protest in Manila"))}}]
        rows = {r["source_id"]: r for r in social.parse_capture("https://www.facebook.com/api/graphql/", payload)}
        self.assertEqual(sorted(rows), ["1", "4"])
        f = rows["1"]
        self.assertEqual((f["source"], f["category"], f["event_time"], f["url"]),
                         ("facebook", "disaster.flood", "2026-12-08 12:00:00", "https://www.facebook.com/1"))

    def test_read_captures_uses_each_files_site_and_skips_bad_files(self):
        import tempfile
        from pathlib import Path

        payload = {"data": {"node": {"__typename": "Story", "post_id": "9", "creation_time": 1796731200,
                                     "message": {"text": "Flood in Manila"}, "wwwURL": "https://www.facebook.com/p/9"}}}
        with tempfile.TemporaryDirectory() as d, mock.patch("sys.stderr"):
            for name, url, body in (("a", "https://www.facebook.com/api/graphql/", json.dumps(payload)),
                                    ("b", "https://www.reddit.com/svc/shreddit/graphql", json.dumps(payload)),  # no parser
                                    ("c", "https://www.facebook.com/api/graphql/", "{not json")):
                Path(d, f"{name}.json").write_text(body, encoding="utf-8")
                Path(d, f"{name}.meta.json").write_text(json.dumps({"url": url, "file": f"{name}.json"}), encoding="utf-8")
            (row,) = ingest.read_captures(d)
        self.assertEqual((row["source"], row["source_id"]), ("facebook", "9"))


    def test_word_category_needs_word_start(self):
        self.assertIsNone(keywords.word_category("Patriots win in Manila"))  # "riot" inside "patriot"
        self.assertEqual(keywords.word_category("Floods hit Manila"), "disaster.flood")
        self.assertIsNone(keywords.word_category("Debate over Protestant heritage"))
        self.assertEqual(keywords.word_category("Protesters march"), "unrest.protest")
        self.assertIsNone(keywords.word_category("Gunman held"))  # news-only word
        self.assertEqual(keywords.word_category("Gunman held", keywords.NEWS_WORDS), "crime.violent")
        self.assertEqual(set(keywords.NEWS_WORDS.values()) - set(store.CATEGORIES), set())  # every word files to a real category

    def test_only_serious_news_gets_a_category(self):
        for title, want in (("Cousins from Cebu City abducted, shot dead", "crime.kidnapping"), ("Woman nabbed at QC Hall", "crime.arrest"),
                            ("Shabu worth P29.2M seized at Mactan warehouse", "crime.drugs"), ("Retired soldier shot in Davao", "crime.violent"),
                            ("2 Sandigan divisions order arrest of Gardiola over flood control anomaly", "crime.corruption"),
                            ("Magnitude 5.7 quake strikes off Davao Occidental", "disaster.earthquake"),
                            ("Bicam approves P43.99-B DOJ budget", None), ("Marcos leads rollout of teachers' laptops", None),
                            ("Two boys drown in Masantol river", "news.other"), ("Truck snarls NLEX traffic in Bulacan", "mobility.traffic"), ("Ex-PBA player shot dead in Cavite", "crime.homicide"),
                            ("Doncic first quarter pa lang umusok na", None), ("Riot Games reveals Valorant bundle", None),
                            ("Spurs rally from 24 down to beat Clippers", None), ("Kim Chiu confirms pregnancy in emotional vlog", None),
                            ("Cebu mango candy bags 3 national awards", None),
                            # good news, prevention and figures of speech that borrow the words of bad news
                            ("BFP holds fire drill in Pasig school", None), ("Mayor turns over fire truck to village", None),
                            ("DSWD gives aid to fire victims", None), ("Crime rate drops 20% in Davao", None),
                            ("Power supply stable for the holidays", None), ("Zero casualties in New Year revelry", None),
                            ("PBBM signs anti-hazing law", None), ("Actor dies at 81", None),
                            ("House fire in Pasig kills 3; mayor gives aid", "disaster.other"),  # someone was hurt all the same
                            ("Man stabbed in Pasig", "crime.violent"), ("Rider sumalpok sa truck sa Cavite", "mobility.crash")):
            self.assertEqual(keywords.news_category(title), want, title)
        # "maulap" (cloudy), "maulan" (rainy) and "mauli" (goes home) are not a mauling
        self.assertIsNone(keywords.news_category("Maulap at maulang Pasko sa Metro Manila"))
        self.assertEqual(keywords.news_category("Student mauled by schoolmates in Pasig"), "crime.violent")
        self.assertIsNone(keywords.news_category("Bartender reflects on his journey", "He was hurt to lose last year."))  # one stray word
        self.assertEqual(keywords.news_category("A long night in Tondo", "Police said two suspects were arrested."), "crime.arrest")
        lakers = "Nagliyab ng career-high ang Lakers Miyerkules ng gabi (Huwebes sa Maynila)."
        self.assertIsNone(places.locate(lakers))
        self.assertEqual(places.locate("Sunog nitong Huwebes sa Maynila")[3], "Manila")

    def test_word_category_new_domains_and_filipino(self):
        news = keywords.NEWS_WORDS
        self.assertEqual(keywords.word_category("Baha sa Marikina", news), "disaster.flood")
        self.assertIsNone(keywords.word_category("Bahay sa Marikina", news))  # "baha" is whole-word: not "bahay" (house)
        self.assertEqual(keywords.word_category("Heavy traffic on EDSA", news), "mobility.traffic")
        self.assertEqual(keywords.word_category("Human trafficking ring busted in Cebu", news), "crime.kidnapping")
        self.assertEqual(keywords.word_category("Dengue cases rise in Iloilo", news), "health.disease")
        self.assertEqual(keywords.word_category("Vote-buying reported in Cotabato", news), "politics.election")
        self.assertEqual(keywords.word_category("Lindol sa Davao"), "disaster.earthquake")  # social words too
        self.assertTrue(all(" " not in w for w in keywords.SOCIAL_WORDS))  # each is a Mastodon hashtag
        self.assertEqual({c.split(".")[0] for c in store.CATEGORIES}, set(store.TOPICS))  # every topic has a type

    def test_news_rss_rdf_and_atom(self):
        rss = b"""<rss><channel>
          <item><title>Flood hits Manila - Inquirer</title><link>https://g.co/1</link><pubDate>Fri, 27 Nov 2026 10:00:00 GMT</pubDate></item>
          <item><title>Flood hits Manila - Inquirer</title><link>https://g.co/2</link><pubDate>Fri, 27 Nov 2026 10:00:00 GMT</pubDate></item>
          <item><title>Vote-buying suspects nabbed - Inquirer</title><link>https://g.co/3</link><pubDate>Fri, 27 Nov 2026 10:00:00 GMT</pubDate></item>
          <item><title>Gunman arrested in Manila</title><description>Police in &lt;b&gt;Manila&lt;/b&gt; said</description>
            <link>https://g.co/4</link><pubDate>Fri, 27 Nov 2026 10:00:00 GMT</pubDate></item>
        </channel></rss>"""
        rows = common.dedup(news.parse_news(rss, "google-news"))  # same headline from two editions: one row
        self.assertEqual([(r["category"], r["event_time"], r["lat"]) for r in rows],
                         [("disaster.flood", "2026-11-27 10:00:00", 14.6), ("politics.election", "2026-11-27 10:00:00", 12.8797),
                          ("crime.violent", "2026-11-27 10:00:00", 14.6)])  # "Vote-buying suspects nabbed" names no place: the shelf
        rdf = b"""<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" xmlns="http://purl.org/rss/1.0/"
                   xmlns:dc="http://purl.org/dc/elements/1.1/"><item><title>Protest in Manila</title><link>https://gmanetwork.com/a</link>
                   <dc:date>2026-11-27T11:00:00Z</dc:date></item></rdf:RDF>"""
        atom = b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Earthquake near Manila</title>
                   <link href="https://x.org/b"/><updated>2026-11-27T12:00:00+01:00</updated></entry></feed>"""
        (d,) = news.parse_news(rdf, "rss-dw")
        (a,) = news.parse_news(atom, "rss-x")
        self.assertEqual((d["source_id"], d["category"], d["event_time"]), ("https://gmanetwork.com/a", "unrest.protest", "2026-11-27 11:00:00"))
        self.assertEqual((a["url"], a["event_time"]), ("https://x.org/b", "2026-11-27 11:00:00"))
        self.assertEqual(next(news.parse_news(rdf, "rss-gma", "GMA News"))["actors"], "GMA News")  # outlet name from NEWS_FEEDS
        other = b"<rss><item><title>Graft raps filed in Manila</title><link>https://x.org/c</link><pubDate>Fri, 27 Nov 2026 10:00:00 GMT</pubDate></item></rss>"
        self.assertEqual(next(news.parse_news(other, "rss-x"))["category"], "crime.corruption")
        outlet_city = b"""<rss><item><title>Mayor shot dead - The Manila Times</title><link>https://g.co/5</link>
          <description>Mayor shot dead &lt;font&gt;The Manila Times&lt;/font&gt;</description>
          <pubDate>Fri, 27 Nov 2026 10:00:00 GMT</pubDate></item></rss>"""
        self.assertEqual(next(news.parse_news(outlet_city, "google-news"))["place"], "Nationwide")  # the outlet's name is not where it happened
        zoned = b"<rss><item><title>Flood in Manila</title><pubDate>Sun, 29 Nov 2026 20:35:45 +09:00</pubDate></item></rss>"
        self.assertEqual(next(news.parse_news(zoned, "rss-x"))["event_time"], "2026-11-29 11:35:45")  # "+09:00" offset applied
        manila = b"<rss><item><title>Flood in Manila</title><pubDate>Sun, 29 Nov 2026 20:10:00 +0000</pubDate></item></rss>"
        self.assertEqual(next(news.parse_news(manila, "rss-inquirer", None, 8))["event_time"], "2026-11-29 12:10:00")

    def test_google_news_own_queries_replace_the_crisis_searches(self):
        from urllib.parse import parse_qs, urlparse
        urls = []
        rss = b"<rss><channel></channel></rss>"
        with mock.patch.object(news, "get", lambda url: urls.append(url) or rss):
            news.fetch_google_news("when:1d", queries=["Taal Volcano", " ", "Davao flood"])
        self.assertEqual([parse_qs(urlparse(u).query)["q"] for u in urls], [["Taal Volcano when:1d"], ["Davao flood when:1d"]])
        urls.clear()
        with mock.patch.object(news, "get", lambda url: urls.append(url) or rss):
            news.fetch_google_news("when:7d", top=True)
        self.assertEqual(len(urls), 6)  # four crisis searches, top stories, national
        self.assertTrue(all("ceid=PH%3Aen" in u for u in urls))

    def test_stored_rows_on_stopped_names_and_reposts_are_cleaned(self):
        con = store.connect(":memory:")
        row = lambda sid, place, title, actors="GMA News", source="google-news", lat=1.0: {
            "source": source, "source_id": sid, "category": "news.other", "event_time": "2026-12-10 10:00:00",
            "time_kind": "published", "lat": lat, "lng": 1.0, "located": "name", "place": place, "title": title, "actors": actors}
        store.upsert(con, [row("a", "Curry", "Curry robbed at gunpoint"), row("b", "Villanueva", "Mayor Villanueva robbed in Manila"),
                           row("z", "Manila", "Stephen Curry scores 47 in Manila"),
                           row("c", "Manila", "Fire in Manila", "Facebook", lat=2.0), row("d", "Manila", "Flood in Manila", lat=3.0),
                           row("e", "San Antonio", "ICE agent shot Jose Marcos in San Antonio, Texas", None, "bluesky", 4.0)])
        con.execute("PRAGMA user_version = 7")
        store._migrate(con)  # the Facebook repost goes
        store.replace_all(con)  # as at the server's start: "Curry" is no place, the game is not serious news, the Texas post is foreign
        self.assertEqual(con.execute("SELECT source_id, place FROM events ORDER BY 1").fetchall(),
                         [("a", "Nationwide"), ("b", "Manila"), ("d", "Manila")])

    def test_every_stored_report_is_placed_again_with_todays_rules(self):
        con = store.connect(":memory:")
        row = lambda sid, place, title, located="name", evidence="headline", source="rss-gma", lat=14.6: {
            "source": source, "source_id": sid, "category": "news.other", "evidence": evidence, "event_time": "2026-12-10 10:00:00",
            "time_kind": "published", "lat": lat, "lng": 120.98, "located": located, "place": place, "title": title}
        store.upsert(con, [row("tondo", "Manila", "Fire hit Tondo, Manila"),  # its district now
                           row("same", "Manila", "Flood in Manila"),  # already right: untouched
                           row("home", "Iloilo", "Two hurt in food park fire", "outlet", lat=10.7),  # names no place: the shelf
                           row("world", "Manila", "Chile nabs 14 French athletes"),  # world news: dropped
                           row("bot", "Manila", "HOT NIGHT 26C MANILA, 26C DILI; SMOKE BEIJING", evidence="social", source="bluesky"),
                           row("quake", "Davao", "M 4.1 near Davao", "point", "official", "usgs", 7.0)])  # own coordinates: kept
        self.assertEqual(store.replace_all(con), (2, 2))
        self.assertEqual(con.execute("SELECT source_id, place, located FROM events ORDER BY 1").fetchall(),
                         [("home", "Nationwide", "country"), ("quake", "Davao", "point"), ("same", "Manila", "name"),
                          ("tondo", "Tondo, Manila", "name")])
        self.assertEqual(dict(con.execute("SELECT source_id, category FROM events WHERE evidence = 'headline'").fetchall()),
                         {"home": "disaster.other", "same": "disaster.flood", "tondo": "disaster.other"})  # filed again too
        self.assertEqual(store.replace_all(con), (0, 0))  # a second start finds nothing to change

    def test_gdelt_town_centres_are_never_called_exact(self):
        row = {**gdelt.parse_gdelt_row(gdelt_row()), "category": "unrest.protest", "lat": 14.6, "lng": 121.0}
        con = store.connect(":memory:")
        store.upsert(con, [{**row, "located": "point", "url": "https://x.org/hundreds-join-protest-in-manila"}])  # as stored before
        store.replace_all(con)
        self.assertEqual(con.execute("SELECT located FROM events").fetchall(), [("name",)])
        con.close()

    def test_a_strangers_post_shows_once_an_outlet_backs_it(self):
        con = store.connect(":memory:")
        row = {"category": "disaster.flood", "lat": 14.6, "lng": 120.98, "located": "name", "place": "Manila", "url": "https://x/1"}
        store.upsert(con, [row | {"source": "x", "source_id": "1", "title": "Baha sa Maynila", "event_time": "2026-12-10 10:00:00"},
                           row | {"source": "facebook", "source_id": "2", "title": "Flood in Quezon City", "lat": 14.9, "event_time": "2026-12-10 10:00:00"}])
        f = store.parse_filters({"start": ["2026-12-01"], "end": ["2026-12-31"]})
        shown = lambda: sorted(e["source_id"] for e in store.events(con, f))
        self.assertEqual(shown(), ["2"])  # a listed page stands alone; the flood it tells of is too far to back the post
        self.assertEqual(sum(c["count"] for c in store.meta(con, f)["categories"]), 1)
        store.upsert(con, [row | {"source": "rss-gma", "source_id": "3", "title": "Manila streets under water", "event_time": "2026-12-11 01:00:00"}])
        self.assertEqual(shown(), ["1", "2", "3"])
        con.close()

    def test_a_restart_drops_what_a_pull_would_and_regroups_orphaned_stories(self):
        con = store.connect(":memory:")
        post = lambda sid, text, t="2026-12-10 10:00:00": {
            "source": "x", "source_id": sid, "category": "disaster.flood", "event_time": t, "time_kind": "posted",
            "lat": 14.6, "lng": 120.98, "located": "name", "place": "Manila", "title": text, "url": "https://x.com/i/status/" + sid}
        store.upsert(con, [post("abroad", "Flood in Manila Philippines https://maps.google.com/?q=48.85,2.35")])
        store.upsert(con, [post("head", "Flood in Manila Philippines today", "2026-12-10 09:00:00"),
                           post("tail", "Flood in Manila Philippines today again")])
        head, tail = con.execute("SELECT rowid, story FROM events WHERE source_id IN ('head', 'tail') ORDER BY 1").fetchall()
        self.assertEqual(tail[1], head[0])  # one story, led by the first report
        con.execute("UPDATE events SET title = 'nothing here' WHERE source_id = 'head'")  # a rule change drops the head
        self.assertEqual(store.replace_all(con)[1], 2)  # the map link abroad goes too, as region.keep in a pull drops it
        self.assertEqual(con.execute("SELECT source_id, story = rowid FROM events").fetchall(), [("tail", 1)])

    def test_a_pull_places_from_the_stored_text_so_a_restart_moves_nothing(self):
        long = "x " * 400  # Manila comes after the 600 characters stored: neither the pull nor the re-scan may use it
        rss = (f"<rss><item><title>Flood hits town</title><link>https://x.ph/1</link><description>{long}Manila"
               "</description><pubDate>Fri, 27 Nov 2026 10:00:00 GMT</pubDate></item></rss>").encode()
        con = store.connect(":memory:")
        store.upsert(con, list(news.parse_news(rss, "rss-gma")))
        self.assertEqual(con.execute("SELECT place FROM events").fetchone(), ("Nationwide",))
        self.assertEqual(store.replace_all(con), (0, 0))

    def test_google_news_drops_reposts_and_stale_items(self):
        now = datetime.now(timezone.utc)
        item = lambda title, days: (f"<item><title>{title}</title><link>https://g.co/{days}</link>"
                                    f"<pubDate>{(now - timedelta(days=days)):%a, %d %b %Y %H:%M:%S} GMT</pubDate></item>")
        rss = (f"<rss><channel>{item('Flood in Manila - GMA News', 1)}{item('Fire in Manila - Facebook', 2)}"
               f"{item('Protest in Manila - The Guardian', 20)}</channel></rss>").encode()
        with mock.patch.object(news, "get", lambda url: rss):
            rows = news.fetch_google_news("when:7d", queries=["x"])
        self.assertEqual([r["title"] for r in rows], ["Flood in Manila"])  # a page's repost, and a story 20 days old, go

    def test_dateline_places_regional_desks_only(self):
        places._gazetteer |= {"cebu city": (900_000, 10.3, 123.9, "Cebu City"), "tacloban city": (250_000, 11.24, 125.0, "Tacloban City"),
                              "davao": (1_700_000, 7.07, 125.61, "Davao")}
        place = lambda summary, title="Senate probes budget": (news.place_of(title, summary) or (0, 0, 0, None))[3]
        self.assertIsNone(place("MANILA, Philippines — The Senate on Monday..."))  # national desk: not Manila
        self.assertIsNone(place("MANILA, Philippines—Labor group Sentro..."))
        self.assertIsNone(place("MANILA – Former President..."))
        self.assertEqual(place("MANILA, Philippines — Police in Cebu City said"), "Cebu City")  # the place in the text
        self.assertEqual(place("TACLOBAN CITY — Residents of Manila said"), "Tacloban City")  # regional dateline first
        self.assertEqual(place("DAVAO CITY - Police said"), "Davao")
        self.assertIsNone(place("FILIPINOS are divided over the verdict"))  # a capitalized first word is no dateline
        self.assertEqual(place("Police in Manila said"), "Manila")  # Manila in the text still counts
        # a town of the title's province beats a dateline from the next province
        places._areas = {"catanduanes": (271_879, 13.7, 124.3, "Catanduanes", "05.20")}
        places._gazetteer |= {"legaspi": (179_481, 13.14, 123.74, "Legaspi"), "viga": (21_000, 13.87, 124.31, "Viga")}
        places._local = {("viga", "05.20"): (21_000, 13.87, 124.31, "Viga")}
        self.assertEqual(place("LEGAZPI CITY – A landslide in Viga killed four", "Landslide kills 4 in Catanduanes"), "Viga")
        self.assertEqual(place("LEGAZPI CITY – Four died", "Landslide kills 4 in Catanduanes"), "Catanduanes")  # filed from the next province
        # an unmatched dateline stays in the text: the province's town still beats the bigger city
        self.assertEqual(place("LEGAZPI CITY, ALBAY, Philippines — A landslide in Viga", "Landslide in Catanduanes"), "Viga")

    def test_a_word_that_is_not_where_it_happened_places_nothing(self):
        places._areas = {"batangas": (2_900_000, 13.9, 121.0, "Batangas", "40.09"), "palawan": (968_795, 10.0, 118.75, "Palawan", "41.49"),
                         "rizal": (3_330_143, 14.58, 121.17, "Rizal", "40.53"), "apayao": (124_000, 18.0, 121.2, "Apayao", "15.00"),
                         "zambales": (900_000, 15.3, 120.2, "Zambales", "03.71"), "lanao del sur": (1_195_518, 7.85, 124.46, "Lanao del Sur", "14.36")} | places.REGIONS
        big, small = (231_460, 14.56, 121.13, "Taytay"), (83_357, 10.82, 119.51, "Taytay")
        places._gazetteer |= {"davao": (1_848_947, 7.07, 125.61, "Davao"), "taytay": big, "cebu": (965_332, 10.32, 123.89, "Cebu City")}
        places._local = {("taytay", "40.53"): big, ("taytay", "41.49"): small, ("santa cruz", "03.71"): (53_867, 15.76, 119.91, "Santa Cruz")}

        def where(title, summary="", source=None):
            return (news.place_of(title, summary, source) or (0, 0, 0, None))[3]
        # the paper's own name
        self.assertIsNone(where("Senate probes budget", "It did. The post Senate probes budget appeared first on PALAWAN NEWS ."))
        self.assertIsNone(where("Clark expands", "Its chief told The Manila Times on Tuesday"))
        # a lawmaker's seat, but not a governor's province
        self.assertIsNone(where("Budget passed", "Batangas Rep. Gerville Luistro and Manila 3rd district Rep. Joel Chua said"))
        self.assertEqual(where("Batangas governor opens road"), "Batangas")
        # where the writer filed a national story or a column; a local story keeps its dateline
        dateline = "DAVAO CITY (MindaNews / 14 December 2026) — A lawyer said"
        self.assertIsNone(where("Impeachment court to hear final arguments", dateline))
        self.assertEqual(where("Two hurt in fire", dateline), "Davao")
        self.assertIsNone(where("Two things to know", "(UPDATE) MANILA, Philippines — Read on"))
        # people and everyday words
        for title in ("Napoles, 8 others convicted", "Crowds at Simbang Gabi", "Gang leader jailed", "Catholics in Mexico City"):
            self.assertIsNone(where(title), title)
        # a stopped name beside its province is the town, and alone is not Manila's district
        self.assertEqual(where("Quake 24 km east of Santa Cruz, Province of Zambales"), "Santa Cruz")
        self.assertEqual(where("Health workers paid", "LUNA, Apayao – The province said"), "Apayao")  # no Luna listed here
        self.assertIsNone(where("Arrest in Santa Cruz"))
        self.assertEqual(where("Fire in Santa Cruz, Manila"), "Santa Cruz, Manila")
        # a name two provinces share: the one the text names, else the paper's own
        lat = lambda *a: news.place_of(*a)[0]
        self.assertEqual(lat("Fire in Taytay", ""), 14.56)
        self.assertEqual(lat("Fire in Taytay", "A house in Taytay, Palawan burned"), 10.82)
        self.assertEqual(lat("Palawan police feed seniors in Taytay", ""), 10.82)
        self.assertEqual(lat("Fire in Taytay", "", "rss-palawannews"), 10.82)
        # short forms, the capital region and the shoals
        self.assertEqual(where("Cigarettes seized in Lanao Sur"), "Lanao del Sur")
        self.assertEqual(where("Gun ban in Metro Manila"), "Metro Manila")
        self.assertEqual(where("Fire in Quezon City, Metro Manila"), "Quezon City")
        self.assertEqual(where("Ships near Bajo de Masinloc, off Zambales"), "Scarborough Shoal")
        # "Hindi" is Tagalog for "not", not a sign of world news
        self.assertIsNotNone(news.unplaced("Hindi makakadalo ang mga suspended officials", ""))


class NewSources(unittest.TestCase):
    def test_emsc_drops_quakes_usgs_has(self):
        def feat(unid, auth, t, lat):
            return {"properties": {"unid": unid, "auth": auth, "time": t, "lat": lat, "lon": 20.0, "mag": 3.1, "flynn_region": "GREECE"}}
        fc = {"features": [feat("a", "NEIC", "2026-11-28T03:00:00Z", 38.0),     # USGS's own solution
                           feat("b", "EMSC", "2026-11-28T03:01:00Z", 38.3),     # same quake, EMSC's solution
                           feat("c", "EMSC", "2026-11-28T05:00:00Z", 38.3)]}    # only EMSC has it
        usgs = [{"event_time": "2026-11-28 03:00:10", "lat": 38.1, "lng": 20.1}]
        (e,) = hazards.parse_emsc(fc, usgs)
        self.assertEqual((e["source_id"], e["title"], e["event_time"]), ("c", "M 3.1 - Greece", "2026-11-28 05:00:00"))
        fc["features"][2]["properties"] |= {"flynn_region": "NEGROS- CEBU REG, PHILIPPINES", "mag": None}
        (e,) = hazards.parse_emsc(fc, usgs)
        self.assertEqual((e["title"], e["place"]), ("Negros-Cebu Region, Philippines",) * 2)

    def test_emsc_with_no_quakes_answers_an_empty_body(self):
        now = datetime(2026, 12, 22, tzinfo=timezone.utc)
        with mock.patch.object(hazards, "get", return_value=b""):  # HTTP 204
            self.assertEqual(hazards.fetch_emsc(now - timedelta(days=1), now, 2.5), [])

    def test_a_live_pull_whose_downloads_all_fail_is_not_healthy(self):
        def offline(url, **k):
            if "lastupdate" in url:
                return b"1 a http://x/20261222000000.export.CSV.zip"
            raise TimeoutError("timed out")
        with mock.patch.object(gdelt, "get", offline), self.assertRaisesRegex(common.Partial, "8 of 8 files failed"):
            gdelt.fetch_gdelt(1)
        with mock.patch.object(news, "get", offline), mock.patch("sys.stderr"), self.assertRaisesRegex(RuntimeError, "every outlet"):
            news.fetch_news_feeds()

    def test_an_alert_with_an_empty_shape_does_not_sink_the_feed(self):
        circle = [{"value": "14.5,121.0 5"}]
        self.assertEqual(hazards.cap_point({"polygons": [{"value": ""}], "circles": circle}, []), (14.5, 121.0))
        self.assertIsNone(hazards.cap_point({"polygons": [{"value": ""}], "circles": [{"value": None}]}, []))

    def test_alerthub_places_by_polygon_or_circle(self):
        info = {"event": "Flood Warning", "category": "MET", "severityDisplay": "Severe", "headline": "River flood", "senderName": "PAGASA"}
        items = [
            {"id": "1", "sent": "2026-11-28T03:13:09+00:00", "url": "https://x/1", "admin1s": [],
             "info": {**info, "areas": [{"areaDesc": "Marikina", "polygons": [{"value": "14,121 14,122 15,122 15,121"}]}]}},
            {"id": "2", "sent": "2026-11-28T03:13:09+00:00", "url": "https://x/2", "admin1s": [],
             "info": {**info, "event": "Wildfire", "category": "FIRE", "areas": [{"circles": [{"value": "10.5,123.2 10"}]}]}},
            {"id": "3", "sent": "2026-11-28T03:13:09+00:00", "url": "https://x/3", "admin1s": [], "info": {**info, "areas": [{}]}},
        ]
        a, b = hazards.parse_alerthub(items)  # 3: country-wide, no place
        self.assertEqual((a["category"], a["lat"], a["lng"]), ("disaster.flood", 14.5, 121.5))
        self.assertEqual((b["category"], b["lat"], b["lng"]), ("disaster.wildfire", 10.5, 123.2))

    def test_ucdp_keeps_dated_and_placed_philippine_events(self):
        base = {"id": "1", "type_of_violence": "1", "side_a": "Government of Philippines", "side_b": "XXX840", "where_prec": "2",
                "date_prec": "1", "where_coordinates": "Kuloy village", "adm_2": "Shariff Aguak municipality", "latitude": "6.9",
                "longitude": "124.5", "country": "Philippines", "date_start": "2026-11-13 00:00:00.000", "best": "2",
                "source_headline": "Clash, 2 dead", "source_office": "PNA"}
        out = io.StringIO()
        w = csv.DictWriter(out, base)
        w.writeheader()
        w.writerows([base, base | {"id": "2", "country": "Sudan"}, base | {"id": "3", "where_prec": "4"}, base | {"id": "4", "date_prec": "5"},
                     base | {"id": "5", "type_of_violence": "3", "where_coordinates": "Quezon City town", "adm_2": "Quezon City"}])
        a, b = conflict.parse_ucdp(out.getvalue())
        self.assertEqual((a["title"], a["category"], a["event_time"], a["deaths"], a["located"], a["actors"]),
                         ("Armed clash in Kuloy, Shariff Aguak", "conflict.armed", "2026-11-13 12:00:00", 2, "area", "Government of Philippines"))
        self.assertEqual(a["url"], "https://www.google.com/search?q=Clash%2C+2+dead+PNA")  # the article it was read from
        self.assertEqual((b["title"], b["category"]), ("Attack on civilians in Quezon City", "conflict.mass_violence"))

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

    def test_feed_dates_without_a_weekday_are_kept(self):
        # RFC 822 makes the weekday optional; ISO times still parse
        xml = (b"<rss><channel><item><title>A</title><pubDate>08 Dec 2026 10:00:00 +0800</pubDate></item>"
               b"<item><title>B</title><pubDate>Mon, 08 Dec 2026 10:00:00 +0800</pubDate></item>"
               b"<item><title>C</title><pubDate>2026-12-08T10:00:00+08:00</pubDate></item></channel></rss>")
        self.assertEqual([(t, w) for t, _, w, _ in news.parse_feed(xml)],
                         [("A", "2026-12-08 02:00:00"), ("B", "2026-12-08 02:00:00"), ("C", "2026-12-08 02:00:00")])

    def test_get_retries_connection_errors(self):
        calls = []
        def boom(*a, **k):
            calls.append(1)
            raise common.urllib.error.URLError("reset")
        with mock.patch.object(common.urllib.request, "urlopen", boom), mock.patch.object(common.time, "sleep"):
            with self.assertRaises(common.urllib.error.URLError):
                common.get("https://example.invalid", tries=3)
        self.assertEqual(len(calls), 3)


    def test_get_retries_a_body_cut_short(self):
        cut = mock.MagicMock()
        cut.__enter__.return_value.read.side_effect = [http.client.IncompleteRead(b"x", 5), b"whole"]
        with mock.patch.object(common.urllib.request, "urlopen", return_value=cut), mock.patch.object(common.time, "sleep"):
            self.assertEqual(common.get("https://example.invalid"), b"whole")

    def test_one_dead_channel_does_not_drop_the_others(self):
        page = ('<div data-post="b/1"><div class="tgme_widget_message_text">Flood in Manila</div>'
                '<time datetime="2026-11-27T10:00:00+00:00"></time></div>').encode()

        def fake_get(url):
            if url.endswith("/dead"):
                raise common.urllib.error.URLError("gone")
            return page
        manila = (14.6, 121.0, "point", "Manila")
        with mock.patch.object(social, "get", fake_get), mock.patch.object(news, "locate", lambda *a, **k: manila), mock.patch.object(
                social.time, "sleep"), mock.patch("sys.stderr"):
            self.assertEqual(len(social.fetch_telegram(["dead", " b ", ""])), 1)
            with self.assertRaises(RuntimeError):
                social.fetch_telegram(["dead"])  # nothing loaded: the Sources tab shows it


class History(unittest.TestCase):
    def fetch_month(self, name, module, get):
        """(error, months marked covered) of one history month read through this get()."""
        con = store.connect(":memory:")
        with mock.patch.object(module, "get", get), mock.patch("sys.stderr"), mock.patch("sys.stdout"):
            err = ingest.fetch_month(con, name, datetime(2026, 1, 1, tzinfo=timezone.utc), datetime(2026, 2, 1, tzinfo=timezone.utc), 2.5)
        covered = store.covered(con)
        con.close()
        return err, covered

    def test_a_history_month_with_failed_downloads_is_not_marked_done(self):
        offline = mock.Mock(side_effect=common.urllib.error.URLError("offline"))
        err, covered = self.fetch_month("gdelt", gdelt, offline)
        self.assertIn("31 of 31 days failed", err)
        self.assertEqual(covered, set())
        missing = mock.Mock(side_effect=common.urllib.error.HTTPError("u", 404, "Not Found", {}, None))
        self.assertEqual(self.fetch_month("gdelt", gdelt, missing), (None, {("gdelt", "2026-01")}))  # GDELT has no such files
        rss = b"<rss><channel></channel></rss>"
        throttled = mock.Mock(side_effect=[rss, common.urllib.error.URLError("429"), rss, rss])
        err, covered = self.fetch_month("google-news", news, throttled)
        self.assertIn("1 of 4 searches failed", err)
        self.assertEqual(covered, set())

    def test_a_partial_pull_stores_what_arrived_and_reports_the_error(self):
        con, told = store.connect(":memory:"), []
        row = {"source": "usgs", "source_id": "a", "category": "disaster.earthquake", "event_time": "2026-11-30 01:00:00",
               "lat": 14.6, "lng": 121.0}
        with mock.patch("sys.stdout"):
            got = ingest.pull(con, "usgs", mock.Mock(side_effect=common.Partial([row], "1 of 2 failed")), lambda *a, **k: told.append(a[:4]))
        self.assertEqual((got, told[-1]), ((1, "1 of 2 failed"), ("usgs", "failed", 1, "1 of 2 failed")))
        self.assertEqual(con.execute("SELECT COUNT(*) FROM events").fetchone()[0], 1)
        con.close()

    def test_a_restart_refiles_and_drops_page_posts_and_retitles_old_rows(self):
        con = store.connect(":memory:")
        post = {"source": "telegram", "category": "crime.violent", "event_time": "2026-12-24 01:00:00", "time_kind": "posted",
                "lat": 14.58, "lng": 121.03, "located": "area", "place": "Metro Manila", "url": "https://t.me/a/1"}
        store.upsert(con, [post | {"source_id": "1", "title": "Maulap at maulang Pasko sa Metro Manila"},  # weather, once filed as a mauling
                           post | {"source_id": "2", "title": "Sunog sa Metro Manila, 2 patay"},
                           {"source": "emsc", "source_id": "q", "category": "disaster.earthquake", "event_time": "2026-12-24 01:00:00",
                            "lat": 15.0, "lng": 121.0, "title": "Luzon, Philippines", "place": "Luzon, Philippines", "severity": "M3.6"}])
        self.assertEqual(store.replace_all(con)[1], 1)
        self.assertEqual(con.execute("SELECT source_id, category, title FROM events ORDER BY source_id").fetchall(),
                         [("2", "disaster.other", "Sunog sa Metro Manila, 2 patay"), ("q", "disaster.earthquake", "M 3.6 - Luzon, Philippines")])
        self.assertEqual(store.replace_all(con), (0, 0))
        con.close()

    def test_an_emsc_quake_goes_once_usgs_lists_it(self):
        con = store.connect(":memory:")
        quake = {"category": "disaster.earthquake", "lat": 10.0, "lng": 125.0}
        store.upsert(con, [quake | {"source": "emsc", "source_id": "a", "event_time": "2026-11-28 03:01:00"},
                           quake | {"source": "emsc", "source_id": "b", "event_time": "2026-11-28 05:00:00"}])
        store.upsert(con, [quake | {"source": "usgs", "source_id": "c", "event_time": "2026-11-28 03:00:10", "lat": 10.3}])
        self.assertEqual({r[0] for r in con.execute("SELECT source_id FROM events")}, {"b", "c"})
        con.close()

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

    def test_history_progress_counts_the_month_in_flight(self):
        import collector
        c = collector.Collector()
        nov = ("usgs", datetime(2026, 11, 1, tzinfo=timezone.utc), datetime(2026, 11, 28, tzinfo=timezone.utc))
        oct_ = ("usgs", datetime(2026, 10, 1, tzinfo=timezone.utc), datetime(2026, 11, 1, tzinfo=timezone.utc))
        real = store.connect
        with mock.patch.object(collector.store, "connect", lambda: real(":memory:")), \
             mock.patch.object(collector.ingest, "history_jobs", lambda *a: [nov, oct_]):
            c.retry_at[("usgs", "2026-10")] = math.inf  # only November is asked for first
            c.request_history(date(2026, 10, 15))
            with c.lock:  # what _history does as it starts November: the queue is now empty
                c.queue.popleft()
                c.history["current"] = "usgs 2026-11"
            del c.retry_at[("usgs", "2026-10")]
            c.request_history(date(2026, 10, 1))  # October joins while November is still being fetched
        # November is still part of this run: resetting the count would show "done" one month early
        self.assertEqual((c.history["done"], c.history["total"]), (0, 2))

    def test_a_slow_pull_does_not_hold_up_a_fast_one(self):
        import collector
        c, release, calls = collector.Collector(), threading.Event(), []
        jobs = {"firms": lambda: calls.append("firms") or release.wait(5) and [],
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
            settle({"usgs"})  # usgs finished while firms is still running
            self.assertEqual((c.sources["usgs"]["state"], c.status()["live"]["running"]), ("ok", True))
            c._start_due()  # firms is still running and usgs is not due yet: nothing starts twice
            release.set()
            settle({"firms"})
        self.assertEqual(sorted(calls), ["firms", "usgs"])

    def test_error_kind_classifies_pull_failures(self):
        import collector
        cases = [
            ("HTTPError: HTTP Error 429: Too Many Requests", "rate_limit"),
            ("HTTPError: HTTP Error 403: Forbidden", "auth"),
            ("HTTPError: HTTP Error 401: Unauthorized", "auth"),
            ("HTTPError: HTTP Error 404: Not Found", "not_found"),
            ("HTTPError: HTTP Error 503: Service Unavailable", "server"),
            ("URLError: <urlopen error timed out>", "network"),
            ("TimeoutError: timed out", "network"),
            ("IncompleteRead: IncompleteRead(5 bytes read, 9 more expected)", "network"),
            ("ParseError: no element found: line 1, column 0", "parse"),
            ("JSONDecodeError: Expecting value: line 1 column 1 (char 0)", "parse"),
            ("RuntimeError: every Google News query failed", "other"),
            (None, None),
        ]
        self.assertEqual([(e, collector.error_kind(e)) for e, _ in cases], cases)

    def test_report_records_error_kind_until_the_next_result(self):
        import collector
        c = collector.Collector()
        c.report("reddit", "failed", None, "HTTPError: HTTP Error 401: Unauthorized")
        self.assertEqual(c.sources["reddit"]["error_kind"], "auth")
        c.report("reddit", "running")  # a retry keeps showing the last failure
        self.assertEqual(c.sources["reddit"]["error_kind"], "auth")
        c.report("reddit", "ok", 3)
        self.assertIsNone(c.sources["reddit"]["error_kind"])
        c.report("facebook", "off", None, "off: set FACEBOOK_FEEDS")  # missing config is not a failure
        self.assertEqual(c.sources["facebook"]["error_kind"], "missing_config")
        self.assertEqual(c.status()["sources"]["facebook"]["error_kind"], "missing_config")

    def test_region_keeps_philippine_land_and_nearby_sea_only(self):
        import region
        for name, (lat, lng), want in [("Manila", (14.6, 121.0), True), ("Philippine Sea", (15, 125), True),
                                       ("Jolo, south of PAR", (6.05, 121.0), True), ("far outside the region", (48.85, 2.35), False),
                                       ("Kaohsiung, inside PAR", (22.6, 120.3), False), ("Sandakan, coast on 1:50m", (5.84, 118.12), False),
                                       ("Sitangkai, south of PAR, off the 1:50m land", (4.66115, 119.39647), True),
                                       ("Semporna, Sabah", (4.479, 118.611), False)]:
            self.assertEqual(region.keep(lat, lng), want, name)
        con = store.connect(":memory:")
        base = {"source": "usgs", "category": "disaster.earthquake", "event_time": "2026-11-30 01:00:00"}
        n, err = ingest.pull(con, "usgs", lambda: [base | {"source_id": "ph", "lat": 14.6, "lng": 121.0},
                                                   base | {"source_id": "far", "lat": 48.85, "lng": 2.35}])
        self.assertEqual((n, err, con.execute("SELECT source_id FROM events").fetchall()), (1, None, [("ph",)]))
        jobs, skipped = ingest.live_jobs(1, 1, 2.5)
        self.assertFalse(any(n == "nws" or n.startswith("police") for n in [*jobs, *skipped]))
        self.assertLessEqual({"telegram", "facebook", "instagram", "reddit", "ucdp"}, set(jobs))  # no keys needed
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

    def test_a_redated_headline_keeps_its_first_time(self):
        # Google News re-dates a story it lists again: the old story must not jump back to the top as new
        con = store.connect(":memory:")
        row = {"source": "google-news", "source_id": "a|x", "category": "news.other", "lat": 1, "lng": 1,
               "time_kind": "published", "event_time": "2026-12-04 10:00:00"}
        store.upsert(con, [row], "2026-12-04 10:05:00.000001")
        store.upsert(con, [row | {"event_time": "2026-12-07 12:00:00"}], "2026-12-07 12:05:00.000001")
        quake = {"source": "eonet", "source_id": "s", "category": "disaster.storm", "lat": 1, "lng": 1,
                 "time_kind": "observed", "event_time": "2026-12-04 10:00:00"}
        store.upsert(con, [quake], "2026-12-04 10:05:00.000001")
        store.upsert(con, [quake | {"event_time": "2026-12-05 10:00:00"}], "2026-12-05 10:05:00.000001")  # a newer observation
        self.assertEqual(con.execute("SELECT source, event_time FROM events ORDER BY source").fetchall(),
                         [("eonet", "2026-12-05 10:00:00"), ("google-news", "2026-12-04 10:00:00")])
        con.close()

    def test_pull_reports_how_many_rows_are_new(self):
        con, told = store.connect(":memory:"), []
        row = {"source": "usgs", "category": "disaster.earthquake", "event_time": "2026-11-30 01:00:00", "lat": 14.6, "lng": 121.0}
        report = lambda *a, **k: told.append((a, k))
        ingest.pull(con, "usgs", lambda: [row | {"source_id": "a"}], report)
        ingest.pull(con, "usgs", lambda: [row | {"source_id": "a"}, row | {"source_id": "b"}], report)
        self.assertEqual([k.get("new") for a, k in told if a[1] == "ok"], [1, 1])  # 1 new, then 1 new of 2 fetched
        con.close()

    def test_outlet_feeds_skip_stale_cdn_copies(self):
        urls = []
        with mock.patch.object(news, "get", lambda url, **k: urls.append(url) or b"<rss/>"):
            news.fetch_news_feeds()
        self.assertEqual(len(urls), len(news.NEWS_FEEDS))
        self.assertTrue(all("nocache=" in u for u in urls))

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
                f.write("\ufeffHM_TEST_BOM=yes\n# comment\nHM_TEST_A=one\nHM_TEST_B = 'two'\n\nHM_TEST_C=three\n")
            with mock.patch.dict(os.environ, {"HM_TEST_C": "set"}):
                ingest.load_env(path)
                self.assertEqual(os.environ["HM_TEST_BOM"], "yes")  # a BOM, as Notepad may save, does not hide the first key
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
        r[0], r[1], r[26], r[28], r[33], r[49], r[50], r[53], r[54] = "9", "20150301", "141", "14", "12", "4", "Davao, Davao City, Philippines", "7.07", "125.6"
        r[25], r[32], r[56] = "1", "4", "20150301"
        r[57] = "https://example.com/news/thousands-march-in-davao-today"
        e = gdelt.parse_gdelt_row(r, gdelt.GDELT1)
        self.assertEqual((e["event_time"], e["time_precision"], e["time_kind"], e["severity"]),
                         ("2015-03-01 12:00:00", "day", "reported", "12 articles, 4 sources"))
        r[1] = "20100101"  # an article looking back at 2010: not a current event
        self.assertIsNone(gdelt.parse_gdelt_row(r, gdelt.GDELT1))
        r[1], r[33] = "20150301", "3"
        self.assertIsNone(gdelt.parse_gdelt_row(r, gdelt.GDELT1))
        r[33], r[25] = "12", "0"  # not the article's main event
        self.assertIsNone(gdelt.parse_gdelt_row(r, gdelt.GDELT1))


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

    def test_nationwide_reports_stay_off_the_heat_and_list_on_their_own(self):
        import region
        self.assertTrue(region.keep(*news.NATIONWIDE[:2]))  # a pull keeps them
        base = {"source": "rss-x", "url": None, "detail": None, "category": "news.other", "event_time": "2026-11-20 10:00:00"}
        store.upsert(self.con, [{**base, "source_id": "n1", "lat": news.NATIONWIDE[0], "lng": news.NATIONWIDE[1],
                                 "located": "country", "place": "Nationwide", "title": "Senate OKs budget"},
                                {**base, "source_id": "o1", "lat": 10.7, "lng": 122.56, "located": "outlet", "place": "Iloilo",
                                 "title": "Food park closes"}])
        day = dict(start="2026-11-20", end="2026-11-20")
        self.assertEqual(sum(c[2] for c in store.heatmap(self.con, self.f(**day))), 3)  # two protests and the outlet's
        self.assertNotIn("n1", [e["source_id"] for e in store.events(self.con, self.f(**day))])
        shelf = store.events(self.con, self.f(**day, scope="nationwide", bbox="0,0,1,1"))  # the bbox does not apply
        self.assertEqual([e["source_id"] for e in shelf], ["n1"])
        self.assertEqual(store.meta(self.con)["located"], {"point": 3, "outlet": 1, "country": 1})
        self.assertEqual(store.meta(self.con, self.f(**day, categories="news.other"))["located"], {"outlet": 1, "country": 1})
        with self.assertRaises(ValueError):
            self.f(scope="world")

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

    def test_search_needs_every_word_and_reads_wildcards_as_text(self):
        base = {"source": "rss-x", "category": "disaster.flood", "event_time": "2026-11-23 10:00:00", "lat": 10, "lng": 20}
        store.upsert(self.con, [{**base, "source_id": "a", "title": "Flood shuts market", "place": "Cebu City"},
                                {**base, "source_id": "b", "title": "Prices up 50% after storm", "detail": "Rice in Davao"}])
        day = {"start": "2026-11-20", "end": "2026-11-23"}

        def found(q):
            f = self.f(**day, q=q)
            ids = sorted(e["source_id"] for e in store.events(self.con, f))
            self.assertEqual(sum(c[2] for c in store.heatmap(self.con, f)), len(ids))  # map, list and counts agree
            self.assertEqual(sum(c["count"] for c in store.meta(self.con, f)["categories"]), len(ids))
            return ids
        self.assertEqual(found("cebu FLOOD"), ["a"])
        self.assertEqual(found("davao"), ["b"])
        self.assertEqual(found("flood davao"), [])
        self.assertEqual(found("50%"), ["b"])
        self.assertEqual(found("_"), [])
        self.assertEqual(found("\\"), [])
        self.assertEqual(found("' OR 1=1 --"), [])

    def test_parse_filters_rejects_bad_input(self):
        for qs in ({"categories": "drop table"}, {"start": "2026-13-01"}, {"start": "2026-11-02", "end": "2026-11-01"},
                   {"bbox": "1,2,3"}, {"bbox": "nan,0,1,1"}, {"zoom": "x"}, {"q": "a " * 11}, {"start": "2026-11-01", "end": "9999-12-31"},
                   # a year typed digit by digit into a date input: 0002 would queue history back to year 2
                   {"start": "0002-12-01", "end": "2026-11-01"}, {"start": "0001-01-01", "end": "2026-11-01", "tz": "-480"}, {"end": "0001-01-01"}):
            with self.assertRaises(ValueError):
                self.f(**qs)

    def test_evidence_comes_from_the_source_and_filters(self):
        base = {"category": "conflict.armed", "event_time": "2026-11-22 10:00:00", "lat": 30, "lng": 30}
        store.upsert(self.con, [{**base, "source": s, "source_id": s} for s in ("gdelt", "rss-rappler", "google-news", "mastodon", "usgs")])
        ev = dict(self.con.execute("SELECT source, evidence FROM events WHERE event_time = '2026-11-22 10:00:00'"))
        self.assertEqual(ev, {"gdelt": "coded", "rss-rappler": "headline", "google-news": "headline", "mastodon": "social", "usgs": "official"})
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
            ("rss-rappler", "1", "headline.crime", "Gunman kills two in Manila", None),
            ("rss-rappler", "2", "headline.crime", "Two held in Manila", None),  # no word left: the old kind decides
            ("mastodon", "3", "social.disaster", "Big flood in Manila", None),
            ("google-news", "4", "headline.other", "Budget vote", None),
            ("gdelt", "5", "civil.protest", "x", "Coded as: Violent protest or riot"),
            ("gdelt", "6", "crime.bombing", "x", None)])
        con.execute("PRAGMA user_version = 2")
        store._migrate(con)
        self.assertEqual(con.execute("SELECT category, evidence FROM events ORDER BY source_id").fetchall(),
                         [("crime.violent", "headline"), ("crime.violent", "headline"), ("disaster.flood", "social"),
                          ("news.other", "headline"), ("unrest.riot", "coded"), ("conflict.bombing", "coded")])
        self.assertEqual(con.execute("PRAGMA user_version").fetchone()[0], store.SCHEMA_VERSION)
        self.assertIn("seen_at", {r[1] for r in con.execute("PRAGMA table_info(events)")})
        con.close()

    def test_outlets_carrying_one_story_count_once(self):
        base = {"category": "disaster.flood", "lat": 7.07, "lng": 125.61}
        store.upsert(self.con, [
            {**base, "source": "rss-a", "source_id": "1", "actors": "Outlet A", "event_time": "2026-11-25 01:00:00",
             "title": "Flash flood hits Davao City, 3 dead"},
            {**base, "source": "google-news", "source_id": "2", "actors": "Outlet B", "event_time": "2026-11-25 05:00:00",
             "title": "3 dead as flash flood hits Davao City"},
            {**base, "source": "google-news", "source_id": "3", "actors": "Outlet C", "event_time": "2026-11-25 06:00:00",
             "title": "Davao City opens new flood control project"},  # same place and time, another story
            {**base, "source": "usgs", "source_id": "4", "event_time": "2026-11-25 02:00:00",
             "title": "Flash flood hits Davao City, 3 dead"},  # official rows are never grouped
        ])
        store.upsert(self.con, [{**base, "source": "rss-a", "source_id": "5", "actors": "Outlet A", "event_time": "2026-11-28 05:00:00",
                                 "title": "Flash flood hits Davao City, 3 dead"},  # days later: a new story
                                {**base, "source": "google-news", "source_id": "6", "actors": "Bot", "event_time": "2026-11-28 06:00:00",
                                 "title": "Light mag. 3.0 earthquake - 7.1 km southwest of Davao City"},
                                {**base, "source": "google-news", "source_id": "7", "actors": "Bot", "event_time": "2026-11-28 07:00:00",
                                 "title": "Light mag. 3.1 earthquake - 9.4 km southwest of Davao City"}])  # other numbers: other quake
        day = {"start": "2026-11-25", "end": "2026-11-28"}
        self.assertEqual(sum(c[2] for c in store.heatmap(self.con, self.f(**day))), 6)
        evs = {e["source_id"]: e for e in store.events(self.con, self.f(**day))}
        self.assertEqual(evs["1"]["story"], evs["2"]["story"])
        self.assertEqual({k: e["sources"] for k, e in evs.items()}, {"1": 2, "2": 2, "3": 1, "4": 1, "5": 1, "6": 1, "7": 1})
        flood = next(c for c in store.meta(self.con, self.f(**day))["categories"] if c["id"] == "disaster.flood")
        self.assertEqual(flood["count"], 6)  # stories, not rows: 1 and 2 count once

    def test_v4_upgrade_groups_rows_and_replaces_national_datelines(self):
        con = sqlite3.connect(":memory:")
        con.executescript(store.SCHEMA.replace("    story          INTEGER,", "").replace(
            "CREATE INDEX IF NOT EXISTS events_story ON events (story);", ""))
        row = "INSERT INTO events (source, source_id, category, evidence, event_time, time_kind, time_precision, lat, lng, located, " \
              "title, detail, place) VALUES (?, ?, 'news.other', 'headline', '2026-11-25 01:00:00', 'published', 'exact', 14.6, 121.0, " \
              "'name', ?, ?, 'Manila')"
        con.executemany(row, [("rss-inquirer", "1", "Two killed in ambush", "MANILA, Philippines — The two..."),
                              ("rss-inquirer", "2", "Two killed in ambush", "MANILA, Philippines — Police in Cebu City..."),
                              ("rss-gma", "3", "Fire in Manila", "Fire hit Tondo, Manila...")])
        con.execute("PRAGMA user_version = 4")
        places._gazetteer = {"manila": (1_600_000, 14.6, 120.98, "Manila"), "cebu city": (900_000, 10.3, 123.9, "Cebu City")}
        try:
            store._migrate(con)
            store.replace_all(con)  # as at the server's start
        finally:
            places._gazetteer = None
        # 1 names no place but the desk's: the Nationwide shelf; 2 its town, not the desk; 3 its district
        self.assertEqual(con.execute("SELECT source_id, place, story IS NOT NULL FROM events ORDER BY source_id").fetchall(),
                         [("1", "Nationwide", 1), ("2", "Cebu City", 1), ("3", "Tondo, Manila", 1)])
        con.close()

    def test_v9_upgrade_removes_post_authors_and_long_text(self):
        con = sqlite3.connect(":memory:")
        con.executescript(store.SCHEMA)
        cut = "Flood " + "x" * 194  # its place was named past the cut
        row = "INSERT INTO events (source, source_id, category, evidence, event_time, time_kind, time_precision, lat, lng, " \
              "located, title, detail, actors, url) VALUES (?, ?, 'disaster.flood', ?, '2026-11-25 01:00:00', 'posted', " \
              "'exact', 14.6, 121.0, 'name', ?, ?, ?, ?)"
        con.executemany(row, [("x", "1", "social", cut, cut + " in Manila", "@someone", "https://x.com/someone/status/1"),
                              ("rss-gma", "2", "headline", "Flood in Manila", "Summary", "GMA News", "https://g/2")])
        con.execute("PRAGMA user_version = 9")
        places._gazetteer = {"manila": (1_600_000, 14.6, 121.0, "Manila")}
        try:
            store._migrate(con)
            store.replace_all(con)  # must not drop the cut post
        finally:
            places._gazetteer = None
        self.assertEqual(con.execute("SELECT title, detail, actors, url FROM events ORDER BY source_id").fetchall(),
                         [(cut, None, None, "https://x.com/i/status/1"), ("Flood in Manila", "Summary", "GMA News", "https://g/2")])
        con.close()

    def test_v5_upgrade_files_search_rows_as_headlines_and_groups_them(self):
        con = sqlite3.connect(":memory:")
        con.executescript(store.SCHEMA)
        row = "INSERT INTO events (source, source_id, category, evidence, event_time, time_kind, time_precision, lat, lng, " \
              "located, title, story) VALUES (?, ?, 'disaster.flood', ?, '2026-11-25 01:00:00', 'published', 'exact', 7.07, " \
              "125.61, 'name', 'Flash flood hits Davao City', ?)"
        con.executemany(row, [("google-news", "1", "headline", 1), ("google-news-search", "2", "official", 2)])
        con.execute("PRAGMA user_version = 5")
        store._migrate(con)
        self.assertEqual(con.execute("SELECT evidence, story FROM events ORDER BY source_id").fetchall(),
                         [("headline", 1), ("headline", 1)])
        con.close()

    def test_meta_counts(self):
        m = store.meta(self.con)
        self.assertEqual({c["id"]: c["count"] for c in m["categories"]}["unrest.protest"], 2)
        self.assertEqual(date.fromisoformat(m["last"][:10]), date(2026, 11, 21))



def flow_tile(roads):
    """A vector tile as TomTom sends it: one layer, one line feature for each (properties, [(x, y), ...])."""
    import struct

    def varint(n):
        out = b""
        while n > 127:
            out, n = out + bytes([n & 127 | 128]), n >> 7
        return out + bytes([n])

    def field(n, body):
        return varint(n << 3 | 2) + varint(len(body)) + body
    keys, values, features = ["relative_speed", "road_closure"], [], b""
    for props, points in roads:
        tags = b""
        for k, v in props.items():
            tags += varint(keys.index(k)) + varint(len(values))
            values.append(b"\x38\x01" if v is True else b"\x19" + struct.pack("<d", v))
        geometry, x, y = b"", 0, 0
        for i, (px, py) in enumerate(points):
            geometry += varint(1 << 3 | 1) if i == 0 else varint(len(points) - 1 << 3 | 2) if i == 1 else b""
            geometry += b"".join(varint(d * 2 if d >= 0 else -d * 2 - 1) for d in (px - x, py - y))
            x, y = px, py
        features += field(2, field(2, tags) + b"\x18\x02" + field(4, geometry))
    return field(3, b"\x78\x02" + field(1, b"Traffic flow") + features + b"".join(field(3, k.encode()) for k in keys)
                 + b"".join(field(4, v) for v in values))


class Traffic(unittest.TestCase):
    MANILA = (12, 3424, 1880)

    def setUp(self):
        traffic._cache.clear()

    def test_a_tile_is_read_into_levels(self):
        data = flow_tile([({"relative_speed": .2}, [(10, 20), (300, 5), (-40, 4200)]), ({"relative_speed": .35}, [(0, 0), (1, 1)]),
                          ({"relative_speed": .75}, [(5, 5), (9, 9)]), ({"road_closure": True, "relative_speed": 0.0}, [(7, 7), (8, 8)]),
                          ({}, [(1, 1), (2, 2)])])  # no speed: no level, so not drawn
        self.assertEqual(traffic.parse_flow(data), {"heavy": [[10, 20, 300, 5, -40, 4200]], "moderate": [[0, 0, 1, 1]],
                                                    "light": [[5, 5, 9, 9]], "closed": [[7, 7, 8, 8]]})
        self.assertEqual(sum(map(len, traffic.parse_flow(b"").values())), 0)
        with self.assertRaises(ValueError):
            traffic.parse_flow(data[:-3])

    def test_only_philippine_roads_are_kept_and_a_tile_is_asked_for_once(self):
        road = flow_tile([({"relative_speed": .1}, [(2048, 2048), (2100, 2100)])])
        with mock.patch.dict("os.environ", {"TOMTOM_API_KEY": "k"}), mock.patch.object(traffic, "get", return_value=road) as get:
            self.assertEqual(len(traffic.tile(*self.MANILA)["heavy"]), 1)
            traffic.tile(*self.MANILA)
            self.assertEqual(get.call_count, 1)
            self.assertEqual(traffic.tile(8, 211, 124)["heavy"], [])  # inland Sabah, 5.3 N 117.4 E
            get.return_value = flow_tile([({"relative_speed": .1}, [(2092, 3022), (2100, 3030)])])
            self.assertEqual(traffic.tile(8, 210, 123)["heavy"], [])  # Kota Kinabalu's shore, 5.98 N 116.03 E
            for bad in ((4, 1, 1), (16, 1, 1), (6, 64, 1)):
                with self.assertRaises(ValueError):
                    traffic.tile(*bad)

    def test_no_traffic_says_why_and_never_shows_the_key(self):
        import urllib.error
        import server
        with mock.patch.dict("os.environ", {}, clear=True), self.assertRaisesRegex(traffic.Unavailable, "TOMTOM_API_KEY"):
            traffic.tile(*self.MANILA)
        refused = urllib.error.HTTPError("https://x/?key=SECRET", 403, "Forbidden", {}, None)
        with mock.patch.dict("os.environ", {"TOMTOM_API_KEY": "SECRET"}), mock.patch.object(traffic, "get", side_effect=refused), \
                mock.patch.object(server, "COLLECTOR", mock.Mock()) as collector:
            with self.assertRaisesRegex(traffic.Unavailable, "refused the key.*403") as e:
                server.traffic_tile(*self.MANILA)
        self.assertNotIn("SECRET", str(e.exception))
        with mock.patch.dict("os.environ", {"TOMTOM_API_KEY": "SECRET"}), \
                mock.patch.object(traffic, "get", side_effect=http.client.IncompleteRead(b"")), self.assertRaises(traffic.Unavailable):
            traffic.tile(*self.MANILA)
        self.assertEqual(collector.report.call_args.args[:2], ("tomtom", "failed"))


class Server(unittest.TestCase):
    def test_requests_from_other_sites_and_hosts_are_refused(self):
        import server
        httpd = server.Server(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        port = httpd.server_address[1]

        def status(headers, method="GET", path="/api/status"):
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
            c.request(method, path, headers=headers)
            r = c.getresponse()
            r.read()
            c.close()
            return r.status
        try:
            self.assertEqual(status({}), 200)
            self.assertEqual(status({"Host": f"localhost:{port}", "Sec-Fetch-Site": "same-origin"}), 200)
            self.assertEqual(status({"Host": f"[::1]:{port}"}), 200)
            self.assertEqual(status({"Host": f"localhost:{port}", "Sec-Fetch-Site": "cross-site"}), 403)
            self.assertEqual(status({"Host": f"evil.example:{port}"}), 403)
            self.assertEqual(status({}, "HEAD", "/map.html"), 200)
            self.assertEqual(status({"Host": f"evil.example:{port}"}, "HEAD", "/map.html"), 403)
        finally:
            httpd.shutdown()
            httpd.server_close()

    def test_a_tile_the_browser_no_longer_wants_is_no_server_error(self):
        import server
        handler = mock.Mock(spec=server.Handler)
        handler._json.side_effect = ConnectionAbortedError
        with mock.patch.object(server, "traffic_tile", return_value={}), self.assertRaises(ConnectionAbortedError):
            server.Handler._traffic(handler, 9, 428, 235)
        handler._json.assert_called_once()  # no second answer into the closed connection
        handler.log_error.assert_not_called()

    def test_connections_that_arrive_together_are_not_refused(self):
        import server
        httpd = server.Server(("127.0.0.1", 0), server.Handler)  # not accepting yet: every connection waits in the queue
        waiting = []
        try:
            for _ in range(40):
                waiting.append(socket.create_connection(httpd.server_address, timeout=5))
        finally:
            for s in waiting:
                s.close()
            httpd.server_close()

    def test_a_second_server_cannot_take_the_same_port(self):
        import server
        first = server.Server(("127.0.0.1", 0), server.Handler)
        try:
            with self.assertRaises(OSError):
                server.Server(("127.0.0.1", first.server_port), server.Handler)
        finally:
            first.server_close()

    def test_captures_start_only_when_configured_and_a_failure_does_not_end_the_loop(self):
        import server

        def started(env):
            with mock.patch.dict("os.environ", env, clear=True), mock.patch.object(server.threading, "Thread") as thread, \
                    mock.patch("sys.stdout"), mock.patch("sys.stderr"):
                server.start_captures()
                return thread.call_args.kwargs["args"] if thread.called else None
        self.assertIsNone(started({}))  # no CAPTURE_URLS
        self.assertIsNone(started({"CAPTURE_URLS": "https://x.com/search?q=baha", "CAPTURE_INTERVAL_MINUTES": "0"}))
        for bad in ("soon", "-5", "nan", "inf"):
            self.assertIsNone(started({"CAPTURE_URLS": "https://x.com/search?q=baha", "CAPTURE_INTERVAL_MINUTES": bad}), bad)
        self.assertEqual(started({"CAPTURE_URLS": " https://x.com/a , https://x.com/b ,"}), (["https://x.com/a", "https://x.com/b"], None, 15))
        self.assertEqual(started({"CAPTURE_URLS": "https://x.com/a", "CAPTURE_CDP_URL": "http://localhost:9222",
                                  "CAPTURE_INTERVAL_MINUTES": "5"}), (["https://x.com/a"], "http://localhost:9222", 5))

        class Stop(BaseException):  # ends the endless loop after its first sleep
            pass
        reports = []
        collector = mock.Mock(report=lambda *a, **k: reports.append(a[:2]))
        with mock.patch.object(server, "COLLECTOR", collector), mock.patch("sys.stderr"), \
                mock.patch.object(server.ingest, "run_social_captures", side_effect=ImportError("No module named 'playwright'")), \
                mock.patch.object(server.time, "sleep", side_effect=Stop) as sleep:
            with self.assertRaises(Stop):
                server.capture_loop(["https://x.com/a"], None, 15)
        self.assertEqual(reports, [("captures", "failed")])
        sleep.assert_called_once_with(900)

        # the user's Chrome is closed: no run, no failure, and an older result is no longer listed
        collector = mock.Mock(lock=threading.Lock(), sources={"captures": {"state": "ok"}, "usgs": {"state": "ok"}})
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            url = f"http://127.0.0.1:{s.getsockname()[1]}"
            with mock.patch.object(server, "COLLECTOR", collector), mock.patch("sys.stdout"), \
                    mock.patch.object(server.ingest, "run_social_captures") as run, \
                    mock.patch.object(server.time, "sleep", side_effect=Stop):
                with self.assertRaises(Stop):
                    server.capture_loop(["https://x.com/a"], url, 15)
                run.assert_not_called()
                self.assertEqual(list(collector.sources), ["usgs"])
                collector.report.assert_not_called()
                s.listen()  # now it is open
                with self.assertRaises(Stop):
                    server.capture_loop(["https://x.com/a"], url, 15)
                run.assert_called_once()


if __name__ == "__main__":
    unittest.main()
