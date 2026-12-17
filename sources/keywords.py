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
    "dengue": "health.disease",
    # Filipino and Cebuano: one word each, as each is also a Mastodon hashtag and a Bluesky search
    "lindol": "disaster.earthquake", "linog": "disaster.earthquake", "baha": "disaster.flood", "bagyo": "disaster.storm",
    "sunog": "disaster.other", "trapik": "mobility.traffic",
}


# headlines are filtered locally, so they can afford a longer list than the per-word social searches
NEWS_WORDS = {**SOCIAL_WORDS, "tsunami": "disaster.other", "landslide": "disaster.other", "cyclone": "disaster.storm",
              "eruption": "disaster.volcano", "blaze": "disaster.other", "clashes": "conflict.armed",
              "demonstrators": "unrest.protest", "shelling": "conflict.armed", "gunman": "crime.violent",
              "murder": "crime.homicide", "kidnap": "crime.kidnapping", "trafficking": "crime.kidnapping",
              "explosion": "conflict.bombing", "robbery": "crime.robbery",
              "outbreak": "health.disease", "cholera": "health.disease", "measles": "health.disease",
              "leptospirosis": "health.disease", "mpox": "health.disease", "polio": "health.disease",
              "election": "politics.election", "comelec": "politics.election", "vote-buying": "politics.election",
              "vote buying": "politics.election", "ballot": "politics.election",
              "traffic": "mobility.traffic", "road closure": "mobility.traffic", "vehicular": "mobility.crash",
              "road crash": "mobility.crash", "transport strike": "mobility.strike",
              # Filipino and Cebuano
              "binaha": "disaster.flood", "pagbaha": "disaster.flood", "pagguho": "disaster.other",
              "kilos-protesta": "unrest.protest", "pinatay": "crime.homicide", "barilan": "crime.violent",
              "holdap": "crime.robbery", "dinukot": "crime.kidnapping", "tigdas": "health.disease",
              "aksidente": "mobility.crash", "banggaan": "mobility.crash", "tigil-pasada": "mobility.strike"}

# Matched as whole words only: everything else also matches longer forms ("flood" -> "flooding"), but "baha" must not
# match "bahay" (house) and "traffic" must not match "trafficking".
WHOLE_WORDS = {"baha", "traffic"}
# Matched with longer forms, except these endings: "protesters", but not "Protestant"
NOT_ENDING = {"protest": "ant"}

# \b before: "riot" must not match "patriot"
_WORD_RE = re.compile("|".join(rf"\b({re.escape(w)})" + (r"\b" if w in WHOLE_WORDS else f"(?!{NOT_ENDING[w]})" if w in NOT_ENDING else "")
                               for w in NEWS_WORDS), re.I)


def word_category(text, words=SOCIAL_WORDS):
    """The category of the first search word in the text ('disaster.flood', 'unrest.protest'...), else None."""
    return next((words[w] for m in _WORD_RE.finditer(text) if (w := m.group(m.lastindex).lower()) in words), None)


# ---- what a headline must be to get on the map: serious news (17 Dec 2026). A crime, an accident, a hazard, unrest,
# or what the government does. The feeds also carry sport, showbiz, lifestyle and business: those are dropped.

