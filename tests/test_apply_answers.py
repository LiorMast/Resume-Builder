"""Answering a form's questions from the field bank, without AI: matching order, Hebrew, options, provenance."""
from backend.apply import bank
from backend.apply.answers import israeli_number, match_option, normalize, resolve, unknown

PROFILE = {"basics": {"name": "Dana Levi", "email": "d@x.io", "phone": "050-1234567", "location": {"city": "Haifa"},
                      "profiles": [{"network": "LinkedIn", "url": "https://linkedin.com/in/d"}]}}
FIELDS = [{**f, "confirmed": True} for f in bank.seed()]


def q(qid, label, kind="text", required=True, options=None, name=""):
    return {"id": qid, "label": label, "kind": kind, "required": required, "options": options or [], "name": name,
            "accept": "", "locator": ""}


def test_standard_names_and_files():
    a = resolve([q("first_name", "First Name", name="first_name"),
                 q("resume", "Resume/CV", kind="file", name="resume"),
                 q("_systemfield_email", "Your email", name="_systemfield_email")], FIELDS, PROFILE)
    assert (a[0]["qid"], a[0]["value"], a[0]["field"], a[0]["source"], a[0]["known"]) == (
        "first_name", "Dana", "first_name", "profile", True)
    assert (a[1]["value"], a[1]["source"], a[1]["known"]) == ("{{resume}}", "file", True)
    assert a[2]["value"] == "d@x.io" and a[2]["known"]


def test_name_beside_a_last_name_is_the_first_name():
    """Sela's form asks "Name" and then "Last name": the full name in the first box would read "Dana Levi Levi"."""
    a = resolve([q("form_fields[name]", "Name"), q("form_fields[field_1]", "Last name")], FIELDS, PROFILE)
    assert [(x["value"], x["field"], x["known"]) for x in a] == [("Dana", "first_name", True),
                                                                 ("Levi", "last_name", True)]
    assert resolve([q("full", "Name"), q("email", "Email")], FIELDS, PROFILE)[0]["value"] == "Dana Levi"


def test_comeet_field_names_answer_hebrew_labels():
    a = resolve([q("firstName", "שם פרטי", name="firstName"), q("lastName", "שם משפחה", name="lastName"),
                 q("cv", "קורות חיים", kind="file", name="cv"), q("websiteUrl", "אתר אישי", required=False,
                                                                  name="websiteUrl")], FIELDS, PROFILE)
    assert [(x["value"], x["known"]) for x in a[:3]] == [("Dana", True), ("Levi", True), ("{{resume}}", True)]
    assert a[3]["field"] == "website"


def test_marketing_opt_ins_are_unticked_and_privacy_consent_still_ticked():
    a = resolve([q("Mailing_Consent__c", "אני מסכים/ה לקבלת עדכונים, הצעות שיווקיות והטבות", kind="checkbox",
                   required=False),
                 q("MarketingN", "הנני מאשר/ת קבלת דיוור ו/או חומר פרסומי באמצעים שמסרתי", kind="checkbox",
                   required=False),
                 q("consent", "I agree to receive the newsletter by email", kind="checkbox"),
                 q("campaign", "Hear more about career opportunities", kind="checkbox", required=False),
                 q("consent-2", "Keep my data to contact me about future job opportunities", kind="checkbox",
                   required=False),
                 q("pool", "I consent to joining the talent pool", kind="checkbox", required=False),
                 q("Privacy_Policy_Approval__c", "אני מאשר/ת שקראתי והבנתי את מדיניות הפרטיות", kind="checkbox")],
                FIELDS, PROFILE)
    assert [(x["value"], x["source"], x["known"]) for x in a[:6]] == [("No", "blank", True)] * 6  # a site's tick too
    assert unknown(a[:6]) == []
    assert (a[6]["field"], a[6]["value"]) == ("privacy_consent", "Yes")


def test_a_privacy_box_is_a_guess_at_the_privacy_consent_in_any_wording():
    """Elbit's Submit stays greyed out until its "מדיניות פרטיות" box is ticked; like any consent wording, it is
    checked once and learned."""
    a = resolve([q("c1", "מדיניות פרטיות", kind="checkbox", required=False),
                 q("c2", "I have read the Privacy Policy and agree that entrypoint may process my details",
                   kind="checkbox"),
                 q("c3", "אני מאשר/ת שקראתי והבנתי את מדיניות הפרטיות הכללית", kind="checkbox")], FIELDS, PROFILE)
    assert [(x["field"], x["value"], x["source"]) for x in a] == [("privacy_consent", "Yes", "guessed")] * 3


def test_labels_and_aliases_english_and_hebrew():
    a = resolve([q("q1", "Mobile Phone *"), q("q2", "* שם פרטי"), q("q3", "דוא״ל"), q("q4", "עיר מגורים")],
                FIELDS, PROFILE)
    assert [x["field"] for x in a] == ["phone", "first_name", "email", "city"] and all(x["known"] for x in a)
    assert a[3]["value"] == "Haifa"


def test_token_overlap_is_a_guess():
    [a] = resolve([q("q1", "LinkedIn Profile URL")], FIELDS, PROFILE)
    assert (a["field"], a["value"], a["source"], a["known"]) == ("linkedin", "https://linkedin.com/in/d", "guessed",
                                                                  False)


