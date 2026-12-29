"""What a posting says without a field for it: language, level, work model, employment type, years asked for,
job category, and Israeli city and region. Rule-based (English and Hebrew); nothing here calls an LLM."""
from __future__ import annotations

import re

from tools.titles import comparable

SENIORITY = ("student", "junior", "mid", "senior", "lead", "executive")
WORK_MODELS = ("remote", "hybrid", "onsite")
EMPLOYMENT = ("full_time", "part_time", "contract", "temporary", "internship")


_HEB_CHAR = re.compile(r"[֐-׿]")
_LATIN_CHAR = re.compile(r"[A-Za-z]")


def detect_language(text: str) -> str:
    """'he' when at least 30% of the letters are Hebrew (Hebrew postings are full of English tech terms)."""
    heb, lat = len(_HEB_CHAR.findall(text)), len(_LATIN_CHAR.findall(text))
    return "he" if heb and heb >= 0.3 * (heb + lat) else "en"


def _rx(*alts: str) -> re.Pattern:
    """Whole-word alternatives; Hebrew words may take a one-letter prefix (ו, ה, ב, ל, מ, ש, כ)."""
    parts = []
    for a in alts:
        if _HEB_CHAR.search(a):
            parts.append(rf"(?<![֐-׿])[והבלמשכ]?{a}(?![֐-׿])")
        else:
            parts.append(rf"(?<![\w]){a}(?![\w])")
    return re.compile("|".join(parts), re.I)


_SENIORITY_RX = [  # checked in this order against the title
    ("executive", _rx(r"head of", r"director", r"vp", r"vice president", r"chief", r"cto", r"ceo", r"cio",
                      r"סמנכ\"?״?ל")),
    ("student", _rx(r"student", r"intern", r"internship", r"סטודנט(?:/ית|ית)?", r"מתמחה")),
    ("junior", _rx(r"junior", r"jr\.?", r"entry[ -]level", r"graduate", r"ג['׳]וניור", r"מתחיל(?:/ה|ים)?",
                   r"ללא ניסיון")),
    ("lead", _rx(r"lead", r"team leader", r"tech lead", r"staff", r"principal", r"architect", r"engineering manager",
                 r"r&d manager", r"development manager", r"group manager", r"ראש צוות", r"ראש קבוצה",
                 r"ארכיטקט(?:/ית)?")),
    ("senior", _rx(r"senior", r"sr\.?", r"experienced", r"בכיר(?:/ה|ה)?", r"מנוסה")),
]
# Level words: a role's titles match without them, since the level is a filter of its own.
LEVEL_WORDS_RX = re.compile("|".join(rx.pattern for level, rx in _SENIORITY_RX
                                     if level in ("student", "junior", "senior")), re.I)
_REMOTE_RX = _rx(r"remote", r"fully remote", r"work from home", r"wfh", r"מהבית", r"עבודה מרחוק", r"מרחוק")
_HYBRID_RX = _rx(r"hybrid", r"היברידי(?:ת)?", r"משולב(?:ת)?")
_ONSITE_RX = _rx(r"on[- ]?site", r"in[- ]office", r"מהמשרד")
_EMPLOYMENT_RX = [
    ("internship", _rx(r"internship", r"intern")),
    ("part_time", _rx(r"part[- ]time", r"משרה חלקית", r"חלקית")),
    ("contract", _rx(r"freelance", r"contract", r"contractor", r"פרילנס", r"פרילנסר", r"קבלן")),
    ("temporary", _rx(r"temporary", r"temp", r"זמני(?:ת)?", r"פרויקטלי(?:ת)?")),
    ("full_time", _rx(r"full[- ]time", r"משרה מלאה")),
]
# "3+ years", "0-2 yrs", "8 to 12 years", "1-3 שנות" (the lower bound); not "21 years old", "7 years ago", "100", "1.5"
# or "1 year of studies remaining"
_YEARS_RX = re.compile(
    r"(?<!\d)(?<!\d\.)(?<!לפני )(?<!לפני כ)(?<!לפני כ-)(\d{1,2})\s*(?:\+|(?:-|–|—|to|עד)\s*\d{1,2})?\s*(?:\+\s*)?"
    r"(?:(?:overall\s+)?(?:years?|yrs?)\b(?!\s+(?:old|ago|(?:\w+\s+){0,2}(?:remaining|studies|graduation)))"
    r"|שנ(?:ות|ים))", re.I)
NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "twelve": 12, "fifteen": 15, "twenty": 20,
    "שתי": 2, "שלוש": 3, "ארבע": 4, "חמש": 5, "שש": 6, "שבע": 7, "שמונה": 8, "תשע": 9, "עשר": 10,
}
_NUMBER_WORD = "|".join(sorted(NUMBER_WORDS, key=len, reverse=True))
_WORD_YEARS_RX = re.compile(  # the number of "five years", "five (5) years", "seven to ten years", "כחמש שנים"
    rf"(?<![\w-])[ומכלב]?({_NUMBER_WORD})(?:\s*\(\d{{1,2}}\))?(?:\s+or\s+more)?"
    rf"(?=(?:\s*(?:-|–|—|to|עד)\s*(?:{_NUMBER_WORD}))?\s+(?:overall\s+)?(?:years?|yrs?|שנים|שנות)(?!\w))", re.I)
_ASKS_RX = re.compile(r"experience|at least|minimum|or more|ניסיון|נסיון|לפחות|ומעלה", re.I)


def detect_seniority(title: str) -> str:
    """The level a title states ('' when it states none)."""
    for level, rx in _SENIORITY_RX:
        if rx.search(title):
            return level
    return ""


def level_from_years(years: int | None) -> str:
    """A level for a title that states none, from the years the posting asks for."""
    if years is None:
        return ""
    return "junior" if years <= 2 else "mid" if years <= 4 else "senior"


_ARCHITECT_RX = _rx(r"architect", r"ארכיטקט(?:/ית)?")


def detect_level(title: str, years: int | None) -> str:
    """The level the title states, else one from the most years asked for. "Architect" counts as a lead unless the
    posting asks for 0 years ("0-2 years") and the title states no other level."""
    level = detect_seniority(title)
    if years == 0 and level and not detect_seniority(_ARCHITECT_RX.sub("", title)):
        level = ""
    return level or level_from_years(years)


def detect_work_model(text: str) -> str:
    if _HYBRID_RX.search(text):
        return "hybrid"
    if _REMOTE_RX.search(text):
        return "remote"
    if _ONSITE_RX.search(text):
        return "onsite"
    return ""


def detect_employment(text: str) -> str:
    for kind, rx in _EMPLOYMENT_RX:
        if rx.search(text):
            return kind
    return ""


_YEARS_HE_WORDS = [(re.compile(r"(?<![֐-׿])[ו]?שנתיים(?![֐-׿])"), 2),
                   (re.compile(r"ניסיון של שנה(?![֐-׿])|(?<![֐-׿])שנת ניסיון"), 1)]


MAX_YEARS = 20  # no posting asks for more; larger numbers are company age ("builds on 25 years of experience")


def _words_to_digits(text: str) -> str:
    """The text with "five years" as "5 years", where it asks for experience: years in words are as often about the
    company ("four years in a row")."""
    def digits(m: re.Match) -> str:
        asks = _ASKS_RX.search(text, max(0, m.start() - 30), m.end() + 50)
        return str(NUMBER_WORDS[m[1].lower()]) if asks else m[0]
    return _WORD_YEARS_RX.sub(digits, text)


def detect_years(text: str) -> list[int]:
    """Every 'N years' requirement the posting names, in digits or words ("5+ years in Java, two years in Go": 5, 2)."""
    found = [int(n) for n in _YEARS_RX.findall(_words_to_digits(text))]
    found += [n for rx, n in _YEARS_HE_WORDS if rx.search(text)]
    return [n for n in found if n <= MAX_YEARS]


