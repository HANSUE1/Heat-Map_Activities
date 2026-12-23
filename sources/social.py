"""Public social media posts: Mastodon, Bluesky, Telegram, Facebook, Instagram and Reddit (all keyless).

Facebook and Instagram have no public post search: the newest posts of the news and agency pages listed below are read,
logged out, from what Facebook's page widget and Instagram's profile embed show anyone. Both are undocumented and may stop
or change. X needs a paid API plan, so it is not pulled.
X, Instagram and Facebook posts can also come from feeds you scrolled yourself: examples/capture_json.py saves the JSON
the sites' own pages load, and parse_capture reads it (ingest.py --captures).
"""
import base64
import hashlib
import json
import re
import time
import unicodedata
import urllib.error
from collections import deque
from datetime import datetime, timezone
from html.parser import HTMLParser
from urllib.parse import urlencode, urljoin, urlparse

from .common import dedup, each, get, iso, strip_html, ts
from .keywords import GRAVE, SOCIAL_WORDS, SOFT, word_category
from .news import FOREIGN, NATIONAL, _gnews_url, file_headline, parse_feed
from .places import BIG_CITY, gazetteer, locate

# Several instances: one may be down or blocked (mastodon.social resets connections from some networks).
# Federated posts keep one uri everywhere, so dedup() merges the copies.
MASTODON = ("https://mastodon.social", "https://mastodon.online", "https://mas.to")


# A post about the past is not news from its place now: "10 years ago", "anniversary of", "the 2025 fire season".
# shortcut: drops a current event that cites an older year ("worst flood since 2010"); measured on 1,653 posts:
# 16 phrase and 91 year hits, mostly history and climate articles. Revisit if real events go missing.
RETROSPECTIVE = re.compile(r"\b(years? ago|anniversary|on this day|this day in|#?OTD)\b", re.I)
YEAR = re.compile(r"\b(1[89]\d\d|20\d\d)\b")
# An earthquake post that states a magnitude ("M 4.9", "Mww 5.00", "Mag: 4.3", "5.0 magnitude") relays a seismic network
# the map reads first-hand, with exact coordinates. Measured on 112 stored quake posts: 96 dropped; the 16 kept are
# felt reports, questions and tsunami bulletins, which is what social posts add.
MAGNITUDE = re.compile(r"\bM[a-z]{0,2}\s?\d\.\d|\b\d\.\d\s?(?:M\b|magnitude)|\bmag(?:nitude)?\s*[:=]?\s*\d", re.I)

# A storm word without a storm: a weather bulletin that says none is being watched, and a radio song chart ("Ako Ang
# Bagyo"). Measured on 90 stored posts (16 Dec 2026): 2 and 4 dropped, no real report among them. "Walang pasok dahil sa
# bagyo" (no classes because of the typhoon) is news: the bulletin must say nothing is watched or seen.
NO_STORM = re.compile(r"\bwala(?:ng?| pang?)\b[^.!?]{0,20}\b(?:binabantayan|na-?mo-?monitor|namomonitor|namataan)\b"
                      r"|\bno (?:active )?(?:low[- ]pressure area|LPA|tropical cyclone)|\btop \d+ countdown\b", re.I)


# Posts come from a worldwide stream, so a town's name alone does not place one: San Francisco, San Antonio and Santa
# Cruz are also abroad. Measured on a week of posts (8 Dec 2026): 76 of 81 placed by a name were foreign (NWS
# advisories for San Francisco CA, ICE in San Antonio TX). A post keeps a named place only beside a Philippine-only word,
# or when the place is a big city and the post names no foreign one.
def philippine(text, place):
    # before the Philippine names: "Marcos" is also a surname abroad. An all-capitals post ("HOT NIGHT 26C MANILA, 26C
    # DILI ... BEIJING") is read in title case too: the names are matched as written.
    if FOREIGN.search(text) or (text.isupper() and FOREIGN.search(text.title())):
        return False
    if NATIONAL.search(text):
        return True
    town = gazetteer().get("manila" if place.endswith(", Manila") else place.lower())  # a district is Manila (places.DISTRICTS)
    return bool(town) and town[0] >= BIG_CITY


