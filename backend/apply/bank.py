"""The field bank: the answers application forms ask for, with their wordings (English and Hebrew) and values.

Kept as the `field_bank` document. A field's value is its own, or read from the profile when used (`profile:<name>`,
see PROFILE_VALUES), so it never goes stale. Seeded defaults start unconfirmed: until the user confirms them, a form
filled from them stops for review. Approved answers teach the bank new wordings and past questions (`learn`).
"""
from __future__ import annotations

import copy

from backend import store
from backend.apply.model import KINDS, normalize, slug

SPECIAL = ("resume", "cover_letter")  # the rendered resume file; a cover letter the AI drafts when a form needs one


def _current_job(profile: dict) -> dict:
    work = profile.get("work") or []
    return next((w for w in work if not w.get("endDate")), work[0] if work else {})


def _network(name: str):
    def url(profile: dict) -> str:
        return next((p.get("url", "") for p in (profile.get("basics") or {}).get("profiles") or []
                     if p.get("network") == name), "")
    return url


def _basics(*path: str):
    def value(profile: dict) -> str:
        node = profile.get("basics") or {}
        for key in path:
            node = node.get(key) if isinstance(node, dict) else None
        return node if isinstance(node, str) else ""
    return value


PROFILE_VALUES = {
    "basics.name": _basics("name"),
    "basics.name#first": lambda p: (_basics("name")(p).split() or [""])[0],
    "basics.name#last": lambda p: " ".join(_basics("name")(p).split()[1:]),
    "basics.email": _basics("email"),
    "basics.phone": _basics("phone"),
    "basics.url": _basics("url"),
    "basics.location.city": _basics("location", "city"),
    "profiles.LinkedIn": _network("LinkedIn"),
    "profiles.GitHub": _network("GitHub"),
    "work.current.position": lambda p: _current_job(p).get("position", "") or "",
    "work.current.name": lambda p: _current_job(p).get("name", "") or "",
}

# key, label, aliases, kind, value, source, sensitive
_SEED = (
    ("first_name", "First name", "given name; שם פרטי", "text", "", "profile:basics.name#first", True),
    ("last_name", "Last name", "family name; surname; שם משפחה", "text", "", "profile:basics.name#last", True),
    ("full_name", "Full name", "name; your name; שם מלא; שם", "text", "", "profile:basics.name", True),
    ("preferred_name", "Preferred first name", "preferred name", "text", "", "profile:basics.name#first", True),
    ("email", "Email", 'email address; e-mail; דוא"ל; דואר אלקטרוני; אימייל; מייל', "text", "",
     "profile:basics.email", True),
    ("phone", "Phone", "phone number; mobile; mobile phone; טלפון; נייד; מספר טלפון; טלפון נייד", "text", "",
     "profile:basics.phone", True),
    ("city", "City", "location; current location; where are you located; עיר; עיר מגורים; מקום מגורים", "text", "",
     "profile:basics.location.city", False),
    ("country", "Country", "country of residence; מדינה", "text", "Israel", "own", False),
    ("linkedin", "LinkedIn profile", "linkedin; linkedin url; לינקדאין; פרופיל לינקדאין", "text", "",
     "profile:profiles.LinkedIn", True),
    ("github", "GitHub", "github profile; github url", "text", "", "profile:profiles.GitHub", True),
    ("website", "Website", "portfolio; personal website; other website; אתר", "text", "", "profile:basics.url", True),
    ("current_title", "Current title", "current job title; תפקיד נוכחי", "text", "", "profile:work.current.position",
     False),
    ("current_company", "Current company", "current employer; חברה נוכחית; מעסיק נוכחי", "text", "",
     "profile:work.current.name", False),
    ("id_number", "ID number", "national id; teudat zehut; תעודת זהות; ת.ז.; מספר ת.ז", "text", "", "own", True),
    ("date_of_birth", "Date of birth", "birth date; תאריך לידה", "date", "", "own", True),
    ("years_experience", "Years of experience", "how many years of experience do you have; שנות ניסיון", "number", "",
     "own", False),
    ("notice_period", "Notice period", "when can you start; availability; זמינות; הודעה מוקדמת", "text", "", "own",
     False),
    ("salary_expectation", "Salary expectation",
     "salary expectations; expected salary; desired salary; ציפיות שכר", "text", "", "own", True),
    ("start_date", "Earliest start date", "start date; מועד תחילת עבודה", "text", "", "own", False),
    ("work_authorization", "Authorized to work in Israel",
     "are you legally authorized to work in israel; work authorization; authorized to work; היתר עבודה", "yes_no",
     "Yes", "own", False),
    ("sponsorship", "Requires visa sponsorship",
     "will you now or in the future require sponsorship; visa sponsorship; require sponsorship; "
     "do you require visa sponsorship", "yes_no", "No", "own", False),
    ("relocate", "Willing to relocate", "are you willing to relocate; relocation", "yes_no", "", "own", False),
    ("how_heard", "How did you hear about us",
     "how did you hear about this job; source; איך שמעת עלינו; כיצד הגעת אלינו", "text", "Company website", "own",
     False),
    ("english_level", "English level", "english proficiency; level of english; רמת אנגלית", "choice", "", "own", False),
    ("hebrew_level", "Hebrew level", "hebrew proficiency; רמת עברית", "choice", "", "own", False),
    ("military_service", "Military service", "army service; שירות צבאי", "text", "", "own", False),
    ("privacy_consent", "Privacy consent",
     "i agree; i consent; privacy policy; i have read and agree; אני מסכים; אני מסכימה; אני מאשר; אני מאשרת",
     "yes_no", "Yes", "own", False),
    ("gender", "Gender", "מגדר", "choice", "Decline to self-identify", "own", True),
    ("race", "Race / ethnicity", "race; ethnicity; are you hispanic/latino", "choice", "Decline to self-identify",
     "own", True),
    ("veteran", "Veteran status", "protected veteran", "choice", "I don't wish to answer", "own", True),
    ("disability", "Disability status", "disability", "choice", "I don't want to answer", "own", True),
    ("resume", "Resume/CV", 'resume; cv; קורות חיים; קו"ח', "file", "", "own", False),
    ("cover_letter", "Cover letter", "מכתב מקדים; מכתב פנייה", "long_text", "", "own", False),
)