# Sport and showbiz. They borrow crisis words ("Curry on a shooting spree", "Riot Games"), so they are dropped first,
# unless the headline itself reports a real crime or death (GRAVE). Only words serious news does not use: "champions",
# "marathon" and "laptops" are also what a senator, a hearing and the DepEd do.
SOFT = re.compile(
    r"\b(NBA|WNBA|PBA|UAAP|NCAA|PVL|V-League|MPBL|NFL|NHL|MLB|UFC|FIFA|FIBA|WTA|PGA|Gilas|Lakers|Celtics|Cavaliers|Cavs|Nuggets|"
    r"Knicks|Raptors|Timberwolves|Mavericks|Mavs|Clippers|76ers|Sixers|Pistons|Pacers|Grizzlies|Pelicans|Trail Blazers|Golden State|Ginebra|"
    r"NLEX Road Warriors|Meralco Bolts|Beermen|Batang Pinoy|Palarong Pambansa|SEA Games|Asian Games|Doncic|LeBron|Steph(?:en)? Curry|Austin Reaves|"
    r"Premier League|La Liga|Champions League|World Cup|PBB|Pinoy Big Brother|Miss Universe|Miss Grand|Binibining|K-?[Pp]op|BTS|BLACKPINK|NCT|"
    r"MMFF|Netflix|HBO|Disney|Marvel|Harry Potter|Avengers|Grammys?|Emmys?|Oscars?|Golden Globes?|PlayStation|Xbox|Nintendo|"
    r"Valorant|League of Legends|Mobile Legends|Riot Games|Grand Theft Auto|PSEi|Vivamax|NASA)\b"
    # team names that are also plain words, only beside a result
    r"|\b(?:Spurs|Rockets|Bucks|Hawks|Hornets|Heat|Magic|Suns|Nets|Jazz|Bulls|Thunder|Kings|Warriors)\b.{0,40}\b(?:beat|vs\.?|win|loss|rally|over|past|rout|edge|stun)\b"
    r"|(?i:\b(basketball|volleyball|football|baseball|softball|badminton|boxing|billiards?|golfers?|tennis|futsal|esports?|"
    r"triathlon|fun run|playoffs?|semi-?finals?|quarter-?finals?|final four|box scores?|governors.? cup|big game|"
    r"gold medal\w*|silver medal\w*|bronze medal\w*|championships?|kampeon|head coach|triple-double|career-high|"
    r"three-pointers?|shooting (?:guard|stars?|percentage|spree|clinic)|anime|manga|movies?|film ?fest\w*|filming|teleserye|box[- ]office|"
    r"(?:teaser|official|movie) trailer|concerts?|fan ?(?:meet\w*|sign\w*)|celebrit\w+|showbiz|artista|mag-?aartista|actress|aktres|beauty queen|pageant|red carpet|"
    r"rom-?com|sitcom|horoscope|skincare|video ?games?|promo code|lotto|jackpot)\b)")
# A real crime or death in the headline itself: kept whoever it happened to ("Ex-PBA player shot dead")
GRAVE = re.compile(r"\b(dead|dies|died|killed|slain|murder\w*|shot|gunm[ae]n|stabbed|arrest\w*|nabbed|jailed|rap(?:e|ed|ist)|sexual\w*|abuse\w*|"
                   r"kidnap\w*|abduct\w*|hazing|robb\w+|fires?|bicam|graft|corruption|plunder|estafa|scam\w*|drugs?|shabu|bomb\w*|stampede|patay|napatay|pinatay|"
                   r"nasawi|todas|arestado|huli|kulong|ginahasa|sugatan|impeach\w*)\b", re.I)

