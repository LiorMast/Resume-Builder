"""Streamlit GUI: generate a tailored resume, match a posting to parts, browse parts and keywords, edit the
profile, rebuild.

Run:  .venv/bin/streamlit run tools/gui.py
"""
from __future__ import annotations

import copy
import hashlib
import html
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from tools.generate import bullet_text, file_stem, generate_resume, to_docx, to_markdown  # noqa: E402
from tools.keywords import CATEGORIES, load_keywords, tag_keywords  # noqa: E402
from tools.llm import JsonlCache, LLMUnavailable, load_env_file, make_client, write_summary  # noqa: E402
from tools.matching import SECTION_ORDER, coverage_gaps, draft_text, load_parts, rank_parts, section_rank  # noqa: E402
from tools.profile_edit import (FACT_STATUSES, SKILL_TIERS, blank_like, entry_title, from_table_rows,  # noqa: E402
                                is_table, save_profile, table_columns, to_table_rows, validate_profile)

COMPONENTS = ROOT / "components"
PARTS_CSV = COMPONENTS / "resume_parts.csv"
INDEX_CSV = COMPONENTS / "keyword_index.csv"
KEYWORDS_JSON = COMPONENTS / "keywords.json"
PROFILE_JSON = ROOT / "profile" / "lior_masturov_profile.json"
STATUSES = ("verified", "unconfirmed", "embellished", "unsupported", "incorrect", "unreviewed")

st.set_page_config(page_title="Resume Builder", layout="wide")
# Text boxes pick their direction from their content, so Hebrew reads right-to-left.
st.html("<style>.stTextInput input, .stTextArea textarea { unicode-bidi: plaintext; }</style>")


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


def rtl_block(text: str) -> None:
    """Render text so Hebrew lines read right-to-left."""
    st.html(f'<div dir="auto" style="white-space:pre-wrap">{html.escape(text)}</div>')


def part_label(r: dict) -> str:
    return f"{r['label']}: {r['text']}" if r.get("label") else r["text"]


rows = parts_data(_mtime(PARTS_CSV))
keywords = keyword_data(_mtime(KEYWORDS_JSON))
index = index_data(_mtime(INDEX_CSV))
profile = profile_data(_mtime(PROFILE_JSON))
by_id = {r["part_id"]: r for r in rows}
st.session_state.setdefault("picked", [])

st.title("Resume Builder")
if not rows:
    st.warning(f"No parts table at `{PARTS_CSV.relative_to(ROOT)}`. Use the **Rebuild** tab to create it.")

posting = st.text_area("Job posting", height=180, key="posting",
                       placeholder="Paste the job posting here (English or Hebrew)")
posting_key = hashlib.sha1(posting.encode()).hexdigest()[:10]

tab_gen, tab_match, tab_parts, tab_kw, tab_profile, tab_build = st.tabs(
    ["Generate resume", "Match parts", "Browse parts", "Keywords", "Profile", "Rebuild"])

