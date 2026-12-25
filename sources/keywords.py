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
              "vote-buying": "politics.election", "vote buying": "politics.election",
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


# ---- what a headline must be to get on the map: bad news (24 Dec 2026). A crime, an accident, a hazard, unrest, an
# outbreak or wrongdoing in office. The feeds also carry sport, showbiz, business, good news and what the government does
# on an ordinary day (more than half of all stored headlines until then): those are dropped.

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
    r"three-pointers?|shooting (?:guard|stars?|percentage|spree|clinic|session|schedule|match|competition|to begin)|anime|manga|movies?|film ?fest\w*|filming|teleserye|box[- ]office|"
    r"(?:teaser|official|movie) trailer|concerts?|fan ?(?:meet\w*|sign\w*)|celebrit\w+|showbiz|artista|mag-?aartista|actress|aktres|beauty queen|pageant|red carpet|"
    r"rom-?com|sitcom|horoscope|skincare|video ?games?|promo code|lotto|jackpot)\b)")
# A real crime or death in the headline itself: kept whoever it happened to ("Ex-PBA player shot dead")
GRAVE = re.compile(r"\b(dead|dies|died|killed|slain|murder\w*|shot|gunm[ae]n|stabbed|arrest\w*|nabbed|jailed|rap(?:e|ed|ist)|sexual\w*|abuse\w*|"
                   r"kidnap\w*|abduct\w*|hazing|robb\w+|fires?|graft|corruption|plunder|estafa|scam\w*|drugs?|shabu|bomb\w*|stampede|patay|napatay|pinatay|"
                   r"nasawi|todas|arestado|huli|kulong|ginahasa|sugatan)\b", re.I)