MASTODON_LINK = re.compile(r"(https://[^/]+)/(?:@[^/]+|(?:users/[^/]+/)?statuses)/(\d+)/?$")
BLUESKY_URI = re.compile(r"at://(did:[^/]+)/[^/]+/([^/]+)$")
FACEBOOK_LINK = re.compile(r"facebook\.com/(\d+)/?$"
                           r"|(?:/posts/|/videos/|/reel/|/permalink/|story_fbid=|[?&]fbid=|[?&]v=)(?:[^/?&#]+/)?(\d+)(?![^/?&#])")


FACEBOOK_PAGE_POST = re.compile(r"facebook\.com/[\w.-]+/posts/pfbid\w+")


def without_handle(source, sid, url):
    """(source_id, url) with no person's handle in either; url is None when the post has no such link. Safe to run twice."""
    m = source == "mastodon" and (MASTODON_LINK.match(sid) or MASTODON_LINK.match(url or ""))
    if m:  # every form of a post's address gives one key; before the check below, so rows keyed by v11 are keyed again
        link = f"{m[1]}/statuses/{m[2]}"
        return hashlib.sha256(link.encode()).hexdigest()[:32], link
    if re.fullmatch(r"[0-9a-f]{32}|\d+", sid):
        return sid, url
    digest = hashlib.sha256(sid.encode()).hexdigest()[:32]  # one post keeps one key, so it is still stored once
    if source == "mastodon":  # other fediverse software has its own link shapes: no link
        return digest, None
    if source == "bluesky":  # the DID is the account's permanent id, not its handle; no post link works without one
        m = BLUESKY_URI.match(sid)
        return (sid, f"https://bsky.app/profile/{m[1]}/post/{m[2]}") if m else (digest, None)
    # Telegram, and Facebook's newer posts, have no link without the page's name. Only listed pages, which are outlets and
    # offices, not people, are read there, so theirs are kept: a report nobody can check is worth nothing
    if source == "telegram":
        return digest, f"https://t.me/{sid}" if re.fullmatch(r"\w+/\d+", sid) else None
    if source == "facebook":
        m = FACEBOOK_LINK.search(url or "")
        post = m and (m[1] or m[2])
        if post:
            return post, f"https://www.facebook.com/{post}"
        page = FACEBOOK_PAGE_POST.search(url or "")
        return digest, page and f"https://www.{page[0]}"
    return sid, url


def not_news(cat, when, text):
    """A post about the past, a relayed magnitude, a bulletin that says there is no storm, sport or showbiz."""
    return (RETROSPECTIVE.search(text) or any(int(y) < int(when[:4]) for y in YEAR.findall(text))
            or (cat == "disaster.earthquake" and MAGNITUDE.search(text))
            or (cat == "disaster.storm" and NO_STORM.search(text))
            or (SOFT.search(text) and not GRAVE.search(text)))


def social_row(source, sid, cat, when, text, url, raw=""):
    """One post as an event row, or None. The author is never stored, and only the first 200 characters are (the title)."""
    text = text and text[:1000]  # judged on more than is stored: a place may be named past the cut
    if text and (text.startswith("@") or not_news(cat, when, text)):  # "@someone ...": a reply, talk about news
        return None
    loc = text and locate(text, raw)
    # Aurora is also in Illinois and Colorado: the one province name that placed foreign posts (Dec 2026)
    if not loc or ((loc[2] == "name" or loc[3] == "Aurora") and not philippine(text, loc[3])):
        return None
    return _row(source, sid, cat, when, text, url, loc)


# A station signs its posts with its city ("... SA UKRAINE - BOMBO RADYO BUTUAN"): not where anything happened
SIGNATURE = re.compile(r"\b(?:Bombo|Brigada|Radyo)[ -]?(?:Radyo|News|Pilipinas)(?:[ -]?FM)?(?-i: (?:Cagayan de Oro|General Santos|[A-Z]\w+))?"
                       r"|#\w*(?:bombo|brigada|radyo)\w*", re.I)
# What disaster offices post on a quiet day
ROUTINE = re.compile(r"\b(weather (?:outlook|forecast)|heat index|second counts|convenes?|inter-agency meeting)\b", re.I)