DEFAULTS = {"aliases": [], "value": "", "source": "own", "sensitive": False, "confirmed": False, "questions": []}
FIELD_KEYS = ("key", "label", "aliases", "kind", "value", "source", "sensitive", "confirmed", "questions")


def seed() -> list[dict]:
    """The starting bank. Profile-linked fields count as confirmed; seeded defaults wait for the user."""
    return [{"key": key, "label": label, "aliases": [a.strip() for a in aliases.split(";")], "kind": kind,
             "value": value, "source": source, "sensitive": sensitive, "confirmed": source.startswith("profile:"),
             "questions": []}
            for key, label, aliases, kind, value, source, sensitive in _SEED]


def load() -> list[dict]:
    """The bank, seeded (and saved) the first time it is asked for."""
    fields = store.get_doc("field_bank")
    if fields is None:
        fields = seed()
        store.put_doc("field_bank", fields)
    return fields


def _field(raw, keys: set[str]) -> dict:
    if not isinstance(raw, dict):
        raise ValueError("Each field must be an object.")
    f = {**DEFAULTS, **{k: raw[k] for k in FIELD_KEYS if k in raw}}
    key = f.get("key")
    if not isinstance(key, str) or not key or slug(key) != key:
        raise ValueError(f"The key {key!r} must be lowercase letters or digits joined by _.")
    if key in keys:
        raise ValueError(f"The key {key!r} is used twice.")
    if not isinstance(f.get("label"), str) or not f["label"].strip():
        raise ValueError(f"The field {key!r} needs a label.")
    if f.get("kind") not in KINDS:
        raise ValueError(f"The field {key!r} has an unknown kind; use one of: {', '.join(KINDS)}.")
    if not isinstance(f["aliases"], list) or not all(isinstance(a, str) for a in f["aliases"]):
        raise ValueError(f"The aliases of {key!r} must be a list of text.")
    if not isinstance(f["value"], str):
        raise ValueError(f"The value of {key!r} must be text.")
    source = f["source"]
    if source != "own" and not (isinstance(source, str) and source.removeprefix("profile:") in PROFILE_VALUES
                                and source.startswith("profile:")):
        raise ValueError(f"The field {key!r} reads an unknown profile value: {source!r}.")
    if not isinstance(f["sensitive"], bool) or not isinstance(f["confirmed"], bool):
        raise ValueError(f"'sensitive' and 'confirmed' of {key!r} must be true or false.")
    if not isinstance(f["questions"], list) or not all(
            isinstance(q, dict) and isinstance(q.get("text"), str) and isinstance(q.get("options"), list)
            and "value" in q for q in f["questions"]):
        raise ValueError(f"The past questions of {key!r} must be {{text, options, value}} objects.")
    f["label"] = f["label"].strip()
    f["aliases"] = [a.strip() for a in f["aliases"] if a.strip()]
    return f


