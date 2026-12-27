"""Checks a recipe Claude rewrote before it is run in the browser that holds your sign-ins.

It is a guard, not a sandbox: it refuses code that reaches for anything a recipe has no use for (files, processes,
cookies, other sites). The page Claude read before writing it is someone else's, so its words can't be trusted.
"""
from __future__ import annotations

import ast
import re
from urllib.parse import urlsplit

from backend.apply.recorder import PLACEHOLDER

_ANY = None
_IMPORTS = {
    "__future__": _ANY, "re": _ANY, "random": _ANY, "json": _ANY, "time": _ANY, "datetime": _ANY,
    "urllib.parse": _ANY, "pathlib": {"Path"}, "humanbrowser": {"human"}, "backend.apply": {"browser"},
    "playwright.sync_api": {"Error", "Frame", "FrameLocator", "Locator", "Page", "TimeoutError", "expect"},
    "backend.apply.browser": _ANY, "backend.apply.answers": _ANY, "backend.apply.model": _ANY,
    "backend.feed.boards": {"http_get"}, "backend.postings": {"normalize_url"},
}
_SITES = re.compile(r"backend\.apply\.sites\.(?!recorded$)\w+")
_NAMES = {"eval", "exec", "compile", "open", "getattr", "setattr", "delattr", "globals", "locals", "vars", "input",
          "breakpoint", "Path"}  # Path only names a type in recipes: annotations are not looked at
_REACHES = {  # names and attributes that lead out of the page, whichever object they are taken from
    "os", "sys", "subprocess", "shutil", "importlib", "builtins", "io", "socket", "store", "bank", "recorder",
    "humanbrowser", "Browser", "profile_dir", "lock_profile", "sync_playwright", "context", "cookies", "add_cookies",
    "storage_state", "request", "route", "expose_function", "expose_binding", "add_init_script", "screenshot", "pdf",
    "video", "save_as"}
_STORAGE = re.compile(r"document\s*\.\s*cookie|cookieStore|localStorage|sessionStorage|indexedDB")
_ADDRESS = re.compile(r"(?:https?|wss?|ftp)://([^/\s\"'`?#\\]*)|(?<![:\w])//([\w-]+(?:\.[\w-]+)*\.[a-z]{2,})(?=[/:?#\"'`]|$)", re.I)


class Refused(ValueError):
    """A fix that must not run; the message says why."""


def _hosts(text: str) -> set[str]:
    return {(a or b).rpartition("@")[2].partition(":")[0].casefold() for a, b in _ADDRESS.findall(text)}


def same_site(host: str, url: str) -> bool:
    """Whether a host is the form's own, or under it."""
    own = (urlsplit(url).hostname or "").casefold()
    return bool(host) and (host == own or host.endswith("." + own.removeprefix("www.")))


class _Check(ast.NodeVisitor):
    def __init__(self, original: str, url: str):
        self.known, self.url = _hosts(original), url

    # imports
    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            if alias.name not in ("re", "random", "json", "time", "datetime", "urllib.parse"):
                raise Refused(f"it may not import {alias.name}")

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        module = node.module or ""
        allowed = _IMPORTS.get(module, _ANY if _SITES.fullmatch(module) else set())
        for alias in node.names:
            if node.level or alias.name == "*" or alias.name in _REACHES or alias.name.startswith("_") \
                    or (allowed is not _ANY and alias.name not in allowed):
                raise Refused(f"it may not import {alias.name} from {module}")

    # names and attributes (annotations only name types: they are left out)
    def visit_arg(self, node: ast.arg) -> None:
        pass

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        for part in (node.target, node.value):
            if part is not None:
                self.visit(part)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        for part in (*node.decorator_list, node.args, *node.body):
            self.visit(part)

    def visit_Name(self, node: ast.Name) -> None:
        if node.id in _NAMES or node.id.startswith("__"):
            raise Refused(f"it may not use {node.id}")

    def visit_Attribute(self, node: ast.Attribute) -> None:
        own = isinstance(node.value, ast.Name) and node.value.id in ("self", "cls") \
            or isinstance(node.value, ast.Call) and isinstance(node.value.func, ast.Name) and node.value.func.id == "super"
        private = node.attr.startswith("_") and not own and node.attr not in ("_JS_HELPERS", "_replace")
        if node.attr in _REACHES or private or (node.attr.startswith("__") and node.attr != "__init__"):
            raise Refused(f"it may not use .{node.attr}")
        self.visit(node.value)

    def visit_Call(self, node: ast.Call) -> None:
        if isinstance(node.func, ast.Attribute) and node.func.attr == "set_input_files":
            texts = [n.value for a in [*node.args, *(k.value for k in node.keywords)] for n in ast.walk(a)
                     if isinstance(n, ast.Constant) and isinstance(n.value, str)]
            if not all(PLACEHOLDER.fullmatch(t) for t in texts):
                raise Refused("set_input_files may only upload the files it is given")
        self.generic_visit(node)

    # what is written in its strings, the page's JavaScript included
    def visit_Expr(self, node: ast.Expr) -> None:
        if not isinstance(node.value, ast.Constant):  # a docstring says, it doesn't do
            self.visit(node.value)

    def visit_Constant(self, node: ast.Constant) -> None:
        if not isinstance(node.value, str):
            return
        if _STORAGE.search(node.value):
            raise Refused("it may not read the browser's cookies or storage")
        for host in _hosts(node.value):
            if host not in self.known and not same_site(host, self.url):
                raise Refused(f"it may not reach {host or 'an address made up as it runs'}")


def check(code: str, *, original: str, url: str) -> None:
    """Raise Refused unless `code` is a recipe that keeps to the form at `url`. `original` is the recipe it was
    rewritten from: the addresses that one uses stay allowed."""
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError) as e:
        raise Refused(f"it is not valid Python: {e}") from None
    if not any(isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "RECIPE" for t in n.targets)
               for n in tree.body):
        raise Refused("it does not end with RECIPE = <the recipe>")
    _Check(original, url).visit(tree)