def page_row(source, sid, when, text, url):
    """One post of a listed Philippine page, channel or account as an event row, or None. Held to the headlines' rule
    (news.file_headline: bad news only), as these pages also post greetings, sport and showbiz all day. A post that
    names no place is dropped, like every social post. Safe to run again on a stored title of under 200 characters."""
    # NFKC: pages write headlines in "bold" mathematical letters, which no word or place name matches
    text = " ".join(unicodedata.normalize("NFKC", text or "").split())[:1000]
    said = SIGNATURE.sub(" ", text)
    cat, loc = file_headline(source, None, None, said[:200], said[200:]) or (None, None)
    if not cat or loc[2] == "country" or ROUTINE.search(text) or not_news(cat, when, text):
        return None
    return _row(source, sid, cat, when, text, url, loc)


def _row(source, sid, cat, when, text, url, loc):
    sid, url = without_handle(source, sid, url)
    if not url:  # nothing to check it by
        return None
    return {"source": source, "source_id": sid, "category": cat, "event_time": when, "time_kind": "posted",
            "lat": loc[0], "lng": loc[1], "located": loc[2], "place": loc[3],
            "title": text[:200], "url": url}


def parse_mastodon(statuses, cat):
    for s in statuses:
        if (s.get("account") or {}).get("bot"):  # feed mirrors (USGS, PHIVOLCS...): the map has seismic data first-hand
            continue
        yield social_row("mastodon", s["uri"], cat, iso(s["created_at"]), strip_html(s["content"]),
                         s.get("url") or s["uri"], s["content"])


def fetch_mastodon():
    def instance(base):
        for w, cat in SOCIAL_WORDS.items():
            yield from parse_mastodon(json.loads(get(f"{base}/api/v1/timelines/tag/{w}?limit=40", tries=1)), cat)
    return each("mastodon", MASTODON, instance)


# bot: the account says it is automated (bridged Mastodon bots carry it too); !no-unauthenticated: the author asks
# that people who are not logged in do not see the post, and this map shows it to anyone
BSKY_SKIP = {"bot", "!no-unauthenticated"}


def parse_bluesky(posts, cat):
    for p in posts:
        if any(lb.get("val") in BSKY_SKIP for lb in p["author"].get("labels") or ()):
            continue
        rec = p["record"]
        link = ((rec.get("embed") or {}).get("external") or {}).get("uri", "")
        yield social_row("bluesky", p["uri"], cat, iso(p["indexedAt"]), " ".join(rec.get("text", "").split()), None, link)


def fetch_bluesky(since, handle=None, app_password=None):
    """Posts since `since` (aware datetime). Search is open on the public AppView; if it is refused and an app password
    is set (Bluesky Settings > Privacy and security > App passwords), search logged in instead."""
    def search(base, headers=None):
        q = {"sort": "latest", "limit": 100, "since": since.strftime("%Y-%m-%dT%H:%M:%SZ")}
        return dedup(r for w, cat in SOCIAL_WORDS.items() for r in parse_bluesky(json.loads(get(
            f"{base}/xrpc/app.bsky.feed.searchPosts?{urlencode({**q, 'q': w})}", tries=1, headers=headers))["posts"], cat))
    try:
        return search("https://api.bsky.app")
    except urllib.error.HTTPError as e:
        if e.code not in (401, 403) or not (handle and app_password):
            raise
    # AUTH: logged-in search with BSKY_HANDLE and BSKY_APP_PASSWORD, from here to the end of the function
    # shortcut: a new session per pull; Bluesky allows 300 a day, so keep this fallback's interval at 5 min or more
    body = json.dumps({"identifier": handle, "password": app_password}).encode()
    jwt = json.loads(get("https://bsky.social/xrpc/com.atproto.server.createSession", tries=1, data=body,
                         headers={"Content-Type": "application/json"}))["accessJwt"]
    return search("https://bsky.social", {"Authorization": f"Bearer {jwt}"})


def parse_reddit(listing, cat):
    for c in listing["data"]["children"]:
        d = c["data"]
        if d.get("over_18"):
            continue
        yield social_row("reddit", d["id"], cat, ts(datetime.fromtimestamp(d["created_utc"], timezone.utc)),
                         " ".join(d["title"].split()), "https://www.reddit.com" + d["permalink"],
                         f"{d.get('url', '')} {d.get('selftext', '')}")


