import hashlib
import json
import re
from pathlib import Path

import pytest

from tools.llm import factsheet
from tools.parts import ENTITY_IDS

ROOT = Path(__file__).resolve().parent.parent
PROFILE_PATH = ROOT / "profile" / "lior_masturov_profile.json"
if not PROFILE_PATH.exists():  # the profile is personal data and is not in the public repository
    pytest.skip("profile/lior_masturov_profile.json not present", allow_module_level=True)
PROFILE = json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
KEYWORDS = json.loads((ROOT / "components" / "keywords.json").read_text(encoding="utf-8"))


def _entities():
    for key in ("work", "military", "education", "certificates", "projects"):
        yield from PROFILE[key]


def test_loads_with_required_sections():
    for key in ("meta", "basics", "work", "military", "education", "certificates", "projects", "skills",
                "skillInventory", "softSkills", "assessments", "languages", "targetTracks"):
        assert key in PROFILE, key
    assert PROFILE["basics"]["name"] == "Lior Masturov"
    assert PROFILE["basics"]["location"] == {"city": "Netanya", "countryCode": "IL"}


def test_user_decisions():
    work = {w["id"]: w for w in PROFILE["work"]}
    assert (work["rapid_image"]["startDate"], work["rapid_image"]["endDate"]) == ("2021", "2022")
    assert (work["dell"]["startDate"], work["dell"]["endDate"]) == ("2019", "2020")
    assert "reichman_ta" in work
    projects = {p["id"] for p in PROFILE["projects"]}
    assert {"orchard", "automotive_cicd", "migdal_or", "fertility_clinic"} <= projects


def test_no_sensitive_data():
    text = json.dumps(PROFILE, ensure_ascii=False)
    assert not re.search(r"\b\d{9}\b", text)
    # The home street name (EN/HE) is checked by hash so the test itself never spells it out.
    banned = {"7c4838f92a27a212", "1e528b82ebeb130b"}
    for word in re.findall(r"\w+", text):
        for w in (word, word[1:] if word[:1] in "והבלמשכ" else word):
            assert hashlib.sha256(w.casefold().encode()).hexdigest()[:16] not in banned


def test_entity_ids_exist():
    ids = {e["id"] for e in _entities()}
    assert set(ENTITY_IDS) <= ids


def test_fact_ids_unique_and_prefixed():
    seen = set()
    for e in _entities():
        for f in e.get("facts", []):
            assert f["id"].startswith(e["id"] + "."), f["id"]
            assert f["id"] not in seen, f["id"]
            assert f["status"] in ("verified", "unconfirmed"), f["id"]
            seen.add(f["id"])
    assert len(seen) >= 40


def test_skill_inventory_names_are_canonical():
    for s in PROFILE["skillInventory"]:
        assert s["name"] in KEYWORDS, s["name"]
        assert s["tier"] in ("evidenced", "listed", "rare", "rejected"), s["name"]
        assert (s["tier"] == "evidenced") == bool(s["evidence"]), s["name"]


def test_verified_highlights_match_verified_facts():
    for w in PROFILE["work"]:
        assert w["highlights"] == [f["text"] for f in w["facts"] if f["status"] == "verified"], w["id"]


def test_factsheet_is_redacted():
    sheet = factsheet(PROFILE)
    basics = PROFILE["basics"]
    for banned in (basics["email"], "972", *basics["name"].split(), basics["location"]["city"], "ליאור", "Accelium",
                   "verified", "unconfirmed", "linkedin"):
        assert banned not in sheet, banned
    assert "rapid_image.sql_troubleshooting" in sheet
    assert "2021" in sheet and "Rapid Image" in sheet


