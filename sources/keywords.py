"""Search words shared by the social and headline sources, and the matcher that maps text to a category."""
import re

# Facebook and Instagram have no public post search: only pages and accounts you list are read. X needs a paid plan.
# Search word -> category. Headlines and posts are filed under the same topics and subtypes as official reports;
# how much to trust them (headline, social post) is their evidence level, which comes from the source.
# A post is placed by its own coordinates (a map link or location share), else by a city name in its text (GeoNames).
# Unplaced posts are dropped.
SOCIAL_WORDS = {
    "earthquake": "disaster.earthquake", "wildfire": "disaster.wildfire", "flood": "disaster.flood",
    "hurricane": "disaster.storm", "typhoon": "disaster.storm", "tornado": "disaster.storm",
    "protest": "unrest.protest", "riot": "unrest.riot", "airstrike": "conflict.armed",
    "shooting": "crime.violent", "stabbing": "crime.violent", "bombing": "conflict.bombing",
}


# headlines are filtered locally, so they can afford a longer list than the per-word social searches
NEWS_WORDS = {**SOCIAL_WORDS, "tsunami": "disaster.other", "landslide": "disaster.other", "cyclone": "disaster.storm",
              "eruption": "disaster.volcano", "blaze": "disaster.other", "clashes": "conflict.armed",
              "demonstrators": "unrest.protest", "shelling": "conflict.armed", "gunman": "crime.violent",
              "murder": "crime.homicide", "kidnap": "crime.kidnapping", "explosion": "conflict.bombing",
              "robbery": "crime.robbery"}


_WORD_RE = re.compile("|".join(rf"\b({re.escape(w)})" for w in NEWS_WORDS), re.I)  # \b: "riot" must not match "patriot"


def word_category(text, words=SOCIAL_WORDS):
    """The category of the first search word in the text ('disaster.flood', 'unrest.protest'...), else None."""
    return next((words[w] for m in _WORD_RE.finditer(text) if (w := m.group(m.lastindex).lower()) in words), None)