def fetch_reddit(client_id, secret):
    # AUTH: app credentials (REDDIT_CLIENT_ID, REDDIT_SECRET), no user login
    # app-only OAuth: create a "script" app at https://www.reddit.com/prefs/apps
    basic = base64.b64encode(f"{client_id}:{secret}".encode()).decode()
    token = json.loads(get("https://www.reddit.com/api/v1/access_token", tries=1, data=b"grant_type=client_credentials",
                           headers={"Authorization": f"Basic {basic}"}))["access_token"]
    auth = {"Authorization": f"Bearer {token}"}
    return dedup(r for w, cat in SOCIAL_WORDS.items() for r in parse_reddit(json.loads(get(
        f"https://oauth.reddit.com/search?{urlencode({'q': w, 'sort': 'new', 't': 'week', 'limit': 100})}",
        headers=auth)), cat))


def fetch_reddit_index(subs):
    """The posts of these subreddits that Google News lists, titles only. Reddit itself refuses programs without its keys
    (no feeds since Nov 2026), but lets Google index it. A post shows up some hours late, and not every post does."""
    listed = []

    def search(q):
        posts = list(parse_feed(get(_gnews_url("rss/search", "PH", q), tries=1, timeout=30)))
        listed.extend(posts)
        return (page_row("reddit", link, when, title.removesuffix(" - Reddit"), link) for title, link, when, _ in posts)
    sites = [f"site:reddit.com/r/{s}" for s in _names(subs)]
    groups = [" OR ".join(sites[i:i + REDDIT_GROUP]) for i in range(0, len(sites), REDDIT_GROUP)]
    # a search gives 100 posts at most, fewer than r/Philippines has in a week: its last day is asked for as well
    rows = each_page("reddit", [f"site:reddit.com/r/Philippines when:{d}" for d in ("1d", "7d")]
                     + [f"({g}) when:7d" for g in groups], search)
    if not listed:
        raise ValueError("Google News lists no Reddit posts any more, or the format changed")
    return rows


def _names(listed):
    """The entries of a comma-separated setting, without blanks."""
    return [n.strip() for n in listed if n.strip()]


# The pages, channels and accounts read when .env lists none: outlets, police, disaster offices and agencies. Each one was
# read on 24 Dec 2026 and had posts of that week. A name alone proves nothing: Telegram's "phivolcs" is someone else's.
FACEBOOK_PAGES = """gmanews abscbnNEWS inquirerdotnet philstarnews TV5NewsPH rapplerdotcom manilabulletin themanilatimes PTVph
    pnagovph Interaksyon OneNewsPH abantenews tempophl journalnewscomph dzrhnews dzbb594 bomboradyophilippines
    brigadanewsfmmanila RadyoPilipinas GMARegionalTV bomboradyo.bacolod bomboradyocauayan bombodagupan bombolaoag
    bomboradyovigan bomboradyolegazpi bomboradyoroxas DYINBomboRadyoKalibo bomboradyokoronadal bomboradyogensan
    BomboRadyoButuan sunstardavaonews sspampanga thefreemannews PanayNews DailyGuardianPH mindanews PalawanNewsPage
    palawandaily mindanaogoldstar lsdenewstacloban EdgeDavao davaotoday puntocenluzon negrosdailybulletin NDRRMC
    civildefensePH MMDAPH DILGBFP PoliceRegionalOffice3 coastguardph phredcross
    NationalBureauofInvestigationOfficial MnlCDRRMD CebuCityDRRMO MarikinaRescue161 IloiloCityDRRMO""".split()
INSTAGRAM_ACCOUNTS = """gmanews abscbnnews inquirerdotnet philstarnews rappler manilabulletin tv5newsph themanilatimes ptvph interaksyon
    1newsph net25tv journaltonight dzrhdigital gmaregionaltv sunstarcebu cdndigital dailyguardianph mindanewsdotcom
    palawannewsofficial mindanaogoldstar davaotoday puntocenluzon philredcross""".split()
TELEGRAM_CHANNELS = """themanilatimes breakingnewsph""".split()
# In this order they make groups of REDDIT_GROUP: the two that fill a search, makati and Iloilo, are in different ones
REDDIT_SUBS = """newsPH QuezonCity Manila makati Caloocan cavite Batangas Pampanga bicol baguio Palawan Cebu
    Iloilo Bacolod Tacloban Bohol Leyte Butuan davao DavaoCity Mindanao cagayandeoro Zamboanga commutersph""".split()