def detect_min_years(text: str) -> int | None:
    """The smallest 'N years' requirement the posting names (None when it names none)."""
    return min(detect_years(text), default=None)


# ---------------------------------------------------------------- category (from the title)
JOB_CATEGORIES = ("Software Development", "Testing & QA", "DevOps & Infrastructure", "Data & AI", "Security",
                  "Hardware & Embedded", "IT & Support", "Design", "Product", "Customer Success",
                  "Sales & Marketing", "Finance", "HR & Recruiting", "Operations & Logistics", "Legal", "Other")
_CATEGORY_RX = [  # first match wins, so specific families come before "Software Development"
    ("Testing & QA", _rx(r"qa", r"quality (?:assurance|engineer|control)", r"sdet", r"test(?:er|ing)?",
                         r"automation (?:engineer|developer)",
                         r"בודק(?:/ת|ת)?", r"בדיקות", r"אוטומציה")),
    ("IT & Support", _rx(r"(?-i:IT)", r"help ?desk", r"support", r"technical support", r"tech support",
                         r"support engineer",
                         r"support specialist", r"application support", r"production support", r"desktop support",
                         r"system administrator", r"sysadmin", r"data center", r"noc", r"(?:it|computer|desktop) "
                         r"technician", r"תמיכה", r"הלפדסק", r"טכנאי(?:/ת)? מחשבים", r"מנהל(?:/ת)? (?:רשת|מערכות)")),
    ("Security", _rx(r"security", r"cyber", r"appsec", r"soc", r"penetration", r"pen ?test(?:er|ing)?", r"red team",
                     r"סייבר", r"אבטחת מידע")),
    ("DevOps & Infrastructure", _rx(r"devops", r"devsecops", r"mlops", r"sre", r"site reliability",
                                    r"platform engineer",
                                    r"infrastructure", r"cloud (?:engineer|architect)", r"network engineer",
                                    r"תשתיות", r"דבאופס")),
    ("Data & AI", _rx(r"data (?:scientist|engineer|analyst|science)", r"analytics", r"bi", r"business intelligence",
                      r"machine learning", r"ml(?: engineer)?", r"ai (?:engineer|researcher|developer)",
                      r"deep learning", r"computer vision", r"nlp", r"algorithms?", r"דאטה", r"נתונים",
                      r"אנליסט(?:/ית)?", r"אלגוריתמ(?:ים|יקה)?")),
    ("Hardware & Embedded", _rx(r"embedded", r"firmware", r"hardware", r"fpga", r"asic", r"vlsi", r"rtl",
                                r"verification engineer", r"electronics?", r"electrical engineer", r"rf", r"analog",
                                r"pcb", r"board design", r"אלקטרוניקה", r"חומרה", r"קושחה", r"משובצ(?:ות|ת)")),
    ("Design", _rx(r"designer", r"ux", r"ui ?/ ?ux", r"graphic", r"מעצב(?:/ת|ת)?", r"עיצוב")),
    ("Product", _rx(r"product (?:manager|owner|lead|director)", r"head of product", r"מנהל(?:/ת)? מוצר")),
    ("Customer Success", _rx(r"customer success", r"account manager", r"onboarding", r"הצלחת לקוח(?:ות)?")),
    ("Sales & Marketing", _rx(r"sales", r"account executive", r"business development", r"bdr", r"sdr", r"marketing",
                              r"growth", r"seo", r"ppc", r"מכירות", r"שיווק")),
    ("Finance", _rx(r"accountant", r"bookkeeper", r"controller", r"finance", r"financial", r"payroll", r"cfo",
                    r"treasury", r"חשב(?:/ת|ת)?", r"הנהלת חשבונות", r"כספים", r"רואה חשבון", r"שכר")),
    ("HR & Recruiting", _rx(r"recruiter", r"recruitment", r"talent", r"hr", r"human resources", r"people partner",
                            r"people operations", r"גיוס", r"משאבי אנוש", r"מגייס(?:/ת|ת)?")),
    ("Operations & Logistics", _rx(r"logistics", r"procurement", r"purchasing", r"buyer", r"supply chain",
                                   r"operations", r"warehouse", r"sourcing", r"רכש", r"לוגיסטיקה", r"תפעול",
                                   r"מחסן")),
    ("Legal", _rx(r"legal", r"counsel", r"lawyer", r"attorney", r"paralegal", r"עורך דין", r"עו\"?״?ד",
                  r"משפטי(?:/ת|ת)?")),
    ("Software Development", _rx(r"software", r"developer", r"programmer", r"full ?-?stack", r"back ?-?end",
                                 r"front ?-?end", r"web", r"mobile", r"android", r"ios", r"react", r"angular",
                                 r"node(?:\.js)?", r"python", r"java", r"\.net", r"c#", r"golang", r"מפתח(?:/ת|ת)?",
                                 r"מתכנת(?:/ת|ת)?", r"פיתוח", r"מהנדס(?:/ת)? תוכנה", r"פולסטאק")),
]