# ---------------------------------------------------------------- generate a resume
with tab_gen:
    if profile is None:
        st.warning(f"No profile at `{PROFILE_JSON.relative_to(ROOT)}`; the generator needs it.")
    elif not posting.strip():
        st.info("Paste a job posting above to generate a tailored resume.")
    else:
        g1, g2, g3, g4 = st.columns(4)
        allow = g1.multiselect("Also allow sentences that are", ["unconfirmed", "unreviewed"],
                               help="By default only verified resume sentences and verified profile facts are used. "
                                    "Extra statuses are marked in the preview — check them before sending.")
        max_bullets = g2.number_input("Max bullets per job", 1, 10, 5)
        max_projects = g3.number_input("Projects", 1, max(1, len(profile.get("projects", []))),
                                       min(3, max(1, len(profile.get("projects", [])))))
        per_cat = g4.number_input("Skills per category", 2, 30, 8)
        resume = generate_resume(posting, profile, rows, keywords, statuses={"verified", *allow},
                                 max_bullets=int(max_bullets), max_projects=int(max_projects),
                                 skills_per_category=int(per_cat))

        st.markdown("**Posting keywords in the resume:** " +
                    (" ".join(f":green-badge[{k}]" for k in resume["matched"]) or "—"))
        if resume["gaps"]:
            st.markdown("**Not covered (no verified evidence):** " + " ".join(f":red-badge[{k}]" for k in resume["gaps"]))

        llm_summaries = st.session_state.setdefault("llm_summaries", {})
        with st.expander("Summary", expanded=True):
            s1, s2, s3 = st.columns([2, 1, 1])
            provider = s2.selectbox("LLM provider", ["gemini", "groq", "bedrock"], label_visibility="collapsed")
            if s3.button("Write summary with LLM", help="Sends only verified profile facts, evidenced skills and the "
                                                      "matched keyword names — not the posting or contact details."):
                load_env_file(ROOT / ".env")
                try:
                    with st.spinner("Asking the LLM …"):
                        text, _usage = write_summary(make_client(provider), profile, resume["wanted"],
                                                     JsonlCache(COMPONENTS / "llm_cache.jsonl"))
                    llm_summaries[posting_key] = text
                except LLMUnavailable as e:
                    st.error(str(e))
                except Exception as e:  # network, quota, malformed reply
                    st.error(f"The LLM call failed: {e}")
            use_llm = posting_key in llm_summaries and s1.toggle("Use the LLM summary", value=True)
            if use_llm:
                resume["summary"] = {"text": llm_summaries[posting_key], "source": "llm", "status": "llm"}
            else:
                s1.caption(f"Source: {resume['summary']['source']}")
            edited = st.text_area("Summary text (editable)", resume["summary"]["text"], height=120,
                                  key=f"summary_{posting_key}_{resume['summary']['source']}")
            resume["summary"]["text"] = edited

        d1, d2, _ = st.columns([1, 1, 4])
        d1.download_button("Download .docx", to_docx(resume), file_name=file_stem(resume) + ".docx", type="primary",
                           mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
        d2.download_button("Download .md", to_markdown(resume), file_name=file_stem(resume) + ".md",
                           mime="text/markdown")
        with st.container(border=True):
            st.markdown(to_markdown(resume, mark_unverified=True))
        with st.expander("Where each bullet came from"):
            src = [{"section": sec["heading"], "entry": e["title"], "bullet": bullet_text(b), "source": b["source"],
                    "status": b["status"], "matched": ", ".join(b["matched"])}
                   for sec in resume["sections"] for e in sec["entries"] for b in e["bullets"]]
            st.dataframe(pd.DataFrame(src), hide_index=True, width="stretch")

# ---------------------------------------------------------------- match a posting
with tab_match:
    detected = tag_keywords(posting, keywords) if posting.strip() else []
    with st.container():
        wanted = st.multiselect("Keywords to match", [k.name for k in keywords], default=detected,
                                key=f"wanted_{posting_key}",
                                help="Found in the posting automatically; add or remove keywords by hand.")
        c1, c2 = st.columns(2)
        statuses = c1.multiselect("Allowed statuses", STATUSES, default=["verified"])
        langs = c2.multiselect("Languages", ["en", "he"], default=["en"])
        c3, c4 = st.columns(2)
        one_per_claim = c3.checkbox("One version per claim", value=True,
                                    help="Paraphrases of the same claim show only their best-scoring version.")
        per_section = c4.number_input("Max parts per section", 1, 200, 15)

    if wanted:
        if not index.empty:
            info = index[index["keyword"].isin(wanted)][["keyword", "category", "profile_tier", "n_verified", "n_parts"]]
            with st.expander(f"{len(wanted)} keywords: how well the profile covers them", expanded=False):
                st.dataframe(info, hide_index=True, width="stretch")
        gaps = coverage_gaps(rows, set(wanted), set(statuses))
        if gaps:
            st.warning("No part with an allowed status covers: " + ", ".join(gaps))

        ranked = rank_parts(rows, set(wanted), statuses=set(statuses), langs=set(langs), one_per_claim=one_per_claim)
        sections = sorted({r["section"] for r in ranked}, key=section_rank)
        st.subheader(f"{len(ranked)} matching parts")
        st.caption("Tick parts to add them to the draft below. Picks are kept when you change the posting or filters.")
        picked = set(st.session_state.picked)
        for sec in sections:
            sec_rows = [r for r in ranked if r["section"] == sec][: int(per_section)]
            ids = [r["part_id"] for r in sec_rows]
            df = pd.DataFrame({
                "pick": [i in picked for i in ids],
                "part": [part_label(r) for r in sec_rows],
                "matched": [", ".join(r["matched"]) for r in sec_rows],
                "score": [r["score"] for r in sec_rows],
                "uses": [r["uses"] for r in sec_rows],
                "entity": [r["entity"] for r in sec_rows],
                "status": [r["status"] for r in sec_rows],
                "part_id": ids,
            })
            total = sum(r["section"] == sec for r in ranked)
            with st.expander(f"{sec} — {total} part{'s' * (total != 1)}", expanded=sec in ("summary", "exp_bullet",
                                                                                          "skills_line", "project_desc")):
                edited = st.data_editor(
                    df, hide_index=True, width="stretch", disabled=[c for c in df.columns if c != "pick"],
                    key=f"ed_{sec}_{hashlib.sha1(''.join(ids).encode()).hexdigest()[:10]}",
                    column_config={"pick": st.column_config.CheckboxColumn("✓", width="small"),
                                   "part": st.column_config.TextColumn(width="large")})
            now = set(edited.loc[edited["pick"], "part_id"])
            picked = (picked - set(ids)) | now
        old = st.session_state.picked
        st.session_state.picked = [i for i in old if i in picked] + sorted(picked - set(old))
    elif posting.strip():
        st.info("No dictionary keywords found in this posting. Add some by hand above.")

    st.divider()
    draft_parts = [by_id[i] for i in st.session_state.picked if i in by_id]
    st.subheader(f"Draft ({len(draft_parts)} parts)")
    if draft_parts:
        text = draft_text(draft_parts)
        rtl_block(text)
        d1, d2 = st.columns([1, 5])
        d1.download_button("Download .md", text, file_name="resume_draft.md", mime="text/markdown")
        if d2.button("Clear draft"):
            st.session_state.picked = []
            st.rerun()
    else:
        st.caption("Nothing picked yet.")

# ---------------------------------------------------------------- browse parts
with tab_parts:
    f1, f2, f3 = st.columns(3)
    search = f1.text_input("Search text")
    f_status = f2.multiselect("Status", STATUSES, key="b_status")
    f_section = f3.multiselect("Section", sorted({r["section"] for r in rows}, key=section_rank), key="b_section")
    f4, f5, f6, f7 = st.columns(4)
    f_entity = f4.multiselect("Entity", sorted({r["entity"] for r in rows if r["entity"]}), key="b_entity")
    f_track = f5.multiselect("Track", sorted({t for r in rows for t in r["tracks"]}), key="b_track")
    f_lang = f6.multiselect("Language", ["en", "he"], key="b_lang")
    f_kw = f7.multiselect("Has all keywords", [k.name for k in keywords], key="b_kw")

    needle = search.casefold().strip()
    shown = [r for r in rows
             if (not needle or needle in part_label(r).casefold())
             and (not f_status or r["status"] in f_status)
             and (not f_section or r["section"] in f_section)
             and (not f_entity or r["entity"] in f_entity)
             and (not f_track or set(f_track) & set(r["tracks"]))
             and (not f_lang or r["lang"] in f_lang)
             and set(f_kw) <= set(r["keywords"])]
    st.caption(f"{len(shown)} of {len(rows)} parts — select a row for details")
    table = pd.DataFrame([{"part_id": r["part_id"], "section": r["section"], "entity": r["entity"],
                           "part": part_label(r), "status": r["status"], "uses": r["uses"], "lang": r["lang"],
                           "keywords": ", ".join(r["keywords"])} for r in shown])
    event = st.dataframe(table, hide_index=True, width="stretch", height=420, on_select="rerun",
                         selection_mode="single-row",
                         column_config={"part": st.column_config.TextColumn(width="large")})
    sel = event.selection.rows if event else []
    if sel:
        r = shown[sel[0]]
        st.markdown(f"#### `{r['part_id']}` — {r['section']}" + (f" · {r['entity']}" if r["entity"] else ""))
        rtl_block(part_label(r))
        a, b = st.columns(2)
        a.markdown(f"**Status:** {r['status']}" + (f" — {r['status_note']}" if r["status_note"] else ""))
        a.markdown(f"**Keywords:** {', '.join(r['keywords']) or '—'}")
        a.markdown(f"**Profile facts:** {', '.join(r['profile_facts']) or '—'}")
        a.markdown(f"**Claim group:** {r['claim_group'] or '—'}")
        b.markdown(f"**Used in {r['uses']} resume(s)**, {r['first_seen']} → {r['last_seen']}")
        b.markdown(f"**Tracks:** {', '.join(r['tracks'])}")
        with b.expander("Source files"):
            for s in r["sources"]:
                st.text(s)
        if r["part_id"] in st.session_state.picked:
            st.caption("In the draft.")
        elif st.button("Add to draft"):
            st.session_state.picked.append(r["part_id"])
            st.rerun()

# ---------------------------------------------------------------- keywords
with tab_kw:
    if index.empty:
        st.info("No keyword index yet. Rebuild the tables first.")
    else:
        k1, k2 = st.columns([1, 2])
        cats = k1.multiselect("Category", [c for c in CATEGORIES if c in set(index["category"])])
        q = k2.text_input("Search keyword or alias")
        kdf = index
        if cats:
            kdf = kdf[kdf["category"].isin(cats)]
        if q.strip():
            ql = q.casefold().strip()
            kdf = kdf[kdf["keyword"].str.casefold().str.contains(ql, regex=False)
                      | kdf["aliases"].str.casefold().str.contains(ql, regex=False)]
        st.caption(f"{len(kdf)} keywords")
        st.dataframe(kdf.drop(columns=["verified_part_ids"]), hide_index=True, width="stretch", height=520,
                     column_config={"n_verified": st.column_config.ProgressColumn(
                         "n_verified", format="%d", min_value=0, max_value=int(index["n_verified"].max() or 1))})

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

    Widget keys include a generation number: bumping it makes every widget start again from the draft, which is
    how adding/removing entries, saving and discarding take effect.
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
        st.markdown(f"**{label}** · {len(v)} row{'s' * (len(v) != 1)}")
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
                if st.button("Remove this entry", key=self.key(path, f"#rm{i}")):
                    self.actions.append(("remove", path, i))
        if st.button(f"Add {'entry' if len(path) == 1 else label + ' entry'}", key=self.key(path, "#add")):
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
    """Switching between form and JSON: carry the unsaved edits across and rebuild the widgets."""
    st.session_state.pf_draft = copy.deepcopy(st.session_state.pf_edited)
    st.session_state.pf_gen += 1


with tab_profile:
    if profile is None:
        st.warning(f"No profile at `{PROFILE_JSON.relative_to(ROOT)}`.")
    else:
        ss = st.session_state
        if "pf_base" not in ss or (ss.pf_base != profile and ss.pf_draft == ss.pf_base):
            ss.pf_base, ss.pf_draft = copy.deepcopy(profile), copy.deepcopy(profile)
            ss.pf_gen = ss.get("pf_gen", 0) + 1
        draft, editor = ss.pf_draft, ProfileEditor(ss.pf_gen)

        bar = st.container()
        mode = st.radio("Edit as", ["Form", "Raw JSON"], horizontal=True, key="pf_mode", on_change=_keep_edits,
                        label_visibility="collapsed")
        if mode == "Form":
            keys = [k for k in draft if k != "$schema"]
            edited = {k: draft[k] for k in draft}
            for k, sub in zip(keys, st.tabs([section_title(k) for k in keys])):
                with sub:
                    edited[k] = editor.value(section_title(k), draft[k], (k,), boxed=False)
        else:
            text = json.dumps(draft, indent=2, ensure_ascii=False)
            got = st.text_area("Profile JSON", text, key=editor.key(("raw",)), height=640)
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
            b1, b2, b3 = st.columns([1, 1, 4], vertical_alignment="center")
            save = b1.button("Save profile", type="primary", disabled=not dirty or bool(problems))
            discard = b2.button("Discard changes", disabled=not dirty)
            b3.caption(("**Unsaved changes.** " if dirty else "") +
                       f"Saving writes `{PROFILE_JSON.relative_to(ROOT)}` and keeps a copy of the previous version "
                       "in `profile/backups/`. Fact statuses and skill tiers decide part statuses, so rebuild the "
                       "tables (Rebuild tab) after changing them.")
            if flash := ss.pop("pf_flash", None):
                st.success(flash)
            if ss.pf_base != profile:
                st.warning("The profile file changed on disk while you were editing. Saving overwrites that "
                           "change; Discard loads it.")
            if problems:
                st.error("Fix these before saving:\n\n" + "\n".join(f"- {p}" for p in problems))
        if save:
            backup = save_profile(PROFILE_JSON, edited)
            ss.pf_flash = "Profile saved." + (f" Previous version: `{backup.relative_to(ROOT)}`" if backup else "")
        if save or discard:
            del ss["pf_base"]
            st.rerun()

# ---------------------------------------------------------------- rebuild
with tab_build:
    if rows:
        counts = pd.Series([r["status"] for r in rows]).value_counts().reindex(STATUSES, fill_value=0)
        cols = st.columns(len(STATUSES))
        for col, (status, n) in zip(cols, counts.items()):
            col.metric(status, n)
    st.markdown("Rebuilding re-reads the resumes in `reference material/` and rewrites the CSVs using **cached** "
                "LLM verdicts only, so it is offline and free. To fact-check new parts with the LLM, run "
                "`tools/build_components.py --llm` from a terminal (see `components/README.md`).")
    b1, b2 = st.columns(2)
    action = None
    if b1.button("Rebuild tables (offline)", type="primary"):
        action = []
    if b2.button("Estimate LLM cost"):
        action = ["--estimate"]
    if action is not None:
        with st.spinner("Running build_components.py …"):
            proc = subprocess.run([sys.executable, str(ROOT / "tools" / "build_components.py"), *action],
                                  cwd=ROOT, capture_output=True, text=True)
        (st.success if proc.returncode == 0 else st.error)(f"Exit code {proc.returncode}")
        st.code((proc.stdout + proc.stderr).strip() or "(no output)", language=None)
        if not action:
            st.cache_data.clear()
            st.cache_resource.clear()
            st.caption("Tables reloaded.")