REDDIT_GROUP = 6  # subreddits in one Google search. One search each (32 a pull) got 429 on 24 Dec 2026
PAGE_PAUSE_S = 2  # between two pages of one site


def each_page(source, names, fetch):
    """each() for the pages of one site, slowly. Once the site refuses one, the rest are not asked until the next pull."""
    refused = []

    def one(name):
        if refused:
            raise RuntimeError("not asked: the site refused an earlier page")
        time.sleep(PAGE_PAUSE_S)
        try:
            return list(fetch(name))
        except urllib.error.HTTPError as e:
            if e.code in (401, 403, 429):
                refused.append(name)
            raise
    return each(source, _names(names), one)


class _FacebookPosts(HTMLParser):
    """The posts in the page widget's markup: self.posts, each [text, unix time, link]."""
    VOID = {"area", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "wbr"}

    def __init__(self):
        super().__init__()
        self.posts, self.open, self.href = [], [], None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        classes = (a.get("class") or "").split()
        if "userContentWrapper" in classes:
            self.posts.append(["", None, None])
        if tag == "a":
            self.href = a.get("href")
        if a.get("data-utime") and self.posts and not self.posts[-1][1]:  # the first time is the post's own
            self.posts[-1][1:] = int(a["data-utime"]), self.href
        if tag not in self.VOID:
            # text_exposed_hide: the "..." and "See more" of a long post, whose whole text follows
            self.open.append("text" if a.get("data-testid") == "post_message" and self.posts
                             else "skip" if "text_exposed_hide" in classes else tag)
        self.gap(tag)

    def handle_endtag(self, tag):
        if tag not in self.VOID and self.open:
            self.open.pop()
        self.gap(tag)

    def gap(self, tag):
        if tag in ("br", "p", "div"):  # not span: a hashtag is two of them
            self.handle_data(" ")

    def handle_data(self, data):
        if "text" in self.open and "skip" not in self.open:
            self.posts[-1][0] += data


def parse_facebook(reply):
    """The page widget's timeline reply: a page's ~5 newest posts."""
    widget = _FacebookPosts()
    if reply:
        widget.feed(json.loads(reply.removeprefix("for (;;);"))["payload"]["content"]["markup"]["__html"])
    if not any(when for _, when, _ in widget.posts):
        raise ValueError("no posts: no such page, it does not allow the widget, or the format changed")
    for text, when, link in widget.posts:
        if when and link:
            link = urljoin("https://www.facebook.com", link)
            yield page_row("facebook", link, ts(datetime.fromtimestamp(when, timezone.utc)), text, link)


def fetch_facebook(pages):
    """The timeline part of Facebook's Page Plugin, the box other websites show a page in. No login."""
    def page(name):
        config = {"app_id": "776730922422337",  # the plugin's own default, for a site without a Facebook app
                  "href": f"https://www.facebook.com/{name}", "tabs": "timeline", "width": 500, "height": 1500,
                  "has_cta": False, "has_small_header": False, "has_adapt_container_width": True, "has_cover": True,
                  "has_posts": False, "can_personalize": False, "is_xfbml": False, "referer_uri": ""}
        return parse_facebook(get("https://www.facebook.com/platform/plugin/tab/renderer/?" + urlencode(
            {"key": "timeline", "config_json": json.dumps(config), "__a": 1}), tries=1, timeout=30).decode())
    return each_page("facebook", pages, page)


def parse_instagram_embed(page):
    """The embed view of a profile: its 6 newest posts, as a JSON string inside a script's JSON."""
    _, key, rest = page.partition('"contextJSON":')
    context = json.JSONDecoder().raw_decode(rest)[0] if key else None
    if not context:
        raise ValueError("no posts: no such account, its embed is off, or the format changed")
    for item in (json.loads(context).get("context") or {}).get("graphql_media") or []:
        m = item.get("shortcode_media") or {}
        if not (m.get("shortcode") and m.get("taken_at_timestamp")):
            continue
        caption = (m.get("edge_media_to_caption") or {}).get("edges") or [{"node": {}}]
        url = f"https://www.instagram.com/p/{m['shortcode']}/"
        yield page_row("instagram", url, ts(datetime.fromtimestamp(m["taken_at_timestamp"], timezone.utc)),
                       caption[0]["node"].get("text"), url)