def detect_category(title: str) -> str:
    for name, rx in _CATEGORY_RX:
        if rx.search(title):
            return name
    return "Other"


# ---------------------------------------------------------------- region and city (Israel)
REGIONS = ("Gush Dan", "Center", "Sharon", "Shfela", "Jerusalem", "Haifa", "North", "South")
REGION_ALIASES = {
    "Gush Dan": ["gush dan", "גוש דן", "tel aviv district", "מחוז תל אביב"],
    "Center": ["center district", "central district", "center", "central", "מרכז", "המרכז", "מחוז המרכז"],
    "Sharon": ["sharon", "השרון", "שרון"],
    "Shfela": ["shfela", "shephelah", "השפלה", "שפלה"],
    "Jerusalem": ["jerusalem district", "מחוז ירושלים"],
    "Haifa": ["haifa district", "מחוז חיפה"],
    "North": ["north district", "northern district", "north", "צפון", "הצפון", "מחוז הצפון"],
    "South": ["south district", "southern district", "south", "דרום", "הדרום", "מחוז הדרום"],
}
# city -> (region, spellings). The first city named in a location wins.
CITIES = {
    "Tel Aviv": ("Gush Dan", ["tel aviv", "tel aviv yafo", "tel aviv jaffa", "tlv", "jaffa", "תל אביב", "יפו"]),
    "Ramat Gan": ("Gush Dan", ["ramat gan", "רמת גן"]),
    "Givatayim": ("Gush Dan", ["givatayim", "givataim", "גבעתיים"]),
    "Bnei Brak": ("Gush Dan", ["bnei brak", "bney brak", "בני ברק"]),
    "Holon": ("Gush Dan", ["holon", "חולון"]),
    "Bat Yam": ("Gush Dan", ["bat yam", "בת ים"]),
    "Or Yehuda": ("Gush Dan", ["or yehuda", "אור יהודה"]),
    "Kiryat Ono": ("Gush Dan", ["kiryat ono", "qiryat ono", "קריית אונו", "קרית אונו"]),
    "Yehud": ("Gush Dan", ["yehud", "יהוד"]),
    "Airport City": ("Gush Dan", ["airport city", "איירפורט סיטי"]),
    "Petah Tikva": ("Center", ["petah tikva", "petach tikva", "petah tiqwa", "petach tikwa", "פתח תקווה", "פתח תקוה"]),
    "Rishon LeZion": ("Center", ["rishon lezion", "rishon le zion", "rishon letzion", "ראשון לציון"]),
    "Rosh HaAyin": ("Center", ["rosh haayin", "rosh ha ayin", "ראש העין"]),
    "Modiin": ("Center", ["modiin", "modi in", "מודיעין"]),
    "Lod": ("Center", ["lod", "לוד"]),
    "Ramla": ("Center", ["ramla", "רמלה"]),
    "Shoham": ("Center", ["shoham", "שוהם"]),
    "Herzliya": ("Sharon", ["herzliya", "herzlia", "hertzliya", "הרצליה"]),
    "Raanana": ("Sharon", ["raanana", "ra anana", "רעננה"]),
    "Kfar Saba": ("Sharon", ["kfar saba", "kefar sava", "כפר סבא"]),
    "Hod HaSharon": ("Sharon", ["hod hasharon", "hod ha sharon", "הוד השרון"]),
    "Ramat HaSharon": ("Sharon", ["ramat hasharon", "ramat ha sharon", "רמת השרון"]),
    "Netanya": ("Sharon", ["netanya", "נתניה"]),
    "Even Yehuda": ("Sharon", ["even yehuda", "אבן יהודה"]),
    "Rehovot": ("Shfela", ["rehovot", "rechovot", "רחובות"]),
    "Ness Ziona": ("Shfela", ["ness ziona", "nes ziona", "נס ציונה"]),
    "Yavne": ("Shfela", ["yavne", "yavneh", "יבנה"]),
    "Gedera": ("Shfela", ["gedera", "גדרה"]),
    "Jerusalem": ("Jerusalem", ["jerusalem", "ירושלים"]),
    "Beit Shemesh": ("Jerusalem", ["beit shemesh", "בית שמש"]),
    "Mevaseret Zion": ("Jerusalem", ["mevaseret", "מבשרת"]),
    "Haifa": ("Haifa", ["haifa", "חיפה"]),
    "Kiryat Ata": ("Haifa", ["kiryat ata", "קריית אתא", "קרית אתא"]),
    "Kiryat Bialik": ("Haifa", ["kiryat bialik", "קריית ביאליק", "קרית ביאליק"]),
    "Nesher": ("Haifa", ["nesher", "נשר"]),
    "Tirat Carmel": ("Haifa", ["tirat carmel", "טירת כרמל"]),
    "Caesarea": ("Haifa", ["caesarea", "קיסריה"]),
    "Hadera": ("Haifa", ["hadera", "חדרה"]),
    "Yokneam": ("North", ["yokneam", "yoqneam", "yokne am", "יקנעם"]),
    "Migdal HaEmek": ("North", ["migdal haemek", "migdal ha emek", "מגדל העמק"]),
    "Nazareth": ("North", ["nazareth", "nof hagalil", "נצרת", "נוף הגליל"]),
    "Afula": ("North", ["afula", "עפולה"]),
    "Karmiel": ("North", ["karmiel", "carmiel", "כרמיאל"]),
    "Tiberias": ("North", ["tiberias", "טבריה"]),
    "Nahariya": ("North", ["nahariya", "נהריה"]),
    "Akko": ("North", ["akko", "acre", "עכו"]),
    "Tefen": ("North", ["tefen", "תפן"]),
    "Kiryat Shmona": ("North", ["kiryat shmona", "קריית שמונה", "קרית שמונה"]),
    "Beer Sheva": ("South", ["beer sheva", "beersheba", "be er sheva", "באר שבע"]),
    "Ashdod": ("South", ["ashdod", "אשדוד"]),
    "Ashkelon": ("South", ["ashkelon", "אשקלון"]),
    "Kiryat Gat": ("South", ["kiryat gat", "qiryat gat", "קריית גת", "קרית גת"]),
    "Dimona": ("South", ["dimona", "דימונה"]),
    "Eilat": ("South", ["eilat", "אילת"]),
    "Sderot": ("South", ["sderot", "שדרות"]),
    "Ofakim": ("South", ["ofakim", "אופקים"]),
}


