"""Streamlit GUI: generate a tailored resume, match a posting to parts, browse parts and keywords, edit the
profile, rebuild.

Run:  .venv/bin/streamlit run tools/gui.py
"""
from __future__ import annotations

import copy
import hashlib
import html
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402
import streamlit_shadcn_ui as ui  # noqa: E402

from tools.generate import (ENTITY_KINDS, H_SUMMARY, SUMMARY_SLOT, alternatives, apply_edits, bullet_text,  # noqa: E402
                            by_source, file_stem, find_entity, generate_resume, rescore, resume_slots, to_docx,
                            to_markdown)
from tools.gui_kit import (dark_mode_toggle, field_label, initial, inject_css, keep, kept, notice,  # noqa: E402
                           on_page, once, page_header, part_label, restore_after_reload, restore_widget, rtl_block,
                           status_badges, table_cols, visit)
from tools.keywords import CATEGORIES, load_keywords, tag_keywords  # noqa: E402
from tools.library import add_part, new_part, replace_part  # noqa: E402
from tools.llm import JsonlCache, LLMUnavailable, load_env_file, make_client, rewrite_part, write_summary  # noqa: E402
from tools.matching import coverage_gaps, draft_text, load_parts, rank_parts, section_rank  # noqa: E402
from tools.profile_edit import (FACT_STATUSES, SKILL_TIERS, blank_like, entry_title, from_table_rows,  # noqa: E402
                                is_table, save_profile, table_columns, to_table_rows, validate_profile)
from tools.repository import delete_resume, load_repository, resume_id, retarget, save_resume, suggest  # noqa: E402

COMPONENTS = ROOT / "components"
PARTS_CSV = COMPONENTS / "resume_parts.csv"
INDEX_CSV = COMPONENTS / "keyword_index.csv"
KEYWORDS_JSON = COMPONENTS / "keywords.json"
CUSTOM_JSON = COMPONENTS / "custom_parts.json"
LLM_CACHE = COMPONENTS / "llm_cache.jsonl"
GEN_DEFAULTS_JSON = COMPONENTS / "generate_defaults.json"
GEN_FALLBACK = {"allow": [], "max_bullets": 5, "max_projects": 3, "per_cat": 8}
PROFILE_JSON = ROOT / "profile" / "lior_masturov_profile.json"
REPO_DIR = Path(os.environ.get("RESUME_REPO_DIR") or COMPONENTS / "resumes")  # saved resumes; the override is for tests
STATUSES = ("verified", "unconfirmed", "embellished", "unsupported", "incorrect", "unreviewed")
TABLE_ROW_LIMIT = 1000  # shadcn data tables hold at most 1,000 rows
SECTION_LABELS = {
    "title": "Titles", "summary": "Summaries", "summary_expertise": "Expertise",
    "summary_responsibilities": "Responsibilities", "summary_achievements": "Achievements",
    "key_achievement": "Key achievements", "exp_header": "Job headers", "exp_group": "Job groups",
    "exp_bullet": "Job bullets", "project_header": "Project headers", "project_desc": "Projects",
    "military_header": "Military headers", "military_desc": "Military", "edu_line": "Education",
    "coursework": "Coursework", "cert": "Certificates", "skills_line": "Skills", "languages": "Languages",
    "cover_letter": "Cover letters"}

st.set_page_config(page_title="Resume Builder", page_icon=":material/description:", layout="wide",
                   initial_sidebar_state="expanded")
inject_css()
# Session state that is not a widget's own, carried across the reload that switching dark mode needs.
APP_STATE = ("picked", "edits", "loaded", "llm_summaries", "pick_gen", "pf_base", "pf_draft", "pf_edited", "pf_gen")
restore_after_reload(APP_STATE)


def _mtime(path: Path) -> float:
    return path.stat().st_mtime if path.exists() else 0.0


@st.cache_data
def parts_data(mtime: float) -> list[dict]:
    return load_parts(PARTS_CSV) if mtime else []


@st.cache_data
def index_data(mtime: float) -> pd.DataFrame:
    return pd.read_csv(INDEX_CSV, encoding="utf-8-sig", keep_default_na=False) if mtime else pd.DataFrame()


@st.cache_data
def profile_data(mtime: float) -> dict | None:
    return json.loads(PROFILE_JSON.read_text(encoding="utf-8")) if mtime else None


@st.cache_resource
def keyword_data(mtime: float):
    return load_keywords(KEYWORDS_JSON) if mtime else []


@st.cache_data
def repo_data(mtime: float) -> list[dict]:
    return load_repository(REPO_DIR) if mtime else []


def repo_entries() -> list[dict]:
    return repo_data(_mtime(REPO_DIR))


@st.cache_data(max_entries=50)
def saved_docx(entry_id: str, saved_at: str, _resume: dict) -> bytes:
    return to_docx(_resume)


def section_label(sec: str) -> str:
    return SECTION_LABELS.get(sec, sec)


rows = parts_data(_mtime(PARTS_CSV))
keywords = keyword_data(_mtime(KEYWORDS_JSON))
index = index_data(_mtime(INDEX_CSV))
profile = profile_data(_mtime(PROFILE_JSON))
by_id = {r["part_id"]: r for r in rows}
st.session_state.setdefault("picked", [])


def posting_card() -> tuple[str, str]:
    """The job posting, shared by Generate and Match and kept across pages. Native so Hebrew reads right-to-left."""
    restore_widget("posting", "")
    posting = st.text_area("Job posting", key="posting", height=150, label_visibility="collapsed",
                           placeholder="Paste the job posting here, in English or Hebrew")
    keep("posting", posting)
    return posting, hashlib.sha1(posting.encode()).hexdigest()[:10]