# The serious words NEWS_WORDS does not search for (it is also the Google News query, so it stays short), by category.
# Read in this order after NEWS_WORDS; English, then Filipino and Cebuano.
SERIOUS = [(cat, re.compile(rf"\b(?:{words})\b", re.I)) for cat, words in (
    ("disaster.volcano", r"volcano|bulkan\w*|kanlaon|mayon|ashfall|erupt\w*|phreatic"),
    ("disaster.earthquake", r"quakes?|phivolcs"),
    ("crime.sexual", r"rap(?:e[ds]?|ists?)|sexual(?:ly)?|molest\w*|child porn\w*|porn\w*|incest|ginahasa|panggagahasa|panghahalay|lugos"),
    ("crime.kidnapping", r"abduct\w*|hostages?|ransom|dinukot|kinidnap"),
    ("crime.homicide", r"shot dead|gunned down|slain|slay\w*|homicide|parricide|assassinat\w*|massacre|beheaded|beheading\w*|"
                       r"(?:police|cops?|gunm[ae]n|troops|soldiers|army|forces)\b.{0,20}\bkill(?:s|ed)?|hazing|extrajudicial|ejks?|"
                       r"fraternit\w+|Upsilon|death squad|tokhang|drug war|war on drugs|napatay|pagpatay|pumatay|todas|gipatay|gipusil"),
    ("crime.drugs", r"shabu|marijuana|cocaine|ecstasy|illegal drugs?|drug (?:bust|den|suspects?|pushers?|raid|ring|lords?|haul|traffick\w*)|"
                    r"buy-?bust|pdea|smuggl\w*|contraband|drug cartels?|droga"),
    ("crime.robbery", r"robb\w+|rob|burglar\w*|thie(?:f|ves)|theft|stolen|heist|carnap\w*|holdup\w*|magnanakaw|nakaw\w*|tulis\w*|kawatan"),
    ("crime.corruption", r"graft|corrupt\w*|plunder\w*|bribe\w*|kickbacks?|malversation|anomal\w+|ghost projects?|estafa|scam\w*|"
                         r"fraud\w*|fund misuse|misus\w+|swindl\w*|money launder\w*|unexplained wealth|profiteer\w*|korapsyon|katiwalian|kurakot|suhol"),
    ("conflict.armed", r"insurgen\w*|militants?|terroris\w*|npa|abu sayyaf|maute|rebels?|ambush\w*|firefight|encounter with|rido|bakbakan|engkwentro"),
    ("crime.arrest", r"arrest\w*|nabbed|nab|apprehend\w*|detain\w*|detention|jail\w*|imprison\w*|inmates?|fugitives?|manhunt|wanted|"
                     r"in custody|convicted of|sentenced|warrants?|surrender\w*|arestado|inaresto|naaresto|timbog|nasakote|kulong|nakulong|dakip|nadakpan|nasikop"),
    ("crime.violent", r"shot|shoot(?:s|er|ers|out)|gunshots?|gunfire|guns?|firearms?|stab\w*|hacked to|assault\w*|attack\w*|violence|violent|maul\w*|beaten|"
                      r"brawl|bully\w*|abus(?:e[ds]?|ive)|tortur\w*|threat(?:s|en\w*)?|harass\w*|cruelty|VAWC|pamamaril|binaril|namaril|saksak|sinaksak|"
                      r"tinaga|bugbog\w*|pananakit|pusil"),
    ("mobility.crash", r"collision|collided|hit-and-run|run over|capsiz\w*|crash(?:es|ed)?|overturn\w*|tumagilid|salpukan|bumangga|nabangga|nasagasaan|disgrasya"),
    ("disaster.other", r"fires?|el ni[ñn]o|la ni[ñn]a|drought|storm surge|calamit\w+|disasters?|evacu\w+|nasunog|kalamidad|red tide|heat index"),
    ("health.disease", r"outbreak|epidemic|cholera|rabies|measles|hiv|tuberculosis|african swine fever|asf|bird flu|food poisoning|poison\w*|nalason"),
    ("unrest.protest", r"rall(?:y|ies)|(?:labor|jeepney|hunger|general|workers.?) strikes?|on strike|walkout|picket\w*|demonstrations?|marched|welga|nagprotesta|nagrally"),
    # bad news of no one kind
    ("news.other", r"dead|deaths?|died|dies|kill(?:s|ed|ing|ings)?|fatal\w*|casualt\w+|injur\w+|wounded|hurt|fears for|woes|missing|victims?|suspended|disqualified|rocket (?:launch|debris)|drown\w*|suicide|"
                   r"tragedy|tragic|rescued|rescues|trapped|stranded|displaced|emergency|crisis|shortage|hunger|poverty|layoffs?|blackouts?|brownouts?|"
                   r"power outages?|pollution|spill|human rights|probe[ds]?|investigat\w*|lawsuits?|sued|complaints? (?:against|vs\.?|filed)|charge[ds]|accus\w+|alleged\w*|"
                   r"illegal\w*|crimes?|criminal\w*|suspects?|hack(?:ed|ers|ing)|espionage|spy|spies|trial|affidavits?|verdict|guilty|convict\w*|"
                   r"patay|nasawi|namatay|sugatan|nasugatan|nawawala|biktima|krimen|suspek|kaso|reklamo|imbestiga\w*|"
                   r"patyon|namatyan|samaran|nalumos|nalunod"),
)]
# What the government does, says or is asked. Names and acronyms as written; plain words in any case.
GOVERNMENT = re.compile(
    r"\b(?:Philippines|PH|Manila)\b.{0,40}\b(?:deal|pact|treaty|ties|agreement)\b|"  # diplomacy
    r"\b(Marcos|PBBM|Duterte|FPRRD|VP|Vice President|Pangulo|President|Malaca[ñn]ang|Malaka[ñn]ang|Palace|Senate|Senado|Senators?|Sen\.|"
    r"(?<!White )(?<!Open )House|Kamara|Congress\w*|Kongreso|Rep\.|Speaker|Ombudsman|Sandiganbayan|"
    r"Supreme Court|SC|Court of Appeals|Commission on Appointments|ICC|Cabinet|Comelec|PNP|PRO-?\d+|AFP|NBI|NDRRMC|PAGASA|Pagasa|Phivolcs|DOH|"
    r"DPWH|DILG|DepEd|CHED|DSWD|DOLE|DOTr|DTI|DOJ|DND|DFA|DENR|DMW|DBM|DOF|DOE|DICT|DOST|DAR|NEDA|DEPDev|BSP|BIR|BOC|LTO|LTFRB|MMDA|NCRPO|BFP|BFAR|"
    r"BJMP|PCG|Coast Guard|COA|ERC|NTF-E[Ll][Cc][Aa][Cc]|NTC|TESDA|NFA|NIA|OWWA|DA|City Hall|LGUs?|First Lady|PMA|PAF|PhilHealth|SSS|GSIS|PCSO|PAGCOR|Pagcor|MILF|BARMM|Bangsamoro|Navy|Army|"
    r"Capitol|Kapitolyo|Constitution|Cha-?cha|West Philippine Sea|WPS|South China Sea|Malampaya|JTF)\b"
    r"|(?i:\b(government|gov.?t|gobyerno|pamahalaan|kagamhanan|governor|gov\.|mayor|alkalde|councilors?|sanggunian|"
    r"city council|provincial board|barangay (?:captain|chairman|officials?)|congress(?:man|woman)|solons?|lawmakers?|mambabatas|"
    r"secretary|ambassador|embassy|diplomat\w*|police|pulis\w*|military|troops|soldiers|sundalo|prosecut\w+|"
    r"impeach\w*|legislat\w+|ordinance|executive order|bicam|taxes|tariffs?|martial law|state of calamity|curfew|(?:20\d\d|national) budget|budget (?:bill|vote|cuts?|talks|insertions?|deliberations?|hearings?)|minimum wage|wage (?:hike|order)|"
    r"checkpoints?|insertions?|pork barrel|public funds|partylist|party-list|politic\w+)\b)")


FLOOD_CONTROL = re.compile(r"\bflood[- ]control\b", re.I)


def news_category(title, summary=""):
    """The category of a headline, or None when it is not serious news and stays off the map."""
    text = f"{title} {summary or ''}"
    if SOFT.search(text) and not GRAVE.search(title):
        return None
    for part in (title, text):  # the headline says what the story is; the summary only when the headline does not
        # one stray word in a summary is not a story: "hurt" in a bartender's profile
        if part is text and len({m.group().lower() for words in (_WORD_RE, GOVERNMENT, *(w for _, w in SERIOUS))
                                 for m in words.finditer(text)}) < 2:
            return None
        if FLOOD_CONTROL.search(part):  # the projects scandal, not a flood
            return "crime.corruption"
        cat = word_category(part, NEWS_WORDS) or next((c for c, words in SERIOUS[:-1] if words.search(part)), None)
        cat = cat or ("politics.government" if GOVERNMENT.search(part) else SERIOUS[-1][0] if SERIOUS[-1][1].search(part) else None)
        if cat:
            return cat
    return None