def _norm_place_text(text: str) -> str:
    t = re.sub(r"ת[\"״]א", "תל אביב", (text or "").lower())  # the abbreviation, before quotes are dropped
    t = re.sub(r"['’׳`\"״]", "", t)
    return re.sub(r"\s+", " ", re.sub(r"[\-–—_,;/|()]+", " ", t)).strip()


def _place_rx(spellings: list[str], *, city: bool = False) -> re.Pattern:
    alts = "|".join(re.escape(_norm_place_text(s)) for s in sorted(spellings, key=len, reverse=True))
    district = r"(?<!מחוז )(?! district)" if city else ""  # "Haifa District" is a region, not the city
    return re.compile(rf"(?<![\w֐-׿]){district}ו?[בל]?(?:{alts})(?![\w֐-׿]){district}")  # "ובתל אביב"


_CITY_RX = {city: _place_rx(sp, city=True) for city, (_, sp) in CITIES.items()}
_REGION_RX = {region: _place_rx(sp) for region, sp in REGION_ALIASES.items()}


def find_cities(text: str) -> list[str]:
    """Cities named in the text, in the order they appear."""
    norm = _norm_place_text(text)
    hits = [(m.start(), city) for city, rx in _CITY_RX.items() if (m := rx.search(norm))]
    return [city for _, city in sorted(hits)]