def gen_defaults() -> dict:
    """The Generate page's saved option defaults, falling back per key to GEN_FALLBACK."""
    try:
        saved = json.loads(GEN_DEFAULTS_JSON.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = {}
    out = dict(GEN_FALLBACK)
    if isinstance(saved, dict):
        if isinstance(saved.get("allow"), list):
            out["allow"] = [s for s in saved["allow"] if s in ("unconfirmed", "unreviewed")]
        for k in ("max_bullets", "max_projects", "per_cat"):
            if isinstance(saved.get(k), int) and not isinstance(saved.get(k), bool):
                out[k] = saved[k]
    return out


def missing_parts_notice() -> bool:
    if not rows:
        notice("No parts table yet", f"Create {PARTS_CSV.relative_to(ROOT)} on the Rebuild page.", error=True)
    return not rows


# ---------------------------------------------------------------- generate a resume
def page_generate() -> None:
    page_header("Generate resume", "A tailored English resume built from verified facts and sentences.")
    posting, posting_key = posting_card()
    if profile is None:
        notice("No profile found", f"The generator needs {PROFILE_JSON.relative_to(ROOT)}.", error=True)
        return
    if not posting.strip():
        notice("Paste a job posting to begin", "The resume is generated as soon as the posting has text.")
        return

    n_projects = max(1, len(profile.get("projects", [])))
    d = gen_defaults()
    g1, g2, g3, g4, g5 = st.columns([2, 1, 1, 1, 1], vertical_alignment="bottom")
    with g1:
        field_label("Also allow")
        allow = keep("allow", ui.toggle_group(["unconfirmed", "unreviewed"], value=initial("allow", d["allow"]),
                                              selection_mode="multiple", key="allow", label="Also allow"))
    with g2:
        max_bullets = keep("max_bullets", ui.number_input(
            "Bullets per job", min(max(initial("max_bullets", d["max_bullets"]), 1), 10), min_value=1,
            max_value=10, key="max_bullets"))
    with g3:
        max_projects = keep("max_projects", ui.number_input(
            "Projects", min(max(initial("max_projects", d["max_projects"]), 1), n_projects), min_value=1,
            max_value=n_projects, key="max_projects"))
    with g4:
        per_cat = keep("per_cat", ui.number_input(
            "Skills per category", min(max(initial("per_cat", d["per_cat"]), 2), 30), min_value=2,
            max_value=30, key="per_cat"))
    current = {"allow": sorted(allow or []), "max_bullets": int(max_bullets), "max_projects": int(max_projects),
               "per_cat": int(per_cat)}
    with g5:
        if current != {**d, "allow": sorted(d["allow"])}:
            if ui.button("Save as defaults", variant="outline", key="gen_save_defaults", width="stretch",
                         help="Start every new session with these options."):
                GEN_DEFAULTS_JSON.write_text(json.dumps(current, indent=2) + "\n", encoding="utf-8")
                st.session_state["_gen_saved"] = True
                st.rerun()
    if st.session_state.pop("_gen_saved", False):
        st.toast("Saved as defaults")
    if allow:
        st.caption("Sentences with these statuses are marked in the preview. Check them before sending.")

    entries = repo_entries()
    loaded_id = st.session_state.setdefault("loaded", {}).get(posting_key)
    loaded = next((r for r in entries if r["id"] == loaded_id), None)
    if loaded:  # a saved resume, scored against this posting; its edits are kept apart from the generated one's
        resume = retarget(loaded["resume"], tag_keywords(posting, keywords), keywords)
        rkey = f"{posting_key}:{loaded['id']}"
        notice(f"Editing a saved resume from {_saved_date(loaded)}",
               "Bullets per job, projects and skills per category apply only to generated resumes.",
               key="gen_loaded_notice")
        st.button("Back to the generated resume", key="gen_unload", icon=":material/undo:", on_click=_unload,
                  args=(posting_key,))
    else:
        resume = generate_resume(posting, profile, rows, keywords, statuses={"verified", *allow},
                                 max_bullets=int(max_bullets), max_projects=int(max_projects),
                                 skills_per_category=int(per_cat))
        rkey = posting_key
    edits = st.session_state.setdefault("edits", {}).setdefault(rkey, {})
    apply_edits(resume, edits, keywords)

    st.space("small")
    k1, k2 = st.columns(2)
    with k1:
        field_label(f"Posting keywords in the resume ({len(resume['matched'])})")
        if resume["matched"]:
            ui.badges([(k, "secondary") for k in resume["matched"]], key="gen_kw_matched")
        else:
            st.caption("None yet.")
    with k2:
        if resume["gaps"]:
            field_label(f"No verified evidence ({len(resume['gaps'])})")
            ui.badges([(k, "destructive") for k in resume["gaps"]], key="gen_kw_gaps")

    suggestions_card(entries, resume["wanted"], posting_key, loaded_id if loaded else None)

    st.space("small")
    llm_summaries = st.session_state.setdefault("llm_summaries", {})
    with st.container(border=True):
        s1, s2, s3 = st.columns([3, 2, 2], vertical_alignment="bottom")
        s1.markdown("#### Summary")
        with s2:
            provider = keep("provider", ui.select("LLM provider", ["gemini", "groq", "nvidia", "bedrock"],
                                                  value=initial("provider", "gemini"), key="provider"))
        with s3:
            write = ui.button("Write with LLM", variant="outline", key="llm_write", width="stretch",
                              help="Sends only verified profile facts, evidenced skills and the matched keyword "
                                   "names. The posting and contact details are not sent.")
        if write:
            load_env_file(ROOT / ".env")
            try:
                with st.spinner("Writing the summary"):
                    text, _usage = write_summary(make_client(provider), profile, resume["wanted"],
                                                 JsonlCache(LLM_CACHE))
                llm_summaries[posting_key] = text
            except LLMUnavailable as e:
                notice("The LLM is not set up", str(e), error=True)
            except Exception as e:  # network, quota, malformed reply
                notice("The LLM call failed", str(e), error=True)
        use_llm = posting_key in llm_summaries and SUMMARY_SLOT not in edits and keep(
            f"use_llm:{rkey}", ui.switch("Use the LLM summary", initial(f"use_llm:{rkey}", loaded is None),
                                         key=f"use_llm_{rkey.replace(':', '_')}"))
        if use_llm:
            resume["summary"].update(text=llm_summaries[posting_key], source="llm", status="llm")
        else:
            st.caption(f"Source: {resume['summary']['source']}"
                       + (". Edited in the preview; revert it there to choose another." if SUMMARY_SLOT in edits
                          else ""))
        base = resume["summary"]["text"]
        skey = f"summary:{rkey}:{resume['summary']['source']}:{hashlib.sha1(base.encode()).hexdigest()[:8]}"
        resume["summary"]["text"] = keep(skey, ui.textarea("Summary text", initial(skey, base), rows=5,
                                                           key=skey.replace(":", "_")))
        rescore(resume, keywords)

    st.space("small")
    if st.session_state.pop("_repo_saved", False):
        st.toast("Saved to the repository", icon=":material/bookmark_added:")
    if err := st.session_state.pop("_repo_err", None):
        notice("Could not save to the repository", err, error=True, key="gen_repo_err")
    already = resume_id(posting, resume) in {r["id"] for r in entries}
    with st.container(horizontal=True, vertical_alignment="center"):
        st.download_button("Download .docx", to_docx(resume), file_name=file_stem(resume) + ".docx",
                           icon=":material/download:", on_click=_save_to_repo, args=(posting, resume),
                           mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                           help="Also saves it to Saved resumes")
        st.download_button("Download .md", to_markdown(resume), file_name=file_stem(resume) + ".md",
                           mime="text/markdown", on_click=_save_to_repo, args=(posting, resume),
                           help="Also saves it to Saved resumes")
        st.button("Saved" if already else "Save to repository", key="repo_save", disabled=already,
                  icon=":material/bookmark_added:" if already else ":material/bookmark_add:",
                  on_click=_save_to_repo, args=(posting, resume),
                  help="This resume, for this posting, is in Saved resumes" if already else
                  "Keep it in Saved resumes without downloading it")
        st.space("stretch")
        view = keep("gen_view", ui.tabs(["Preview", "Sources"], value=initial("gen_view", "Preview"), key="gen_view",
                                        variant="line", width="content"))

    if view == "Preview":
        if edits:
            st.caption(f"{len(edits)} part{'s' * (len(edits) != 1)} changed by hand for this posting. Changes "
                       "you did not save to the library last only for this session.")
        with st.container(key="paper"):
            paper_editable(resume, rkey, provider, {"verified", *allow})
    else:
        src = [{"n": i, "section": sec["heading"], "entry": e["title"], "bullet": bullet_text(b),
                "source": b["source"], "status": b["status"], "matched": ", ".join(b["matched"])}
               for i, (sec, e, b) in enumerate((sec, e, b) for sec in resume["sections"]
                                               for e in sec["entries"] for b in e["bullets"])]
        if src:
            ui.data_table(src, table_cols("bullet", "entry", "section", "source", "status", "matched"),
                          key="gen_sources", row_id="n", selection_mode="none", page_size=15)
        else:
            st.caption("This resume has no bullets.")


# ---------------------------------------------------------------- the repository of saved resumes
def _saved_date(rec: dict) -> str:
    return str(rec.get("saved_at", "")).replace("T", " ")[:16]


def _snippet(text: str, n: int = 150) -> str:
    t = " ".join(str(text).split())
    return t if len(t) <= n else t[:n].rstrip() + "…"


def _repo_path() -> str:
    return str(REPO_DIR.relative_to(ROOT)) if REPO_DIR.is_relative_to(ROOT) else str(REPO_DIR)


def _save_to_repo(posting: str, resume: dict) -> None:
    """Download/save callback: add the resume shown now to the repository."""
    try:
        save_resume(REPO_DIR, posting, resume, keywords)
    except OSError as e:
        st.session_state["_repo_err"] = str(e)
        return
    repo_data.clear()
    st.session_state["_repo_saved"] = True


def _load_saved(posting_key: str, entry_id: str) -> None:
    st.session_state.setdefault("loaded", {})[posting_key] = entry_id


def _unload(posting_key: str) -> None:
    st.session_state.setdefault("loaded", {}).pop(posting_key, None)


def _delete_saved(entry_id: str) -> None:
    try:
        delete_resume(REPO_DIR, entry_id)
    except OSError as e:
        st.session_state["_repo_err"] = str(e)
        return
    repo_data.clear()
    st.session_state.pop("sv_confirm", None)
    st.session_state["_repo_deleted"] = True


def _muted(text: str) -> None:
    """Small grey text that reads right-to-left when it is Hebrew."""
    st.html(f"<div class='rb-muted' dir='auto'>{html.escape(text)}</div>")


def saved_downloads(rec: dict, prefix: str) -> None:
    """Download buttons for a saved resume. They do not save it again."""
    stem = file_stem(rec["resume"])
    st.download_button("Download .docx", saved_docx(rec["id"], rec.get("saved_at", ""), rec["resume"]),
                       file_name=stem + ".docx", icon=":material/download:", on_click="ignore",
                       mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                       key=f"{prefix}_docx_{rec['id']}")
    st.download_button("Download .md", to_markdown(rec["resume"]), file_name=stem + ".md", mime="text/markdown",
                       on_click="ignore", key=f"{prefix}_md_{rec['id']}")


def suggestions_card(entries: list[dict], wanted: list[str], posting_key: str, loaded_id: str | None) -> None:
    """Saved resumes that fit this posting's keywords, with preview, download and load."""
    found = suggest(entries, set(wanted), keywords)
    if not found:
        return
    st.space("small")
    with st.container(border=True):
        st.markdown(f"#### Saved resumes for similar postings ({len(found)})")
        st.caption("From Saved resumes, ranked by how many of this posting's keywords each one covers.")
        for rec in found:
            title = rec.get("title") or "Untitled"
            with st.expander(f"{title} · saved {_saved_date(rec)} · covers {len(rec['matched'])} of "
                             f"{len(wanted)} posting keywords"):
                if rec["matched"]:
                    ui.badges([(k, "secondary") for k in rec["matched"]], key=f"sug_kw_{rec['id']}")
                field_label("Made for the posting")
                _muted(_snippet(rec.get("posting", "")))
                with st.container(horizontal=True, vertical_alignment="center"):
                    if rec["id"] == loaded_id:
                        st.button("In the editor", key=f"sug_load_{rec['id']}", disabled=True,
                                  icon=":material/edit_note:")
                    else:
                        st.button("Load into editor", key=f"sug_load_{rec['id']}", type="primary",
                                  icon=":material/edit_note:", on_click=_load_saved, args=(posting_key, rec["id"]),
                                  help="Edit this saved resume for the current posting instead of the generated one")
                    saved_downloads(rec, "sug")
                with st.container(border=True, height=420):
                    st.markdown(to_markdown(rec["resume"]))


def page_saved() -> None:
    page_header("Saved resumes", "Every resume you downloaded or saved on the Generate page, newest first.")
    if err := st.session_state.pop("_repo_err", None):
        notice("Could not change the repository", err, error=True, key="sv_err")
    if st.session_state.pop("_repo_deleted", False):
        st.toast("Deleted from the repository", icon=":material/delete:")
    entries = repo_entries()
    if not entries:
        notice("No saved resumes yet", "Download a resume, or click Save to repository, on the Generate page.")
        return
    capped = entries[:TABLE_ROW_LIMIT]
    ids = [r["id"] for r in capped]
    st.caption(f"{len(entries):,} saved resume{'s' * (len(entries) != 1)} in {_repo_path()}. "
               "Select a row to see it.")
    tkey = f"sv_tbl_{visit()}_" + hashlib.sha1("".join(ids).encode()).hexdigest()[:10]
    result = ui.data_table(
        [{"id": r["id"], "saved": _saved_date(r), "title": r.get("title", ""), "posting": _snippet(r.get("posting", ""), 90),
          "keywords": len(r.get("posting_keywords", []))} for r in capped],
        table_cols("saved", "title", "posting", "keywords"), key=tkey, row_id="id", selection_mode="single",
        selected_ids=once(tkey, [i for i in kept("sv_sel", [])[:1] if i in ids] or ids[:1]), page_size=10)
    keep("sv_sel", list(result.selected_ids))
    rec = next((r for r in capped if result.selected_ids and r["id"] == result.selected_ids[0]), None)
    if rec:
        saved_detail(rec)


def saved_detail(rec: dict) -> None:
    ss = st.session_state
    with st.container(border=True):
        with st.container(horizontal=True, vertical_alignment="center"):
            st.markdown(f"#### {rec.get('title') or 'Untitled'}")
            st.space("stretch")
            st.caption(f"Saved {_saved_date(rec)}")
        if rec.get("posting_keywords"):
            field_label(f"Posting keywords ({len(rec['posting_keywords'])})")
            ui.badges([(k, "secondary") for k in rec["posting_keywords"]], key=f"sv_kw_{rec['id']}")
        with st.expander("The job posting it was made for"):
            rtl_block(rec.get("posting", ""))
        with st.container(horizontal=True, vertical_alignment="center"):
            saved_downloads(rec, "sv")
            st.space("stretch")
            if ss.get("sv_confirm") == rec["id"]:
                st.button("Confirm delete", key=f"sv_confirm_{rec['id']}", type="primary", icon=":material/delete:",
                          on_click=_delete_saved, args=(rec["id"],))
                st.button("Cancel", key=f"sv_cancel_{rec['id']}", type="tertiary",
                          on_click=lambda: ss.pop("sv_confirm", None))
            else:
                st.button("Delete", key=f"sv_delete_{rec['id']}", type="tertiary", icon=":material/delete:",
                          on_click=lambda: ss.__setitem__("sv_confirm", rec["id"]))
        with st.container(border=True, height=560):
            st.markdown(to_markdown(rec["resume"]))


# ---------------------------------------------------------------- edit parts of the generated resume
def _flag(item: dict) -> str:
    return f" *[{item['status']}]*" if item["status"] != "verified" else ""


def _slot_key(posting_key: str, slot: str) -> str:
    return "ed_" + hashlib.sha1(f"{posting_key}|{slot}".encode()).hexdigest()[:10]


def paper_editable(resume: dict, posting_key: str, provider: str, statuses: set[str]) -> None:
    """The preview drawn piece by piece, with an edit button beside the summary and each bullet."""
    def editable(md: str, slot: str) -> None:
        ek = _slot_key(posting_key, slot)
        with st.container(horizontal=True, vertical_alignment="top", gap="small", key=f"pi_{ek}"):
            st.markdown(md, width="stretch")
            if st.button("", icon=":material/edit:", type="tertiary", key=f"{ek}_open",
                         help="Edit, swap for a similar part or rewrite with the LLM"):
                for k in [k for k in st.session_state if str(k).startswith(ek + "_") and k != f"{ek}_open"]:
                    del st.session_state[k]
                edit_dialog(slot, resume, posting_key, provider, statuses)

    st.markdown("\n".join([f"# {resume['name']}", " | ".join(resume["contact"]), "", f"**{resume['title']}**"]))
    if resume["summary"]["text"]:
        st.markdown(f"## {H_SUMMARY}")
        editable(resume["summary"]["text"] + _flag(resume["summary"]), SUMMARY_SLOT)
    for sec in resume["sections"]:
        st.markdown(f"## {sec['heading']}")
        for e in sec["entries"]:
            head = ([f"**{e['title']}**" + (f" | {e['dates']}" if e["dates"] else "")] if e["title"] else []) + \
                [f"{line}  " for line in e["lines"] if line]
            if head:
                st.markdown("\n".join(head))
            for b in e["bullets"]:
                editable(f"- {bullet_text(b)}{_flag(b)}", b["slot"])


def _load_into_editor(ek: str, item: dict) -> None:
    """Button callback: put a library part or an LLM rewrite into the editor and remember where it came from."""
    st.session_state[f"{ek}_label"] = item.get("label", "")
    st.session_state[f"{ek}_text"] = item["text"]
    st.session_state[f"{ek}_origin"] = {k: item.get(k, "") for k in ("label", "text", "source", "status")}


def _alt_card(ek: str, alt: dict, i: int, wanted: set[str]) -> None:
    with st.container(border=True, horizontal=True, vertical_alignment="center", gap="small"):
        with st.container(gap=None):
            st.markdown(bullet_text(alt))
            matched = ", ".join(alt["matched"]) or "no posting keywords"
            where = f" · {alt['entity']}" if alt.get("entity") else ""
            st.caption(f"{alt['status']} · {matched} · {alt['source']}{where}")
        st.button("Use", key=f"{ek}_use_{i}", on_click=_load_into_editor, args=(ek, alt), type="secondary")


def _library_target(source: str) -> tuple[str, dict | None]:
    """What "replace original" would overwrite: ("part", row), ("fact", fact) or ("", None)."""
    if source.startswith("part:"):
        r = by_source(rows, source)
        return ("part", r) if r else ("", None)
    if source.startswith("fact:"):
        fid = source.removeprefix("fact:")
        for kind in ENTITY_KINDS:
            for e in (profile or {}).get(kind, []):
                for f in e.get("facts", []):
                    if f["id"] == fid:
                        return "fact", f
    return "", None


@st.dialog("Edit part", width="large")
def edit_dialog(slot: str, resume: dict, posting_key: str, provider: str, statuses: set[str]) -> None:
    ss = st.session_state
    found = next((x for x in resume_slots(resume) if x["slot"] == slot), None)
    if found is None:
        st.caption("This part is no longer in the resume.")
        return
    item, ek, is_summary = found["item"], _slot_key(posting_key, slot), found["kind"] == "summary"
    edits = ss["edits"][posting_key]
    wanted = set(resume["wanted"])
    ss.setdefault(f"{ek}_label", item.get("label", ""))
    ss.setdefault(f"{ek}_text", item["text"])
    ss.setdefault(f"{ek}_origin", {k: item.get(k, "") for k in ("label", "text", "source", "status")})
    orig = edits.get(slot, {}).get("orig") or item["source"]

    st.markdown(f"**{found['entry'] or 'Professional summary'}**")
    st.caption(f"Now: {item['source']} · {item['status']}")

    # ---- editor
    if not is_summary:
        st.text_input("Bold lead-in (optional)", key=f"{ek}_label", placeholder="e.g. SQL Systems Support")
    st.text_area("Text", key=f"{ek}_text", height=150 if is_summary else 90)
    label, text = ss[f"{ek}_label"].strip() if not is_summary else "", ss[f"{ek}_text"].strip()
    got = set(tag_keywords(f"{label} {text}", keywords))
    hits = sorted(got & wanted)
    fills = sorted(got & set(resume["gaps"]))
    st.caption(f"Posting keywords in this text ({len(hits)}): {', '.join(hits) or 'none'}"
               + (f". Would fill a gap: {', '.join(fills)}" if fills else ""))

    lib_tab, ai_tab = st.tabs(["Similar parts in the library", "Rewrite with the LLM"])
    with lib_tab:
        wide = st.toggle("Also show unconfirmed and unreviewed parts", key=f"{ek}_wide")
        allowed = statuses | ({"unconfirmed", "unreviewed"} if wide else set())
        same, other = alternatives(resume, slot, rows, profile, keywords, statuses=allowed, limit=6)
        if same:
            st.caption("Same " + ("resume section" if is_summary else "job, project or service") +
                       ", best keyword match first.")
            for i, alt in enumerate(same):
                _alt_card(ek, alt, i, wanted)
        else:
            st.caption("No other part with an allowed status covers this entry.")
        if other:
            with st.expander(f"From other entries ({len(other)}): for wording only, the claims belong elsewhere"):
                for i, alt in enumerate(other):
                    _alt_card(ek, alt, 100 + i, wanted)
    with ai_tab:
        instruction = st.text_input("Instruction (optional)", key=f"{ek}_instr",
                                    placeholder="e.g. shorter, lead with Python, stress automation")
        st.caption(f"Sends the text above, the verified facts of this {'profile' if is_summary else 'entry'}, "
                   f"evidenced skills and the posting's keyword names to {provider}. Not the posting or contact "
                   "details. Change the provider in the Summary card.")
        if st.button("Write 3 versions", key=f"{ek}_rewrite", icon=":material/auto_awesome:"):
            load_env_file(ROOT / ".env")
            try:
                with st.spinner("Rewriting"):
                    ss[f"{ek}_ai"], _usage = rewrite_part(
                        make_client(provider), profile, kind="summary" if is_summary else "bullet",
                        entity_id=found["entity"], text=bullet_text({"label": label, "text": text}),
                        wanted=resume["wanted"], instruction=instruction, cache=JsonlCache(LLM_CACHE))
            except LLMUnavailable as e:
                notice("The LLM is not set up", str(e), error=True, key=f"{ek}_llm_err")
            except Exception as e:  # network, quota, malformed reply
                notice("The LLM call failed", str(e), error=True, key=f"{ek}_llm_fail")
        for i, v in enumerate(ss.get(f"{ek}_ai", [])):
            vk = set(tag_keywords(v, keywords)) & wanted
            _alt_card(ek, {"label": "", "text": v, "source": "llm", "status": "llm", "matched": sorted(vk)},
                      200 + i, wanted)

    # ---- actions
    st.divider()
    o = ss[f"{ek}_origin"]
    unchanged = (label, text) == (o["label"].strip(), o["text"].strip())
    source, status = (o["source"], o["status"]) if unchanged else ("edited", "edited")
    # "original" is what the resume shows now when that came from the library or profile, else what was generated
    kind, target = _library_target(item["source"] if item["source"].startswith(("part:", "fact:")) else orig)
    if target and bullet_text({"label": label, "text": text}) == bullet_text(target):
        kind, target = "", None  # nothing to replace with
    verified = st.toggle("Mark verified when saving to the library (I vouch for it)", value=True,
                         key=f"{ek}_verified", help="Off saves it as unreviewed; the next --llm rebuild fact-checks it.")
    with st.container(horizontal=True):
        apply = st.button("Apply", key=f"{ek}_apply", type="primary", disabled=not text,
                          help="Use this text in this resume only")
        add = st.button("Apply and add to library", key=f"{ek}_add", disabled=not text,
                        help="Save it as a new part of this entry")
        replace = st.button("Apply and replace original", key=f"{ek}_replace", disabled=not (text and target),
                            help=("Replace the profile fact's text (a backup is kept)" if kind == "fact" else
                                  "Retire the original part and put this one in its place") if target else
                            "The text did not come from the library or the profile")
        st.space("stretch")
        revert = st.button("Revert to generated", key=f"{ek}_revert", type="tertiary", disabled=slot not in edits)
    if target:
        st.caption(f"Original: {kind} {target.get('part_id') or target.get('id')}: {target['text'][:120]}")

    if revert:
        edits.pop(slot, None)
        st.rerun()
    if not (apply or add or replace):
        return
    record = {"label": label, "text": text, "source": source, "status": status, "orig": orig}
    try:
        if add or (replace and kind == "part"):
            section = (target or {}).get("section") if kind == "part" else \
                "summary" if is_summary else ENTITY_KINDS.get(find_entity(profile, found["entity"])[0], "exp_bullet")
            facts = [target["id"]] if kind == "fact" else list((target or {}).get("profile_facts", []))
            claim = target["id"] if kind == "fact" else (target or {}).get("claim_group", "")
            part = new_part(section or "exp_bullet", "" if is_summary else found["entity"], label, text, got,
                            status="verified" if verified else None, profile_facts=facts, claim_group=claim)
            if replace:
                replace_part(CUSTOM_JSON, PARTS_CSV, rows, target["part_id"], part)
            else:
                add_part(CUSTOM_JSON, PARTS_CSV, rows, part)
            record.update(source=f"part:{part['part_id']}", status=part["status"])
        elif replace:  # a profile fact: rewrite its text, keep its id and status
            new_profile = copy.deepcopy(profile)
            fact = next(f for k in ENTITY_KINDS for e in new_profile.get(k, []) for f in e.get("facts", [])
                        if f["id"] == target["id"])
            fact["text"] = bullet_text({"label": label, "text": text})
            save_profile(PROFILE_JSON, new_profile)
            record.update(source=f"fact:{fact['id']}", status=fact["status"])
    except (OSError, ValueError) as e:
        notice("Could not save", str(e), error=True, key=f"{ek}_save_err")
        return
    edits[slot] = record
    st.rerun()


# ---------------------------------------------------------------- match a posting
def page_match() -> None:
    page_header("Match parts", "Pick the resume sentences that fit a posting and collect them into a draft.")
    posting, posting_key = posting_card()
    if missing_parts_notice():
        return
    detected = tag_keywords(posting, keywords) if posting.strip() else []

    wkey = f"wanted:{posting_key}"
    wanted = keep(wkey, ui.combobox("Keywords to match", [k.name for k in keywords], value=initial(wkey, detected),
                                    selection_mode="multiple", key=wkey.replace(":", "_"),
                                    placeholder="Add keywords", empty_message="No keyword by that name."))
    st.caption("Found in the posting automatically. Add or remove keywords by hand.")
    f1, f2, f3 = st.columns([4, 1, 1], vertical_alignment="bottom")
    with f1:
        field_label("Allowed statuses")
        statuses = keep("m_status", ui.toggle_group(STATUSES, value=initial("m_status", ["verified"]),
                                                    key="m_status", label="Allowed statuses"))
    with f2:
        field_label("Languages")
        langs = keep("m_lang", ui.toggle_group(["en", "he"], value=initial("m_lang", ["en"]), key="m_lang",
                                               label="Languages"))
    with f3.popover("Options", icon=":material/tune:", width="stretch"):
        per_section = keep("m_per", ui.number_input("Max parts per section", initial("m_per", 15), min_value=1,
                                                    max_value=200, key="m_per"))
        one_per_claim = keep("m_one", ui.switch("One version per claim", initial("m_one", True), key="m_one"))
        st.caption("Paraphrases of the same claim show only their best-scoring version.")

    st.space("small")
    left, right = st.columns([2, 1], gap="large")
    with left:
        if not wanted:
            if posting.strip():
                notice("No dictionary keywords in this posting", "Add some by hand above.")
            else:
                notice("Paste a job posting or add keywords", "Matching parts appear here.")
        else:
            gaps = coverage_gaps(rows, set(wanted), set(statuses))
            if gaps:
                notice("No part with an allowed status covers these", ", ".join(gaps), error=True)
            if not index.empty:
                with st.expander(f"How well the profile covers {len(wanted)} keywords"):
                    info = index[index["keyword"].isin(wanted)][
                        ["keyword", "category", "profile_tier", "n_verified", "n_parts"]]
                    ui.table(info, key="m_cover")

            ranked = rank_parts(rows, set(wanted), statuses=set(statuses), langs=set(langs),
                                one_per_claim=one_per_claim)
            sections = sorted({r["section"] for r in ranked}, key=section_rank)
            if not sections:
                st.caption("No part matches these keywords and filters.")
            else:
                totals = {s: sum(r["section"] == s for r in ranked) for s in sections}
                default = initial("m_sec") if initial("m_sec") in sections else max(sections, key=totals.get)
                sec = keep("m_sec", ui.select(f"Section ({len(ranked)} matching parts)", sections, value=default,
                                              format_func=lambda s: f"{section_label(s)} ({totals[s]})",
                                              key="m_sec"))
                picked = set(st.session_state.picked)
                sec_rows = [r for r in ranked if r["section"] == sec][: int(per_section)]
                ids = [r["part_id"] for r in sec_rows]
                tkey = f"m_tbl_{visit()}_{st.session_state.get('pick_gen', 0)}_" + \
                    hashlib.sha1("".join(ids).encode()).hexdigest()[:10]
                result = ui.data_table(
                    [{"part_id": r["part_id"], "part": part_label(r), "matched": ", ".join(r["matched"]),
                      "score": r["score"], "uses": r["uses"], "entity": r["entity"], "status": r["status"]}
                     for r in sec_rows],
                    table_cols("part", "matched", "score", "status", "entity", "uses"), key=tkey,
                    row_id="part_id", selection_mode="multiple",
                    selected_ids=once(tkey, [i for i in ids if i in picked]),
                    page_size=10)
                picked = (picked - set(ids)) | set(result.selected_ids)
                old = st.session_state.picked
                st.session_state.picked = [i for i in old if i in picked] + sorted(picked - set(old))
                st.caption("Tick parts to add them to the draft. Picks stay when you change the posting, the "
                           "filters or the section.")

    with right:
        draft_card()


def draft_card() -> None:
    parts = [by_id[i] for i in st.session_state.picked if i in by_id]
    with st.container(border=True):
        with st.container(horizontal=True, vertical_alignment="center"):
            st.markdown("#### Draft")
            st.space("stretch")
            status_badges(f"{len(parts)} part{'s' * (len(parts) != 1)}", key="draft_count")
        if not parts:
            st.caption("Nothing picked yet. Tick parts in the table to add them here.")
            return
        text = draft_text(parts)
        with st.container(height=460, border=False):
            rtl_block(text)
        with st.container(horizontal=True, vertical_alignment="center"):
            st.download_button("Download .md", text, file_name="resume_draft.md", mime="text/markdown",
                               icon=":material/download:")
            if ui.button("Clear draft", variant="ghost", key="draft_clear"):
                st.session_state.picked = []
                st.session_state.pick_gen = st.session_state.get("pick_gen", 0) + 1
                st.rerun()


# ---------------------------------------------------------------- browse parts
def page_parts() -> None:
    page_header("Parts", "Every summary, bullet, project and skills line found in your resumes.")
    if missing_parts_notice():
        return

    def multi(title: str, options, name: str):
        return keep(name, ui.combobox(title, options, value=[v for v in initial(name, []) if v in options],
                                      selection_mode="multiple", key=name, placeholder="Any"))

    f1, f2, f3 = st.columns([2, 1, 1])
    with f1:
        search = keep("b_search", ui.input("Search", initial("b_search", ""), type="search", key="b_search",
                                           placeholder="Words in the part text"))
    with f2:
        f_status = multi("Status", list(STATUSES), "b_status")
    with f3:
        f_section = multi("Section", sorted({r["section"] for r in rows}, key=section_rank), "b_section")
    f4, f5, f6, f7 = st.columns([1, 1, 2, 1], vertical_alignment="bottom")
    with f4:
        f_entity = multi("Entity", sorted({r["entity"] for r in rows if r["entity"]}), "b_entity")
    with f5:
        f_track = multi("Track", sorted({t for r in rows for t in r["tracks"]}), "b_track")
    with f6:
        f_kw = multi("Has all keywords", [k.name for k in keywords], "b_kw")
    with f7:
        field_label("Language")
        f_lang = keep("b_lang", ui.toggle_group(["en", "he"], value=initial("b_lang", []), key="b_lang",
                                                label="Language"))

    needle = search.casefold().strip()
    shown = [r for r in rows
             if (not needle or needle in part_label(r).casefold())
             and (not f_status or r["status"] in f_status)
             and (not f_section or r["section"] in f_section)
             and (not f_entity or r["entity"] in f_entity)
             and (not f_track or set(f_track) & set(r["tracks"]))
             and (not f_lang or r["lang"] in f_lang)
             and set(f_kw) <= set(r["keywords"])]
    capped = shown[:TABLE_ROW_LIMIT]
    st.caption(f"{len(shown):,} of {len(rows):,} parts. Select a row to see its details."
               + (f" Showing the first {TABLE_ROW_LIMIT:,}; narrow the filters to see the rest."
                  if len(shown) > TABLE_ROW_LIMIT else ""))
    ids = [r["part_id"] for r in capped]
    tkey = f"b_tbl_{visit()}_" + hashlib.sha1("".join(ids).encode()).hexdigest()[:10]
    result = ui.data_table(
        [{"part_id": r["part_id"], "part": part_label(r), "section": section_label(r["section"]),
          "entity": r["entity"], "status": r["status"], "uses": r["uses"], "lang": r["lang"],
          "keywords": ", ".join(r["keywords"])} for r in capped],
        table_cols("part", "section", "entity", "status", "uses", "lang", "keywords"), key=tkey, row_id="part_id",
        selection_mode="single", selected_ids=once(tkey, [i for i in kept("b_sel", [])[:1] if i in ids]),
        page_size=15)
    keep("b_sel", list(result.selected_ids))
    if result.selected_ids:
        part_detail(by_id[result.selected_ids[0]])


def part_detail(r: dict) -> None:
    with st.container(border=True):
        with st.container(horizontal=True, vertical_alignment="center"):
            st.markdown(f"#### {section_label(r['section'])}" + (f" at {r['entity']}" if r["entity"] else ""))
            st.space("stretch")
            status_badges(r["status"], r["lang"], key=f"b_badges_{r['part_id']}")
        rtl_block(part_label(r))
        if r["status_note"]:
            st.caption(r["status_note"])
        a, b = st.columns(2)
        a.markdown(f"**Keywords**  \n{', '.join(r['keywords']) or 'None'}")
        a.markdown(f"**Profile facts**  \n{', '.join(r['profile_facts']) or 'None'}")
        a.markdown(f"**Claim group**  \n{r['claim_group'] or 'None'}")
        b.markdown(f"**Used in {r['uses']} resume{'s' * (r['uses'] != 1)}**  \n{r['first_seen']} to {r['last_seen']}")
        b.markdown(f"**Tracks**  \n{', '.join(r['tracks']) or 'None'}")
        b.markdown(f"**Part id**  \n`{r['part_id']}`")
        with st.expander(f"Source files ({len(r['sources'])})"):
            for s in r["sources"]:
                st.text(s)
        if r["part_id"] in st.session_state.picked:
            st.caption("This part is in the draft on the Match page.")
        elif ui.button("Add to draft", key=f"b_add_{r['part_id']}"):
            st.session_state.picked.append(r["part_id"])
            st.rerun()


# ---------------------------------------------------------------- keywords
def page_keywords() -> None:
    page_header("Keywords", "The keyword dictionary and how much evidence the profile has for each one.")
    if index.empty:
        notice("No keyword index yet", "Rebuild the tables on the Rebuild page first.")
        return
    m1, m2, m3 = st.columns(3)
    with m1:
        ui.metric_card("Keywords", f"{len(index):,}", description="In the dictionary", key="k_total")
    with m2:
        ui.metric_card("Backed by verified parts", f"{int((index['n_verified'] > 0).sum()):,}",
                       description="At least one verified sentence", key="k_backed")
    with m3:
        ui.metric_card("No verified evidence", f"{int((index['n_verified'] == 0).sum()):,}",
                       description="Postings asking for these show gaps", key="k_gaps")

    k1, k2 = st.columns([1, 2])
    with k1:
        cat_options = [c for c in CATEGORIES if c in set(index["category"])]
        cats = keep("k_cat", ui.combobox("Category", cat_options,
                                         value=[c for c in initial("k_cat", []) if c in cat_options],
                                         selection_mode="multiple", key="k_cat", placeholder="Any"))
    with k2:
        q = keep("k_q", ui.input("Search", initial("k_q", ""), type="search", key="k_q",
                                 placeholder="Keyword or alias"))
    kdf = index
    if cats:
        kdf = kdf[kdf["category"].isin(cats)]
    if q.strip():
        ql = q.casefold().strip()
        kdf = kdf[kdf["keyword"].str.casefold().str.contains(ql, regex=False)
                  | kdf["aliases"].str.casefold().str.contains(ql, regex=False)]
    st.caption(f"{len(kdf):,} keywords")
    ui.data_table(kdf.drop(columns=["verified_part_ids"]).to_dict("records"),
                  table_cols("keyword", "category", "profile_tier", "n_verified", "n_parts", "n_resumes", "aliases"),
                  key="k_table", row_id="keyword", selection_mode="none", page_size=20)


# ---------------------------------------------------------------- view and edit the profile
SECTION_TITLES = {"basics": "Basics", "skillInventory": "Skill inventory", "softSkills": "Soft skills",
                  "targetTracks": "Target tracks", "meta": "Meta"}
COLUMN_CHOICES = {"status": FACT_STATUSES, "tier": SKILL_TIERS}
LONG_TEXT = 90


def section_title(key: str) -> str:
    return SECTION_TITLES.get(key) or re.sub(r"(?<!^)(?=[A-Z])", " ", key).capitalize()


def _long(v) -> bool:
    return isinstance(v, str) and (len(v) > LONG_TEXT or "\n" in v)


def _height(text: str) -> int:
    return max(68, min(320, 26 * (text.count("\n") + 1 + len(text) // 110)))


class ProfileEditor:
    """Renders any JSON value as widgets and returns the edited value.

    Field widgets are native Streamlit so Hebrew reads right-to-left and tables stay editable. Widget keys include
    a generation number: bumping it makes every widget start again from the draft, which is how adding/removing
    entries, switching sections, saving and discarding take effect.
    """

    def __init__(self, gen: int):
        self.gen = gen
        self.errors: list[str] = []
        self.actions: list[tuple[str, tuple, int | None]] = []

    def key(self, path: tuple, suffix: str = "") -> str:
        return f"pf{self.gen}:" + "/".join(map(str, path)) + suffix

    def value(self, label: str, v, path: tuple, boxed: bool):
        if isinstance(v, dict):
            return self.mapping(v, path, boxed)
        if isinstance(v, list):
            return self.sequence(label, v, path, boxed)
        return self.scalar(label, v, path)

    def scalar(self, label: str, v, path: tuple):
        k = self.key(path)
        if isinstance(v, bool):
            return st.checkbox(label, v, key=k)
        if isinstance(v, int):
            return int(st.number_input(label, value=v, step=1, key=k))
        if isinstance(v, float):
            return float(st.number_input(label, value=v, step=0.01, format="%.2f", key=k))
        if _long(v):
            return st.text_area(label, v, key=k, height=_height(v))
        s = st.text_input(label, v or "", key=k)
        return None if v is None and not s else s

    def mapping(self, d: dict, path: tuple, boxed: bool) -> dict:
        out = {}
        short = [k for k, v in d.items() if not isinstance(v, (dict, list)) and not _long(v)]
        for i in range(0, len(short), 3):
            for col, k in zip(st.columns(3), short[i:i + 3]):
                with col:
                    out[k] = self.scalar(k, d[k], (*path, k))
        for k, v in d.items():
            if k in out:
                continue
            if isinstance(v, dict):
                st.markdown(f"**{k}**")
                with st.container(border=True):
                    out[k] = self.mapping(v, (*path, k), True)
            else:
                out[k] = self.value(k, v, (*path, k), boxed)
        return {k: out[k] for k in d}

    def sequence(self, label: str, v: list, path: tuple, boxed: bool) -> list:
        if all(isinstance(x, str) and "\n" not in x for x in v):
            text = "\n".join(v)
            got = st.text_area(f"{label} (one per line)", text, key=self.key(path), height=_height(text))
            return [ln.strip() for ln in got.splitlines() if ln.strip()]
        if is_table(v):
            return self.table(label, v, path)
        if all(isinstance(x, dict) for x in v):
            return self.entries(label, v, path, boxed)
        return self.raw(label, v, path)

    def table(self, label: str, v: list[dict], path: tuple) -> list[dict]:
        cols, list_cols, _ = table_columns(v)
        config = {}
        for c in cols:
            if c in COLUMN_CHOICES:
                opts = list(dict.fromkeys([*COLUMN_CHOICES[c], *(r[c] for r in v if r.get(c))]))
                config[c] = st.column_config.SelectboxColumn(c, options=opts)
            elif c in list_cols:
                config[c] = st.column_config.TextColumn(c, help="Separate items with ;")
            elif c in ("text", "evidence", "url", "decision"):
                config[c] = st.column_config.TextColumn(c, width="large")
        st.caption(f"{label}, {len(v)} row{'s' * (len(v) != 1)}. Add rows at the bottom; select rows to delete them.")
        edited = st.data_editor(pd.DataFrame(to_table_rows(v), columns=cols), key=self.key(path),
                                num_rows="dynamic", hide_index=True, width="stretch", column_config=config,
                                height=560 if len(path) == 1 and len(v) > 15 else "auto")
        return from_table_rows(list(zip(edited.index.tolist(), edited.to_dict("records"))), v)

    def entries(self, label: str, v: list[dict], path: tuple, boxed: bool) -> list[dict]:
        if len(path) > 1:
            st.markdown(f"**{label}**")
        out = []
        for i, e in enumerate(v):
            title = entry_title(e, f"{label} {i + 1}")
            with st.container(border=True) if boxed else st.expander(title):
                if boxed:
                    st.markdown(f"*{title}*")
                out.append(self.mapping(e, (*path, i), True))
                if ui.button("Remove this entry", variant="ghost", size="sm", key=self.key(path, f"#rm{i}")):
                    self.actions.append(("remove", path, i))
        if ui.button(f"Add {'entry' if len(path) == 1 else label + ' entry'}", variant="outline", size="sm",
                     key=self.key(path, "#add")):
            self.actions.append(("add", path, None))
        return out

    def raw(self, label: str, v, path: tuple):
        text = json.dumps(v, indent=2, ensure_ascii=False)
        got = st.text_area(f"{label} (JSON)", text, key=self.key(path), height=_height(text))
        try:
            return json.loads(got)
        except json.JSONDecodeError as e:
            self.errors.append(f"{label}: not valid JSON ({e})")
            return v


def apply_action(data: dict, action: tuple) -> None:
    kind, path, i = action
    target = data
    for p in path:
        target = target[p]
    if kind == "remove":
        del target[i]
    else:
        target.append(blank_like(target[0]) if target else {})


def _keep_edits() -> None:
    """Switching mode or section: carry the unsaved edits across and rebuild the widgets."""
    st.session_state.pf_draft = copy.deepcopy(st.session_state.pf_edited)
    st.session_state.pf_gen += 1


def page_profile() -> None:
    page_header("Profile", "The facts every resume is built from. Statuses and skill tiers decide which parts "
                           "count as verified.")
    if profile is None:
        notice("No profile found", f"Expected it at {PROFILE_JSON.relative_to(ROOT)}.", error=True)
        return
    ss = st.session_state
    if "pf_base" not in ss or (ss.pf_base != profile and ss.pf_draft == ss.pf_base):
        ss.pf_base, ss.pf_draft = copy.deepcopy(profile), copy.deepcopy(profile)
        ss.pf_gen = ss.get("pf_gen", 0) + 1
    draft, editor = ss.pf_draft, ProfileEditor(ss.pf_gen)

    bar = st.container()
    mode = keep("pf_mode", ui.tabs(["Form", "Raw JSON"], value=initial("pf_mode", "Form"), key="pf_mode",
                                   on_change=_keep_edits, width="content"))
    if mode == "Form":
        keys = [k for k in draft if k != "$schema"]
        current = initial("pf_section") if initial("pf_section") in keys else keys[0]
        nav, body = st.columns([1, 4], gap="large")
        with nav:
            section = keep("pf_section", ui.tabs(keys, value=current, format_func=section_title, key="pf_section",
                                                 orientation="vertical", variant="line", on_change=_keep_edits))
        edited = {k: draft[k] for k in draft}
        with body:
            st.markdown(f"#### {section_title(section)}")
            edited[section] = editor.value(section_title(section), draft[section], (section,), boxed=False)
    else:
        text = json.dumps(draft, indent=2, ensure_ascii=False)
        got = st.text_area("Profile JSON", text, key=editor.key(("raw",)), height=640, label_visibility="collapsed")
        try:
            edited = json.loads(got)
        except json.JSONDecodeError as e:
            editor.errors.append(f"Not valid JSON: {e}")
            edited = draft
    ss.pf_edited = edited

    if editor.actions:
        for a in editor.actions:
            apply_action(edited, a)
        ss.pf_draft, ss.pf_gen = copy.deepcopy(edited), ss.pf_gen + 1
        st.rerun()

    problems = editor.errors + validate_profile(edited)
    dirty = edited != ss.pf_base
    with bar:
        with st.container(horizontal=True, vertical_alignment="center"):
            save = ui.button("Save profile", key="pf_save", disabled=not dirty or bool(problems))
            discard = ui.button("Discard changes", variant="outline", key="pf_discard", disabled=not dirty)
            if dirty:
                ui.badge("Unsaved changes", variant="secondary", key="pf_dirty")
        st.caption(f"Saving writes {PROFILE_JSON.relative_to(ROOT)} and keeps the previous version in "
                   "profile/backups/. Rebuild the tables after changing fact statuses or skill tiers.")
        if flash := ss.pop("pf_flash", None):
            notice(*flash)
        if ss.pf_base != profile:
            notice("The profile file changed on disk while you were editing",
                   "Saving overwrites that change. Discard loads it.", error=True)
        if problems:
            notice("Fix these before saving", "\n".join(problems), error=True)
    if save:
        backup = save_profile(PROFILE_JSON, edited)
        ss.pf_flash = ("Profile saved", f"Previous version: {backup.relative_to(ROOT)}" if backup else None)
    if save or discard:
        del ss["pf_base"]
        st.rerun()


# ---------------------------------------------------------------- rebuild
def page_rebuild() -> None:
    page_header("Rebuild", "Re-read the resumes in reference material/ and rewrite the parts and keyword tables.")
    if rows:
        counts = pd.Series([r["status"] for r in rows]).value_counts().reindex(STATUSES, fill_value=0)
        for line in (STATUSES[:3], STATUSES[3:]):
            for col, status in zip(st.columns(3), line):
                with col:
                    ui.metric_card(status.capitalize(), f"{int(counts[status]):,}",
                                   description=f"{counts[status] / len(rows):.0%} of {len(rows):,} parts",
                                   key=f"rb_{status}")
    ui.card(title="Offline and free",
            content="Rebuilding uses cached LLM verdicts only, so nothing is sent anywhere. To fact-check new parts "
                    "with the LLM, run tools/build_components.py --llm from a terminal (see components/README.md).",
            key="rb_card")
    with st.container(horizontal=True):
        rebuild = ui.button("Rebuild tables", key="rb_run")
        estimate = ui.button("Estimate LLM cost", variant="outline", key="rb_estimate")
    action = [] if rebuild else ["--estimate"] if estimate else None
    if action is not None:
        with st.spinner("Running build_components.py"):
            proc = subprocess.run([sys.executable, str(ROOT / "tools" / "build_components.py"), *action],
                                  cwd=ROOT, capture_output=True, text=True)
        if not action and proc.returncode == 0:
            st.cache_data.clear()
            st.cache_resource.clear()
        title = ("Tables rebuilt and reloaded" if not action else "Estimate ready") if proc.returncode == 0 \
            else f"build_components.py failed with exit code {proc.returncode}"
        notice(title, error=proc.returncode != 0)
        st.code((proc.stdout + proc.stderr).strip() or "(no output)", language=None)


# ---------------------------------------------------------------- navigation
pages = {
    "Tailor": [st.Page(page_generate, title="Generate resume", icon=":material/description:", default=True,
                       url_path="generate"),
               st.Page(page_match, title="Match parts", icon=":material/checklist:", url_path="match"),
               st.Page(page_saved, title="Saved resumes", icon=":material/inventory_2:", url_path="saved")],
    "Library": [st.Page(page_parts, title="Parts", icon=":material/format_list_bulleted:", url_path="parts"),
                st.Page(page_keywords, title="Keywords", icon=":material/sell:", url_path="keywords"),
                st.Page(page_profile, title="Profile", icon=":material/person:", url_path="profile"),
                st.Page(page_rebuild, title="Rebuild", icon=":material/refresh:", url_path="rebuild")],
}
nav = st.navigation(pages)
on_page(nav.url_path)
with st.sidebar:
    st.html(f"<div class='rb-brand'>Resume Builder</div>"
            f"<div class='rb-muted'>{len(rows):,} parts, {len(keywords):,} keywords, "
            f"{len(repo_entries()):,} saved resumes<br>"
            f"{'Profile loaded' if profile else 'No profile yet'}</div>")
    dark_mode_toggle([pg.url_path for group in pages.values() for pg in group], nav.url_path, APP_STATE)
nav.run()
