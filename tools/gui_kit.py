"""Presentation helpers for tools/gui.py: stylesheet, headers, badges, notices and page-switch-safe state."""
from __future__ import annotations

import html
import json
import uuid
from typing import Any

import streamlit as st
import streamlit_shadcn_ui as ui

# Native widgets read Hebrew right-to-left, the page stays narrow enough to read, and the resume preview looks like
# the .docx it downloads as (Calibri-like face, ruled section headings, white sheet in both themes).
CSS = """
<style>
.stTextInput input, .stTextArea textarea { unicode-bidi: plaintext; }
/* Native fields: transparent with a border, like the shadcn inputs next to them. */
[data-testid="stTextAreaRootElement"], [data-testid="stTextInputRootElement"], [data-testid="stNumberInputContainer"],
[data-baseweb="textarea"], [data-baseweb="input"], [data-baseweb="base-input"], [data-baseweb="select"] > div
{ background-color: transparent !important; }
.rb-label { font-size: 13.5px; font-weight: 500; line-height: 1.25; }
.block-container { max-width: 1180px; padding-top: 2.25rem; padding-bottom: 4rem; }
[data-testid="stDecoration"] { display: none; }
[data-testid="stSidebarHeader"] { padding-bottom: 0; }
[data-testid="stExpander"] details { border-radius: .625rem; }
[data-testid="stExpander"] summary p { font-weight: 500; }
.st-key-paper {
  background: #fff; color: #1a1a1a; border: 1px solid #e5e5e5; border-radius: 4px;
  padding: 44px 56px 52px; box-shadow: 0 1px 2px rgba(0,0,0,.04), 0 12px 32px -12px rgba(0,0,0,.12);
  font-family: Calibri, Carlito, "Segoe UI", system-ui, sans-serif; font-size: 14px; line-height: 1.45;
}
.st-key-paper * { color: #1a1a1a; font-family: inherit; }
.st-key-paper h1 { font-size: 26px; font-weight: 600; padding: 0 0 2px; margin: 0; }
.st-key-paper h2 {
  font-size: 13px; font-weight: 600; letter-spacing: .02em; padding: 14px 0 3px; margin: 0 0 6px;
  border-bottom: 1px solid #444;
}
.st-key-paper h1 a, .st-key-paper h2 a, .st-key-paper [data-testid="stHeaderActionElements"] { display: none; }
.st-key-paper p, .st-key-paper li { font-size: 14px; margin-bottom: 2px; }
.st-key-paper ul { margin: 2px 0 8px; padding-left: 20px; }
.st-key-paper em { color: #b42318; font-style: normal; font-size: 12px; }
.st-key-paper a { color: #1a1a1a; }
.rb-brand { font-weight: 600; font-size: 15px; letter-spacing: -.01em; }
.rb-muted { opacity: .75; font-size: 12.5px; }
@media (max-width: 720px) { .st-key-paper { padding: 24px 20px 28px; } }
/* "Edit parts" preview: one row per summary/bullet with an edit button that fades in on hover. */
.st-key-paper [data-testid="stIconMaterial"] { font-family: "Material Symbols Rounded" !important; }
.st-key-paper [class*="st-key-pi_"] { flex-wrap: nowrap; border-radius: 4px; margin-bottom: calc(3px - 1rem); }
.st-key-paper [class*="st-key-pi_"] [data-testid="stMarkdownContainer"] { margin-bottom: 0; }
.st-key-paper [class*="st-key-pi_"]:hover { background: #f4f4f5; }
.st-key-paper [class*="st-key-pi_"] > div:first-child { flex: 1 1 auto; min-width: 0; }
.st-key-paper [class*="st-key-pi_"] ul { margin: 0; }
.st-key-paper [class*="st-key-pi_"] button { min-height: 0; height: 22px; padding: 0 4px; opacity: .3; }
.st-key-paper [class*="st-key-pi_"]:hover button, .st-key-paper [class*="st-key-pi_"] button:focus-visible
{ opacity: 1; }
</style>
"""

BADGE_VARIANT = {"verified": "default", "unconfirmed": "secondary", "unreviewed": "secondary", "llm": "secondary",
                 "embellished": "destructive", "unsupported": "destructive", "incorrect": "destructive"}


def inject_css() -> None:
    st.html(CSS)


def page_header(title: str, subtitle: str = "") -> None:
    st.markdown(f"## {title}")
    if subtitle:
        st.caption(subtitle)


def field_label(text: str) -> None:
    """A visible label for shadcn widgets whose own label is only read out by screen readers."""
    st.html(f"<div class='rb-label'>{html.escape(text)}</div>")


def notice(title: str, text: str | None = None, *, error: bool = False, key: str | None = None) -> None:
    """A shadcn alert; `error` makes it the red variant."""
    ui.alert(title, text, variant="destructive" if error else "default", key=key)