def find_regions(text: str) -> list[str]:
    norm = _norm_place_text(text)
    hits = [(m.start(), region) for region, rx in _REGION_RX.items() if (m := rx.search(norm))]
    return [region for _, region in sorted(hits)]


# ---------------------------------------------------------------- country (from the location)
_US_STATES = ("alabama, alaska, arizona, arkansas, california, colorado, connecticut, delaware, florida, georgia, "
              "hawaii, idaho, illinois, indiana, iowa, kansas, kentucky, louisiana, maine, maryland, massachusetts, "
              "michigan, minnesota, mississippi, missouri, montana, nebraska, nevada, new hampshire, new jersey, "
              "new mexico, new york, north carolina, north dakota, ohio, oklahoma, oregon, pennsylvania, "
              "rhode island, south carolina, south dakota, tennessee, texas, utah, vermont, virginia, washington, "
              "west virginia, wisconsin, wyoming").split(", ")
# country -> its names and the places postings name it by (cities, states, regions). The first one named wins.
COUNTRIES = {
    "Israel": ["israel", "ישראל"],
    "United States": ["united states", "usa", "us", "u.s", "u.s.", "nyc", "north america", "bay area", "west coast",
                      "east coast", "pacific northwest", "midwest", "mid west", "mid atlantic", "mid south",
                      "new england", "ohio valley", "heartland", "carolinas", "tola", "new york city", "san francisco",
                      "boston", "austin", "chicago", "atlanta", "seattle", "dallas", "houston", "sunnyvale",
                      "salt lake city", "palo alto", "mountain view", "san jose", "los angeles", "denver", "hoboken",
                      "philadelphia", "phoenix", "miami", "tampa", "orlando", "st louis", "st. louis", "sioux falls",
                      "pittsburgh", "cincinnati", "columbus", "minneapolis", "milwaukee", "portland", "new orleans",
                      "raleigh", "charlotte", "fort worth", *_US_STATES],
    "Canada": ["canada", "toronto", "vancouver", "montreal", "montréal", "ontario", "quebec", "british columbia"],
    "Mexico": ["mexico"],
    "Brazil": ["brazil", "sao paulo", "são paulo", "florianopolis"],
    "Argentina": ["argentina", "buenos aires"],
    "Colombia": ["colombia", "bogota", "bogotá"],
    "Costa Rica": ["costa rica"],
    "United Kingdom": ["united kingdom", "united kindom", "uk", "england", "scotland", "wales", "northern ireland",
                       "london", "belfast", "bristol", "southampton", "manchester", "dundee", "norwich", "edinburgh"],
    "Ireland": ["ireland", "dublin"],
    "France": ["france", "paris", "toulouse", "nantes", "lyon"],
    "Germany": ["germany", "berlin", "munich", "münchen", "frankfurt", "hamburg", "düsseldorf", "dusseldorf",
                "bexbach"],
    "Netherlands": ["netherlands", "amsterdam", "alkmaar", "rotterdam"],
    "Belgium": ["belgium", "brussels", "antwerp", "antwerpen"],
    "Spain": ["spain", "madrid", "barcelona"],
    "Portugal": ["portugal", "lisbon"],
    "Italy": ["italy", "rome", "milan", "milano"],
    "Switzerland": ["switzerland", "zurich", "zürich", "geneva"],
    "Sweden": ["sweden", "stockholm"],
    "Denmark": ["denmark", "copenhagen", "københavn"],
    "Poland": ["poland", "warsaw", "krakow", "kraków"],
    "Czech Republic": ["czech republic", "czechia", "prague", "brno"],
    "Slovakia": ["slovakia", "bratislava"],
    "Hungary": ["hungary", "budapest"],
    "Romania": ["romania", "bucharest"],
    "Bulgaria": ["bulgaria", "sofia"],
    "Ukraine": ["ukraine", "kyiv", "kiev"],
    "Moldova": ["moldova", "chisinau"],
    "Cyprus": ["cyprus", "limassol", "nicosia"],
    "Armenia": ["armenia", "yerevan"],
    "United Arab Emirates": ["united arab emirates", "uae", "dubai", "abu dhabi"],
    "Saudi Arabia": ["saudi arabia", "riyadh"],
    "India": ["india", "pune", "gurugram", "gurgaon", "bangalore", "bengaluru", "mumbai", "delhi", "noida",
              "hyderabad", "chennai"],
    "Singapore": ["singapore"],
    "Philippines": ["philippines", "manila"],
    "Thailand": ["thailand", "bangkok"],
    "China": ["china", "shanghai", "beijing", "shenzhen", "guangzhou", "ningbo"],
    "Hong Kong": ["hong kong"],
    "Taiwan": ["taiwan", "taipei"],
    "Japan": ["japan", "tokyo"],
    "South Korea": ["south korea", "korea", "seoul"],
    "Australia": ["australia", "sydney", "melbourne", "brisbane", "perth", "adelaide"],
    "New Zealand": ["new zealand", "auckland"],
}
_COUNTRY_RX = {country: _place_rx(sp) for country, sp in COUNTRIES.items()}
_US_STATE_CODE = re.compile(r",\s*(?:A[KLRZ]|C[AOT]|D[CE]|FL|GA|HI|I[ADLN]|K[SY]|LA|M[ADEINOST]|N[CDEHJMVY]|O[HKR]|PA|"
                            r"RI|S[CD]|T[NX]|UT|V[AT]|W[AIVY])\b")  # "Dallas, TX"