def clean(raw) -> list[dict]:
    """A validated bank (ValueError with a message for the user). Missing optional parts get their defaults, and
    anything else a client sent along (`resolved`, `missing`) is dropped."""
    if not isinstance(raw, list):
        raise ValueError("'fields' must be a list of fields.")
    out: list[dict] = []
    for item in raw:
        out.append(_field(item, {f["key"] for f in out}))
    for key in SPECIAL:
        if not any(f["key"] == key for f in out):
            raise ValueError(f"The bank must keep the {key!r} field.")
    return out


def save(fields: list[dict]) -> list[dict]:
    fields = clean(fields)
    store.put_doc("field_bank", fields)
    return fields


def value_of(field: dict, profile: dict) -> str:
    """The value a form gets from this field: its own, or the profile's for a profile-linked field."""
    source = field.get("source", "own")
    if source.startswith("profile:"):
        read = PROFILE_VALUES.get(source.removeprefix("profile:"))
        return read(profile or {}) if read else ""
    return field.get("value", "")


def views(fields: list[dict], profile: dict) -> list[dict]:
    """Each field with the value it resolves to now and whether that is missing (the special fields never are)."""
    out = []
    for f in fields:
        resolved = value_of(f, profile)
        out.append({**f, "resolved": resolved, "missing": not resolved and f["key"] not in SPECIAL})
    return out


def _label(question: dict) -> str:
    return question.get("label", "").strip().strip("*").strip()


def _past(question: dict, value) -> dict:
    return {"text": normalize(question.get("label", "")), "options": [normalize(o) for o in question.get("options")
                                                                      or []], "value": value}


def _remember(field: dict, question: dict, value) -> None:
    """Add the question's wording as an alias (unless known) and, for choices, the option that was approved."""
    words = {normalize(field["label"]), *(normalize(a) for a in field["aliases"])}
    if normalize(question.get("label", "")) not in words:
        field["aliases"].append(_label(question))
    if question.get("kind") in ("choice", "multi_choice", "yes_no") and question.get("options"):
        entry = _past(question, value)
        field["questions"] = [q for q in field["questions"]
                              if (q["text"], q["options"]) != (entry["text"], entry["options"])] + [entry]


def learn(fields: list[dict], question: dict, answer: dict) -> list[dict]:
    """The bank after an approved answer saved to it (`answer["save"] == "bank"`): the matched field takes the value
    (unless it reads the profile), is confirmed and learns the wording; with no field, a new field is made."""
    fields = copy.deepcopy(fields)
    if answer.get("save") != "bank":
        return fields
    value = answer.get("value", "")
    text = ", ".join(value) if isinstance(value, list) else str(value)
    field = next((f for f in fields if f["key"] == answer.get("field")), None)
    if field is None:
        taken = {f["key"] for f in fields}
        base = slug(_label(question)) or "answer"
        key, n = base, 1
        while key in taken:
            n += 1
            key = f"{base}_{n}"
        field = {**copy.deepcopy(DEFAULTS), "key": key, "label": _label(question),
                 "kind": question.get("kind") if question.get("kind") in KINDS else "text"}
        fields.append(field)
    if not field["source"].startswith("profile:"):
        field["value"] = text
    field["confirmed"] = True
    _remember(field, question, value)
    return fields