# The serious words NEWS_WORDS does not search for (it is also the Google News query, so it stays short), by category.
# Read in this order after NEWS_WORDS; English, then Filipino and Cebuano.
SERIOUS = [(cat, re.compile(rf"\b(?:{words})\b", re.I)) for cat, words in (
    ("disaster.volcano", r"volcano|bulkan\w*|kanlaon|ashfall|eruptions?|phreatic"),
    ("disaster.earthquake", r"quakes?|phivolcs"),
    ("crime.sexual", r"rap(?:e[ds]?|ists?)|sexual(?:ly)?|molest\w*|child porn\w*|porn\w*|incest|ginahasa|panggagahasa|panghahalay|lugos"),
    ("crime.kidnapping", r"abduct\w*|hostages?|ransom|dinukot|kinidnap"),
    ("crime.homicide", r"shot dead|gunned down|slain|slay\w*|homicide|parricide|assassinat\w*|massacre|beheaded|beheading\w*|"
                       r"(?:police|cops?|gunm[ae]n|troops|soldiers|army|forces)\b.{0,20}\bkill(?:s|ed)?|hazing|extrajudicial|ejks?|"
                       r"fraternit\w+|Upsilon|death squad|tokhang|drug war|war on drugs|napatay|pagpatay|pumatay|todas|tinodas|gipatay|gipusil"),
    ("crime.drugs", r"shabu|marijuana|cocaine|ecstasy|illegal drugs?|drug (?:bust|den|suspects?|pushers?|raid|ring|lords?|haul|traffick\w*)|"
                    r"buy-?bust|pdea|smuggl\w*|contraband|drug cartels?|droga"),
    ("crime.robbery", r"robb\w+|rob|burglar\w*|thie(?:f|ves)|theft|stolen|heist|carnap\w*|holdup\w*|magnanakaw|nakaw\w*|tulis\w*|kawatan"),
    ("crime.corruption", r"graft|corrupt\w*|plunder\w*|bribe\w*|kickbacks?|malversation|anomal\w+|ghost projects?|estafa|scam\w*|"
                         r"fraud\w*|fund misuse|misus\w+|swindl\w*|money launder\w*|unexplained wealth|profiteer\w*|korapsyon|katiwalian|kurakot|suhol"),
    ("conflict.armed", r"insurgen\w*|militants?|terroris\w*|npa|abu sayyaf|maute|rebels?|ambush\w*|firefight|encounter with|rido|bakbakan|engkwentro"),
    ("crime.arrest", r"arrest\w*|nabbed|nab|apprehend\w*|detain\w*|detention|jail\w*|imprison\w*|inmates?|fugitives?|manhunt|wanted|"
                     r"in custody|convicted of|sentenced|warrants?|surrender\w*|arestado|inaresto|naaresto|timbog|nasakote|kulong|nakulong|dakip|nadakpan|nasikop|tiklo|kalaboso|nasabat|nasamsam|gidakop|dakop"),
    ("crime.violent", r"shot|shoot(?:s|er|ers|out)|gunshots?|gunfire|guns?|firearms?|stab(?:s|bed|bing|bings)?|hacked to|assault\w*|attack\w*|violence|violent|maul(?:s|ed|ing|ings)?|beaten|"
                      r"brawl|bully\w*|abus(?:e[ds]?|ive)|tortur\w*|death threats?|threatening|harass\w*|cruelty|VAWC|pamamaril|binaril|namaril|nirapido|niratrat|gidunggab|gikulata|saksak|sinaksak|"
                      r"tinaga|bugbog\w*|pananakit|pusil"),
    ("mobility.crash", r"collision|collided|hit-and-run|run over|capsiz\w*|crash(?:es|ed)?|overturn\w*|tumagilid|salpukan|nagsalpukan|sumalpok|na?bundol|mabundol|nabundol|nalatayan|naligsan|bumangga|nabangga|nasagasaan|disgrasya"),
    ("disaster.other", r"fires?|drought|storm surge|calamit\w+|disasters?|evacu\w+|nasunog|natupok|kalamidad|red tide|heat index"),
    ("health.disease", r"outbreak|epidemic|cholera|rabies|measles|hiv|tuberculosis|african swine fever|asf|bird flu|hfmd|food poisoning|poison\w*|nalason"),
    ("unrest.protest", r"rall(?:y|ies)|(?:labor|jeepney|hunger|general|workers.?) strikes?|on strike|walkout|picket\w*|demonstrations?|marched|welga|nagprotesta|nagrally"),
    # bad news of no one kind
    ("news.other", r"dead|deaths?|died|dies|kill(?:s|ed|ing|ings)?|fatal\w*|casualt\w+|injur\w+|wounded|hurt|missing|victims?|suspended over|dismissed from|rocket debris|drown\w*|suicide|"
                   r"tragedy|tragic|trapped|stranded|displaced|homeless|state of emergency|blackouts?|brownouts?|"
                   r"power outages?|pollution|spill|human rights|charged (?:with|over|for)|"
                   r"illegal\w*|suspects?|hack(?:ed|ers|ing)|espionage|spies|"
                   r"patay|nasawi|namatay|sugatan|nasugatan|nawawala|biktima|suspek|bangkay|natagpuang|tigok|dedbol|nahulog|natagak|kalaboso|"
                   r"patyon|namatyan|samaran|nalumos|nalunod"),
)]
# Words that report no bad event, taken out of the text before the search words are looked for: what is prevented, what
# did not happen, and figures of speech. Found by reading 6,175 stored headlines (24 Dec 2026); add a phrase here when
# good news gets in by a crisis word.
NOT_AN_EVENT = re.compile(
    r"\banti-(?!government|dredging|mining)[\w-]+(?: (?:laws?|bill|drive|campaign|award|advocates?|ordinance))?|\b[\w-]+-free\b|\b(?:zero|no|fewer|less) (?:major |reported )?"
    r"(?:crimes?|casualt\w+|injur\w+|deaths?|fatalit\w+|incidents?|untoward incidents?|tsunami\w*|damage|victims?)\b|"
    r"\b(?:fire|earthquake|quake|tsunami|flood|disaster|emergency|evacuation|rescue|landslide|typhoon|shooter)(?: (?:hose|water|and \w+))? "
    r"(?:drills?|simulation|trainings?|prevention|preparedness|readiness|resilien\w+|response (?:plan|training|team)|exercises?|exits?|stations?|trucks?|marshals?|"
    r"volunteers?|extinguishers?|safety|insurance|management|risk reduction|defense|warning system|centers?|kits?|hotlines?|fund)\b|"
    r"\b(?:scam|fraud|crime|drug abuse|violence|suicide|bullying|hiv|aids|dengue|rabies|disease|corruption)(?: and \w+)? (?:awareness|prevention|education|control|statistics)\b|"
    r"\b(?:personal|heart|panic|verbal|asthma) attacks?\b|\bunder (?:attack|fire)\b|\b(?:open|cease|holiday cease|cross)[- ]?fires?\b|\bfirecrackers? (?:ban|stalls?|sales?|zones?)\b|"
    r"\b(?:electoral|election|diplomatic|note verbale) protests?\b|\blandslide (?:win|victory|vote)\b|\bcrash course\b|"
    r"\btraffic (?:enforcers?|fines?|aides?|rules|codes?|management|lights?|signals?|plans?|schemes?|laws?|education|tickets?|apprehension)\b|"
    r"\b(?:jail|prison) (?:management|bureau|officers?|visitors?)\b|\bdeath penalty\b|\bpoison pill\b|\bflood of\b|\brall(?:y|ies|ied) (?:past|support|behind|from)\b|\bdrug war\b|\bwar on drugs\b|\b(?:passenger|air|web|internet|foot) traffic\b|\bwater cannon attack\b|\ballegedly\b|\b(?:dies|died|dead) at (?:age )?\d+|\b(?:not to|lodges?|lodged|files?|filed|fresh|UN|Philippine|Beijing.?s|China.?s) (?:UN )?protest\b|\bprotests China|\b(?:a|late|best|long|another) shot (?:at|falls)\b|\bshot of the (?:year|day|week)\b|\bno (?:active )?tropical cyclones?\b|\bcyclone (?:development )?unlikely\b|\bmurder capital\b|\bcauses? of death\b|\b(?:possible|potential|feared) [\w -]{0,25}(?:injuries|deaths|robber\w+|theft|attacks?)\b|\bhazing act\b|\bbudget (?:fight|battle)\b|"
    r"\bbakbakan (?:sa|ng) .{0,25}(?:budget|finals?|laro|liga)\b", re.I)