def detect_country(location: str) -> str:
    """The country a location is in ('' when it names none): Israel when it names an Israeli city, otherwise the
    first country (or a city, state or region of one) it names; an Israeli region alone means Israel."""
    if find_cities(location):
        return "Israel"
    norm = _norm_place_text(location)
    hits = [(m.start(), country) for country, rx in _COUNTRY_RX.items() if (m := rx.search(norm))]
    if _US_STATE_CODE.search(location):
        hits.append((len(norm), "United States"))
    if hits:
        return min(hits)[1]
    return "Israel" if find_regions(location) else ""


def detect_place(location: str) -> tuple[str, str]:
    """(city, region) for an Israeli location, '' where unknown. A named city decides the region."""
    cities = find_cities(location)
    if cities:
        return cities[0], CITIES[cities[0]][0]
    regions = find_regions(location)
    return "", regions[0] if regions else ""


def _norm_company(name: str) -> str:
    name = re.sub(r"\b(ltd|inc|llc|gmbh|בע\"?״?מ)\b\.?", "", name.lower())
    return re.sub(r"[^\w֐-׿]+", " ", name).strip()


_FINAL_LETTERS = str.maketrans("ךםןףץ", "כמנפצ")


def _norm_title(title: str) -> str:
    """A title for comparing: `comparable`, in lower case and without final letters, as תומכ/ת leaves תומכ, not תומך."""
    return comparable(title).lower().translate(_FINAL_LETTERS)


def _norm_place(location: str) -> str:
    first = re.split(r"[,;/|-]", location or "")[0]
    return re.sub(r"\s+", " ", first.lower()).strip()