def table_cols(*keys: str) -> list[dict]:
    """Data-table columns with readable headers: n_verified -> Verified."""
    return [{"key": k, "label": k.removeprefix("n_").replace("_", " ").capitalize()} for k in keys]


def status_badges(*items: str, key: str | None = None) -> None:
    """Badges for statuses (coloured by meaning) and plain labels (outlined)."""
    shown = [(t, BADGE_VARIANT.get(t, "outline")) for t in items if t]
    if shown:
        ui.badges(shown, key=key)


# ---------------------------------------------------------------- state that survives switching pages
# st.navigation drops a widget's state while its page is not shown, so values are mirrored into keys no widget owns
# (`keep`) and handed back as the widget's default (`initial`). A shadcn widget resets itself whenever its default
# changes, which can swallow the next click, so `initial` only re-reads the mirror when a page is entered and stays
# constant while the page is open.

def kept(name: str, default: Any = None) -> Any:
    return st.session_state.setdefault(f"_kept:{name}", default)


def keep(name: str, value: Any) -> Any:
    st.session_state[f"_kept:{name}"] = value
    return value


def on_page(name: str) -> None:
    """Call once per run with the current page; counts page visits."""
    ss = st.session_state
    if ss.get("_page") != name:
        ss["_page"], ss["_visit"] = name, ss.get("_visit", 0) + 1


def visit() -> int:
    return st.session_state.get("_visit", 0)


def initial(name: str, default: Any = None) -> Any:
    """A widget's default: the mirrored value as of entering the page, unchanged until the page is left."""
    k = f"_init:{name}"
    if st.session_state.get(k, (None,))[0] != visit():
        st.session_state[k] = (visit(), kept(name, default))
    return st.session_state[k][1]


def once(key: str, value: Any) -> Any:
    """`value` the first time `key` is seen, the same value afterwards (a stable default for a keyed widget)."""
    return st.session_state.setdefault(f"_once:{key}", value)


def restore_widget(key: str, default: Any = None) -> None:
    """Refill a native widget's state from its mirror before the widget is created."""
    if key not in st.session_state:
        st.session_state[key] = kept(key, default)


# ---------------------------------------------------------------- light / dark mode
# The browser keeps the chosen theme in localStorage, one key per page path, and reads it only when the page loads, so
# switching means writing those keys and reloading. A reload starts a new session, so the session's work is parked here
# (this module outlives sessions) under a token carried in the URL and handed back by `restore_after_reload`.

_PARKED: dict[str, dict] = {}
_PARK_LIMIT = 20


def _carried(key: str, app_keys: tuple[str, ...]) -> bool:
    return key.startswith("_kept:") or key in app_keys


def restore_after_reload(app_keys: tuple[str, ...]) -> None:
    """Call before any widget is created: brings back the state parked by `dark_mode_toggle`."""
    token = st.query_params.get("restore")
    if token is None:
        return
    for k, v in _PARKED.pop(token, {}).items():
        if _carried(k, app_keys):
            st.session_state[k] = v
    del st.query_params["restore"]


def dark_mode_toggle(page_paths: list[str], current_path: str, app_keys: tuple[str, ...]) -> None:
    """A "Dark mode" switch that sets the theme for every page and reloads, keeping the session's work."""
    dark = st.context.theme.type == "dark"
    if st.toggle("Dark mode", value=dark, key=f"_dark_mode_{dark}") == dark:
        return
    token = uuid.uuid4().hex
    while len(_PARKED) >= _PARK_LIMIT:
        _PARKED.pop(next(iter(_PARKED)))
    _PARKED[token] = {k: v for k, v in st.session_state.items() if _carried(k, app_keys)}
    script = """<script>
(() => {
  const mode = %s, pages = %s, current = %s, token = %s;
  let base = location.pathname;
  if (current && base.endsWith("/" + current)) base = base.slice(0, -current.length);
  if (!base.endsWith("/")) base += "/";
  for (const p of ["", ...pages]) localStorage.setItem(`stActiveTheme-${base + p}-v2`, JSON.stringify(mode));
  const url = new URL(location.href);
  url.searchParams.set("restore", token);
  location.replace(url);
})();
</script>""" % tuple(json.dumps(v) for v in ("Light" if dark else "Dark", page_paths, current_path, token))
    st.html(script, unsafe_allow_javascript=True)


def rtl_block(text: str) -> None:
    """Render text so Hebrew lines read right-to-left."""
    st.html(f'<div dir="auto" style="white-space:pre-wrap">{html.escape(text)}</div>')


def part_label(r: dict) -> str:
    return f"{r['label']}: {r['text']}" if r.get("label") else r["text"]