def test_confirmation_round_answers():
    work = {w["id"]: w for w in PROFILE["work"]}
    assert work["ruppin_ta"]["endDate"] == "Present" and work["reichman_ta"]["endDate"] == "2026"
    assert any("database" in f["text"].lower() for f in work["reichman_ta"]["facts"])
    ri = {f["id"]: f["status"] for f in work["rapid_image"]["facts"]}
    for slug in ("cross_team", "log_rca", "network", "user_access", "crm"):
        assert ri[f"rapid_image.{slug}"] == "verified", slug
    assert "rapid_image.internal_tools" not in ri and "rapid_image.manual_testing" not in ri
    dell = {f["id"]: f["status"] for f in work["dell"]["facts"]}
    assert dell["dell.salesforce"] == dell["dell.asset_management"] == "verified"
    assert "dell.peripherals" not in dell
    projects = {p["id"]: p for p in PROFILE["projects"]}
    assert (projects["migdal_or"]["startDate"], projects["migdal_or"]["endDate"]) == ("2024", "2025")
    assert projects["fertility_clinic"]["type"] == "freelance project"
    tiers = {s["name"]: s["tier"] for s in PROFILE["skillInventory"]}
    assert tiers["TypeScript"] == tiers["AWS EC2"] == tiers["Pytest"] == tiers["Salesforce"] == "evidenced"
    assert tiers["Kubernetes"] == "rejected"  # superseded by the second answer: not used
    assert len(PROFILE["meta"]["rejectedClaims"]) == 4


def test_factsheet_lists_rejected_claims_and_ongoing_dates():
    sheet = factsheet(PROFILE)
    assert "2024–Present" in sheet
    assert "NOT true" in sheet and "manually tested web and mobile" in sheet.lower()


def test_devops_extras_and_log_in_answers():
    tiers = {s["name"]: s["tier"] for s in PROFILE["skillInventory"]}
    assert tiers["NGINX"] == tiers["Gradle"] == tiers["PowerShell"] == "evidenced"
    for name in ("Docker Compose", "GitHub Actions", "Kubernetes", "Terraform", "Infrastructure as Code", "Configuration Management"):
        assert tiers[name] == "rejected", name
    acc = next(f for p in PROFILE["projects"] for f in p["facts"] if f["id"] == "migdal_or.accessibility")
    assert "LOG IN" in acc["text"]
    assert not any("accessibility standard" in q for q in PROFILE["meta"]["openQuestions"])


def test_third_answer_round_sap_salesforce_teamcenter_workflows():
    work = {w["id"]: w for w in PROFILE["work"]}
    dell = {f["id"]: f for f in work["dell"]["facts"]}
    assert "dell.salesforce_sap" not in dell and "SAP" not in dell["dell.salesforce"]["text"]
    assert "Salesforce" in dell["dell.salesforce"]["text"]
    ri = {f["id"]: f for f in work["rapid_image"]["facts"]}
    assert ri["rapid_image.sap"]["status"] == "verified" and "SAP" in ri["rapid_image.sap"]["text"]
    idf = {f["id"]: f for f in PROFILE["military"][0]["facts"]}
    assert idf["idf_8153.teamcenter"]["status"] == "verified" and "Teamcenter" in idf["idf_8153.teamcenter"]["text"]
    assert any("Teamcenter" in t for t in PROFILE["military"][0]["he"]["facts"])
    assert "reichman_ta.workflows" not in {f["id"] for f in work["reichman_ta"]["facts"]}
    assert any(c["entity"] == "reichman_ta" and "workflows" in c["text"] for c in PROFILE["meta"]["rejectedClaims"])
    inv = {s["name"]: s for s in PROFILE["skillInventory"]}
    assert inv["SAP"]["evidence"] == ["rapid_image.sap"] and inv["Salesforce"]["evidence"] == ["dell.salesforce"]
    assert inv["Teamcenter"]["tier"] == "evidenced" and inv["Teamcenter"]["evidence"] == ["idf_8153.teamcenter"]


def test_unused_rare_skills_are_rejected():
    tiers = {s["name"]: s["tier"] for s in PROFILE["skillInventory"]}
    for name in ("Spring", "Azure", "Appium", "ERP"):
        assert tiers[name] == "rejected", name