def fetch_instagram_embeds(accounts):
    """The embed view other websites show a public profile in. No login."""
    return each_page("instagram", accounts, lambda name: parse_instagram_embed(
        get(f"https://www.instagram.com/{name.lstrip('@')}/embed/", tries=1, timeout=30).decode()))


def parse_telegram(page):
    """Public channel web preview (t.me/s/<channel>): ~20 newest posts."""
    if 'data-post="' not in page:
        raise ValueError("no posts: no such channel, or its preview is off")
    for chunk in page.split('data-post="')[1:]:
        post = chunk.split('"', 1)[0]
        m = re.search(r'class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', chunk, re.S)
        when = re.search(r'<time datetime="([^"]+)"', chunk)
        if m and when:
            yield page_row("telegram", post, ts(datetime.fromisoformat(when.group(1))), strip_html(m.group(1)), None)


def fetch_telegram(channels):
    return each_page("telegram", channels, lambda ch: parse_telegram(get(f"https://t.me/s/{ch}").decode()))


def parse_page_feed(xml, source):
    """RSS or Atom of a Facebook page or Instagram account, made by a bridge (RSS.app, FetchRSS, RSS-Bridge, RSSHub).
    Kept only if the post uses a search word, like Telegram."""
    for title, link, when, summary in parse_feed(xml):
        text = summary if len(summary) > len(title) else " ".join(title.split())  # bridges cut the title, the summary has the post
        cat = word_category(text)
        if cat:
            yield social_row(source, link or text[:200], cat, when, text, link, link)


def fetch_page_feeds(source, urls):
    return each(source, _names(urls), lambda url: parse_page_feed(get(url, tries=1), source))


def parse_instagram(reply):
    """Graph API business_discovery reply: newest posts of one public business or creator account."""
    bd = reply["business_discovery"]
    for m in (bd.get("media") or {}).get("data", []):
        text = " ".join((m.get("caption") or "").split())
        cat = word_category(text)
        if cat:
            yield social_row("instagram", m["permalink"], cat,
                             ts(datetime.strptime(m["timestamp"], "%Y-%m-%dT%H:%M:%S%z")), text, m["permalink"])


def fetch_instagram(ig_user_id, token, accounts):
    # AUTH: your own account's user token (IG_USER_ID, IG_TOKEN)
    # Business Discovery: your own Instagram professional account (linked to a Facebook page) reads other public
    # business and creator accounts. Personal accounts cannot be read. Token: a Facebook app's user token with instagram_basic.
    def account(name):
        name = name.lstrip("@")
        fields = f"business_discovery.username({name}){{username,media.limit(50){{caption,timestamp,permalink}}}}"
        return parse_instagram(json.loads(get(
            f"https://graph.facebook.com/{ig_user_id}?{urlencode({'fields': fields, 'access_token': token})}")))
    return each("instagram-api", _names(accounts), account)


# AUTH: the capture parsers below read pages an account may be logged in to; see AUTH in ingest.py and core/browser.py
# ---- feeds captured in a logged-in browser (examples/capture_json.py): the JSON the sites' own pages load.
# These are private, undocumented formats that change without notice, so each parser looks for the post objects
# anywhere in a reply (_walk) rather than at one path: X's home, search and profile timelines share the tweet object.

def _walk(payload, skip=()):
    """Every dict in a decoded JSON reply, outermost first. Subtrees under a key in skip are not entered."""
    queue = deque([payload])
    while queue:
        o = queue.popleft()
        if isinstance(o, dict):
            yield o
            queue.extend(v for k, v in o.items() if k not in skip)
        elif isinstance(o, list):
            queue.extend(o)


def _x_tweet(result):
    """The tweet a timeline entry shows: unwrapped from its visibility wrapper, the original for a repost."""
    if result.get("__typename") == "TweetWithVisibilityResults":
        result = result.get("tweet") or {}
    original = ((result.get("legacy") or {}).get("retweeted_status_results") or {}).get("result")
    return _x_tweet(original) if original else result


