"""python -m unittest -v"""
import unittest
from datetime import date

import ingest
import store


def gdelt_row(root="14", geo_type="4", lat="10.5", lng="20.5"):
    r = [""] * 61
    r[0], r[26], r[28], r[51], r[52], r[56], r[57] = "123", root + "1", root, geo_type, "Paris, France", lat, lng
    r[59], r[60] = "20261127154500", "https://example.com/a"
    return r


class Parsers(unittest.TestCase):
    def test_gdelt_keeps_protest_with_city_geo(self):
        e = ingest.parse_gdelt_row(gdelt_row())
        self.assertEqual((e["category"], e["lat"], e["event_time"]), ("civil.protest", 10.5, "2026-11-27 15:45:00"))

    def test_gdelt_drops_other_codes_and_country_centroids(self):
        self.assertIsNone(ingest.parse_gdelt_row(gdelt_row(root="04")))
        self.assertIsNone(ingest.parse_gdelt_row(gdelt_row(geo_type="1")))
        self.assertIsNone(ingest.parse_gdelt_row(gdelt_row(lat="")))

    def test_eonet_takes_gdacs_key_and_averages_polygon(self):
        data = {"events": [
            {"id": "A", "title": "fire", "categories": [{"id": "wildfires"}],
             "sources": [{"id": "GDACS", "url": "https://www.gdacs.org/report.aspx?eventtype=WF&eventid=1034058"}],
             "geometry": [{"date": "2026-11-01T00:00:00Z", "type": "Point", "coordinates": [1, 2]}]},
            {"id": "B", "title": "ice", "categories": [{"id": "seaLakeIce"}], "sources": [],
             "geometry": [{"date": "2026-11-01T00:00:00Z", "type": "Polygon",
                           "coordinates": [[[0, 0], [2, 0], [2, 4], [0, 4]]]}]},
        ]}
        a, b = ingest.parse_eonet(data)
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
        (e,) = ingest.parse_gdacs_rss(xml)  # EQ dropped: USGS covers it
        self.assertEqual((e["source_id"], e["category"], e["lat"], e["lng"], e["event_time"], e["detail"]),
                         ("WF1034058", "disaster.wildfire", -17.5, 128.25, "2026-11-26 15:26:44", "Green alert"))


class Store(unittest.TestCase):
    def setUp(self):
        self.con = store.connect(":memory:")
        base = {"source": "t", "title": None, "detail": None, "url": None}
        store.upsert(self.con, [
            {**base, "source_id": "1", "category": "civil.protest", "event_time": "2026-11-20 10:00:00", "lat": 10.01, "lng": 20.01},
            {**base, "source_id": "2", "category": "civil.protest", "event_time": "2026-11-20 23:59:59", "lat": 10.02, "lng": 20.02},
            {**base, "source_id": "3", "category": "disaster.flood", "event_time": "2026-11-21 00:00:00", "lat": 10.0, "lng": 20.0},
            {**base, "source_id": "1", "category": "civil.protest", "event_time": "2026-11-20 10:00:00", "lat": 10.01, "lng": 20.01},
        ])

    def f(self, **qs):
        return store.parse_filters({k: [v] for k, v in qs.items()})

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

    def test_meta_counts(self):
        m = store.meta(self.con)
        self.assertEqual({c["id"]: c["count"] for c in m["categories"]}["civil.protest"], 2)
        self.assertEqual(date.fromisoformat(m["last"][:10]), date(2026, 11, 21))


if __name__ == "__main__":
    unittest.main()