# A headline about help, plans, warnings, talk or things getting better: dropped, unless it also reports harm (HARM)
GOOD = re.compile(
    r"\b(inaugurat\w*|launch(?:es|ed)?|unveil\w*|partner(?:s|ed|ship)|inks?|MOU|MOA|turn(?:s|ed)? ?over|turnover|donat\w*|distribut\w*|gifts?|"
    r"award(?:s|ed|ee|ees)?|hails?|hailed|honou?r(?:s|ed)?|lauds?|lauded|commend\w*|recogni[sz]\w*|celebrat\w*|scholar\w*|trainings?|seminars?|summit|forum|"
    r"livelihood|benefits|aids?|assistance|assists?|ayuda|relief|housing|grants?|gives?|gets help|help(?:s|ing)?|"
    r"prepar\w+|preps?|readiness|ready|protect|installs?|deter|caravan|serves|palpitations|reminded|reminds|breaks? silence|clarif\w+|acquit\w*|dropped|prevent\w*|awareness|campaigns?|vaccinat\w*|screening|testing|strengthens?|boosts?|steps? up|ramps? up|intensif\w+|bolsters?|promotes?|"
    r"(?:rate|rates|incidence|cases|crimes?) (?:drops?|falls?|down|declin\w+|decreas\w+)|(?:drops?|falls?|down|declines?|decreases?) (?:by )?(?:nearly |over |almost )?\d[\d.]*(?:%| percent)|improves?|improved|eases?|peaceful|"
    r"cleared (?:of|in)|settles?|end(?:s|ed)? (?:bloody )?feuds?|deradicali[sz]ation|fresh start|former rebels?|ex-rebels?|released back|reunite\w*|"
    r"warn(?:s|ed|ing)? (?:vs\.?|against|the public|public|buyers|consumers|trekkers)|warn(?:s|ed)?\b.{0,30}\b(?:vs\.?|scams?|scammers)|tips|how to|"
    r"calls? for|call(?:s|ed)? on|urges?|urged|pushes|pushed|proposes?|proposed|seeks? to|eyes|bills?|ordinance|policy|budget|"
    r"imports?|prices?|market|stocks?|investors?|economy|"
    r"docu\w*|exhibit|screened|festival|book|lessons|remember\w*|"
    r"tulong|handog|namahagi|nagbigay|ipinamahagi|paalala|pinaalalahanan|babala vs)\b", re.I)