def test_unconfirmed_default_is_new():
    unconfirmed = [{**f, "confirmed": f["key"] != "work_authorization"} for f in FIELDS]
    question = q("q1", "Are you legally authorized to work in Israel?", kind="yes_no", options=["Yes", "No"])
    [a] = resolve([question], unconfirmed, PROFILE)
    assert (a["value"], a["field"], a["source"], a["known"]) == ("Yes", "work_authorization", "bank", False)
    [a] = resolve([question], FIELDS, PROFILE)
    assert a["known"]


def test_match_option_families():
    assert match_option("No", ["כן", "לא"]) == "לא"
    assert match_option("yes", ["Yes, I am", "No, I am not"]) == "Yes, I am"
    assert match_option("Decline to self-identify", ["Male", "Female", "I don't wish to answer"]) == \
        "I don't wish to answer"
    assert match_option("Haifa", ["haifa", "Tel Aviv"]) == "haifa"
    assert match_option("Maybe", ["Yes", "No"]) is None


def test_choice_value_through_options():
    sponsorship = q("q1", "Do you require visa sponsorship?", kind="choice", options=["כן", "לא"])
    gender = q("q2", "Gender", kind="choice", options=["Male", "Female", "I don't wish to answer"], required=False)
    a = resolve([sponsorship, gender], FIELDS, PROFILE)
    assert (a[0]["value"], a[0]["known"]) == ("לא", True)
    assert (a[1]["value"], a[1]["known"]) == ("I don't wish to answer", True)


def test_option_that_does_not_match_is_missing_with_its_field():
    english = [{**f, "value": "Fluent"} if f["key"] == "english_level" else f for f in FIELDS]
    [a] = resolve([q("q1", "English level", kind="choice", options=["Basic", "Good", "Very good"])], english, PROFILE)
    assert (a["source"], a["field"], a["value"], a["known"]) == ("missing", "english_level", "", False)


def test_past_question_is_known():
    label, options = "How many years of Python?", ["0-1 years", "2-4 years", "5+ years"]
    past = [{**f, "questions": [{"text": normalize(label), "options": [normalize(o) for o in options],
                                 "value": "2-4 years"}]} if f["key"] == "years_experience" else f for f in FIELDS]
    [a] = resolve([q("q1", label, kind="choice", options=options)], past, PROFILE)
    assert (a["value"], a["field"], a["source"], a["known"]) == ("2-4 years", "years_experience", "bank", True)


def test_missing_blank_and_empty_values():
    a = resolve([q("q1", "Favourite colour of your first car"),
                 q("q2", "Anything else you'd like to share?", required=False),
                 q("q3", "Salary expectations"),
                 q("q4", "Cover letter", kind="file", required=False)], FIELDS, PROFILE)
    assert [(x["source"], x["field"], x["value"]) for x in a] == [
        ("missing", "", ""), ("blank", "", ""), ("missing", "salary_expectation", ""), ("blank", "cover_letter", "")]
    assert [x["qid"] for x in unknown(a)] == ["q1", "q3"]


def test_checkbox_consent():
    """Consent wordings vary: an alias found inside the label is a guess, learned once approved."""
    [a] = resolve([q("q1", "I have read and agree to the privacy policy", kind="checkbox")], FIELDS, PROFILE)
    assert (a["field"], a["value"], a["source"], a["known"]) == ("privacy_consent", "Yes", "guessed", False)


def test_a_yes_takes_an_agree_option():
    assert match_option("Yes", ["I agree"]) == "I agree"
    assert match_option("Yes", ["אני מסכים", "לא מסכים"]) == "אני מסכים"
    assert match_option("I agree", ["Yes", "No"]) == "Yes"
    assert match_option("No", ["I agree"]) is None


def test_an_ambiguous_yes_or_no_is_not_picked():
    """Two options that both say yes (or no) are a choice for you, never a pick that Automatic mode would send."""
    assert match_option("Yes", ["Yes, I am a citizen", "Yes, I have a work permit", "No"]) is None
    assert match_option("No", ["לא רלוונטי", "לא"]) == "לא"
    assert match_option("No", ["N/A", "Yes"]) is None
    [a] = resolve([q("q1", "Are you legally authorized to work in Israel?", kind="choice",
                     options=["Yes, I am a citizen", "Yes, I have a work permit", "No"])], FIELDS, PROFILE)
    assert (a["source"], a["field"], a["known"]) == ("missing", "work_authorization", False)


def test_a_phone_number_goes_beside_the_country_code_the_form_holds():
    from backend.apply.answers import national_number
    assert national_number("+972-52-123-4567", "Israel (+972)") == "521234567"
    assert national_number("052-1234567", "Israel (+972)") == "0521234567"
    assert national_number("+972-52-123-4567", "") == "972521234567"


def test_an_israeli_number_is_dialled_with_a_zero():
    for number in ("+972-50-123-4567", "+972 (0)50 1234567", "050-123-4567", "0501234567"):
        assert israeli_number(number) == "0501234567"
    assert israeli_number("+1 (415) 555-0100") == "14155550100"  # another country's keeps its code