def parse_x_capture(payload):
    """A captured X timeline reply (HomeTimeline, SearchTimeline, UserTweets...). Ads and posts with no search word are
    dropped. Reads both X's current fields (details.full_text, created_at_ms) and the older legacy ones."""
    for entry in _walk(payload):
        if "tweet_results" not in entry or entry.get("promotedMetadata"):
            continue
        t = _x_tweet(entry["tweet_results"].get("result") or {})
        details, legacy = t.get("details") or {}, t.get("legacy") or {}
        note = (((t.get("note_tweet") or {}).get("note_tweet_results") or {}).get("result") or {}).get("text")
        text = " ".join((note or details.get("full_text") or legacy.get("full_text") or "").split())  # note: a long post
        if details.get("created_at_ms"):
            when = ts(datetime.fromtimestamp(details["created_at_ms"] / 1000, timezone.utc))
        elif legacy.get("created_at"):
            when = ts(datetime.strptime(legacy["created_at"], "%a %b %d %H:%M:%S %z %Y"))
        else:
            continue
        cat = word_category(text)
        if cat and t.get("rest_id"):
            links = " ".join(u.get("expanded_url") or "" for u in t.get("url_entities") or (legacy.get("entities") or {}).get("urls") or ())
            yield social_row("x", t["rest_id"], cat, when, text, f"https://x.com/i/status/{t['rest_id']}", links)  # /i/: no handle


# X puts a search's first posts in the page itself, as JSON in a JavaScript string; only later ones come as replies
X_EMBEDDED = re.compile(r'value:("[^"\\]*(?:\\.[^"\\]*)*")')


def x_page_replies(html):
    """The timeline replies embedded in an X page's HTML, decoded: each is a payload for parse_x_capture."""
    # \x3C ("<") is the one escape JavaScript has here and JSON does not
    return [json.loads(json.loads(s.replace("\\x3C", "\\u003C"))) for s in X_EMBEDDED.findall(html) if "tweet_results" in s]


def parse_instagram_capture(payload):
    """A captured Instagram feed reply (graphql/query): posts and suggested posts; ads are dropped. Keyed by permalink,
    as parse_instagram is, so a post read both ways is one row. A post's location tag is its point."""
    for m in _walk(payload, skip={"ad", "carousel_media"}):  # carousel slides repeat their post's fields
        if not ("code" in m and m.get("taken_at") and (m.get("user") or {}).get("username")):
            continue
        text = " ".join(((m.get("caption") or {}).get("text") or "").split())
        cat = word_category(text)
        if not cat:
            continue
        loc = m.get("location") or {}
        geo = f"geo:{loc['lat']:.6f},{loc['lng']:.6f}" if loc.get("lat") is not None and loc.get("lng") is not None else ""
        url = f"https://www.instagram.com/p/{m['code']}/"
        yield social_row("instagram", url, cat, ts(datetime.fromtimestamp(m["taken_at"], timezone.utc)), text, url, geo)


def parse_facebook_capture(payload):
    """A captured Facebook feed reply (api/graphql, often several JSON documents saved as one array): every Story with a
    post_id. Sponsored stories are dropped. The text and time are the first found inside the story,
    outermost first, so a shared post's own words win over the post it shares (which is a Story of its own)."""
    # shortcut: written from the known shape of Facebook's web feed, not from a capture (none was saved yet);
    # check against a real raw_capture/ file and pin the paths if stories go missing
    for story in _walk(payload):
        if story.get("__typename") != "Story" or not story.get("post_id") or story.get("sponsored_data"):
            continue
        inner = list(_walk(story))
        text = " ".join(next((d["message"]["text"] for d in inner if isinstance(d.get("message"), dict)
                              and isinstance(d["message"].get("text"), str)), "").split())
        when = next((d["creation_time"] for d in inner if isinstance(d.get("creation_time"), int)), None)
        cat = word_category(text)
        if not (cat and when):
            continue
        url = f"https://www.facebook.com/{story['post_id']}"
        yield social_row("facebook", url, cat, ts(datetime.fromtimestamp(when, timezone.utc)), text, url)


CAPTURE_PARSERS = {"x.com": parse_x_capture, "twitter.com": parse_x_capture, "instagram.com": parse_instagram_capture,
                   "facebook.com": parse_facebook_capture}


def parse_capture(url, payload):
    """Posts in one captured reply, read by the parser for the site it came from (by its URL); [] for other sites."""
    host = urlparse(url).hostname or ""
    parse = next((p for h, p in CAPTURE_PARSERS.items() if host == h or host.endswith("." + h)), None)
    return dedup(parse(payload)) if parse else []
