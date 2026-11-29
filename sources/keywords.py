"""Search words shared by the social and headline sources, and the matcher that maps text to a kind."""
import re

# Facebook and Instagram have no public post search: only pages and accounts you list are read. X needs a paid plan.
# Search word -> kind; the category is "social.<kind>" or "headline.<kind>". A post is placed by its own
# coordinates (a map link or location share), else by a city name in its text (GeoNames). Unplaced posts are dropped.
SOCIAL_WORDS = {
    "earthquake": "disaster", "wildfire": "disaster", "flood": "disaster",
    "hurricane": "disaster", "typhoon": "disaster", "tornado": "disaster",
    "protest": "unrest", "riot": "unrest", "airstrike": "unrest",
    "shooting": "crime", "stabbing": "crime", "bombing": "crime",
}


# headlines are filtered locally, so they can afford a longer list than the per-word social searches
NEWS_WORDS = {**SOCIAL_WORDS, "tsunami": "disaster", "landslide": "disaster", "cyclone": "disaster", "eruption": "disaster",
              "blaze": "disaster", "clashes": "unrest", "demonstrators": "unrest", "shelling": "unrest",
              "gunman": "crime", "murder": "crime", "kidnap": "crime", "explosion": "crime", "robbery": "crime"}


_WORD_RE = re.compile("|".join(rf"\b({re.escape(w)})" for w in NEWS_WORDS), re.I)  # \b: "riot" must not match "patriot"


def word_kind(text, words=SOCIAL_WORDS):
    """'disaster' / 'unrest' / 'crime' for the first search word in the text, else None."""
    return next((words[w] for m in _WORD_RE.finditer(text) if (w := m.group(m.lastindex).lower()) in words), None)