# Somebody was hurt, held, robbed or driven out: the words a summary needs, and that keep a headline GOOD would drop
HARM = re.compile(
    r"\b(dead|dies|died|kill(?:s|ed|ing|ings)|slain|slays?|murder(?:s|ed)?|massacred?|shot|shooting|stabb\w+|hack(?:s|ed) (?:to|by|\w+ )|wounded|injur(?:es|ed|ies)|hurts?|drown(?:s|ed)?|"
    r"nabbed|nab|arrest(?:s|ed)|apprehended|jailed|convicted|indicted|seized?|busted|rap(?:es|ed|ist)|molest\w*|abduct\w*|kidnap(?:s|ped)|robbed|stolen|"
    r"raze[sd]?|guts|gutted|ablaze|burn(?:s|ed|t)|fire (?:hits|breaks|kills|damages|leaves|destroys|displaces)|homeless|displace[sd]?|evacuate[sd]|flee(?:s|ing)?|"
    r"collid\w+|crash(?:es|ed)|rams|rammed|run over|capsize[sd]|sinks|sank|overturn\w*|derail\w*|collapse[sd]?|trapped|stranded|missing|"
    r"(?:hits|strikes|rocks|jolts|batters|lashes|submerge[sd]?|swept|flooded|inundated|destroy(?:s|ed)|damage[sd])|"
    r"outbreak|positive for|infected|patay|namatay|nasawi|napatay|pinatay|pinaslang|todas|tigok|sugatan|nasugatan|huli|nahuli|nadakip|arestado|naaresto|inaresto|timbog|"
    r"nasabat|nasamsam|binaril|sinaksak|tinaga|ginahasa|dinukot|hinoldap|ninakaw\w*|nasunog|natupok|nalunod|nawawala|nasagasaan|nabangga|bumangga|binaha|lumikas|"
    r"samdan|gipusil|gidunggab|gidakop|dakop|nalumos|namatyan)\b", re.I)
FLOOD_CONTROL = re.compile(r"\bflood[- ]control\b|\bflood (?:projects?|contracts?)\b", re.I)


# Court and party politics (the impeachment, the ICC trial): days of talk about old or alleged acts, at no one place
POLITICS_TALK = re.compile(r"\b(impeach\w*|ICC|senator-judges?|verdict|acquittal|Sara|FPRRD|VP|SALN|unexplained wealth)\b", re.I)
OLD_TRIAL = re.compile(r"\bICC\b|\bdrug[- ]war\b|\bcrimes against humanity\b|\bDuterte\b.{0,40}\btrial\b|\btrial\b.{0,40}\bDuterte\b", re.I)
# ... unless something happened today: a sentence, an arrest, someone hurt
RULING = re.compile(r"\b(convict(?:s|ed)|found guilty|find\w* .{0,40}guilty|sentenced|arrest(?:s|ed)|nabbed|killed|dead|hurt|wounded|shot|clash(?:es|ed)?|protest\w*|rall(?:y|ies)|pagsabog)\b", re.I)


def _bad_news(part):
    """The category of the first bad event a text reports, else None. Named-kind words first, then those of no one kind."""
    return word_category(part, NEWS_WORDS) or next((c for c, words in SERIOUS if words.search(part)), None)


def news_category(title, summary=""):
    """The category of a headline, or None when it is not bad news and stays off the map."""
    head = NOT_AN_EVENT.sub(" ", title)
    if SOFT.search(f"{title} {summary or ''}") and not GRAVE.search(head):
        return None
    if OLD_TRIAL.search(title) or (GOOD.search(title) and not HARM.search(head)) or (POLITICS_TALK.search(title) and not RULING.search(head)):
        return None
    for part in (head, f"{head} {NOT_AN_EVENT.sub(' ', (summary or '')[:250])}"):  # its first lines, when the headline does not say
        # one stray word in a summary is not a story: "hurt" in a bartender's profile
        if part is not head and (not HARM.search(part) or len({m.group().lower() for words in (_WORD_RE, HARM, *(w for _, w in SERIOUS))
                                                               for m in words.finditer(part)}) < 2):
            return None
        flood_control = FLOOD_CONTROL.search(part)  # the projects scandal, not a flood
        cat = _bad_news(FLOOD_CONTROL.sub(" ", part))
        if cat:
            return "crime.corruption" if flood_control else cat
    return None
