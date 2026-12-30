"""Recipes: which one runs a form page, and when a site is trusted to submit without stopping for review.

Order: a recipe forced by key (a rerun, or testing a macro) → a recorded macro whose pattern matches → the first
matching built-in → the generic recipe.
"""
from __future__ import annotations

import inspect
import json
from pathlib import Path

from backend import store
from backend.apply.sites.alljobs import AllJobs
from backend.apply.sites.ashby import Ashby
from backend.apply.sites.bylith import Bylith
from backend.apply.sites.comeet import Comeet
from backend.apply.sites.elbit import Elbit
from backend.apply.sites.entrypoint import Entrypoint
from backend.apply.sites.generic import Generic
from backend.apply.sites.gotfriends import GotFriends
from backend.apply.sites.greenhouse import Greenhouse
from backend.apply.sites.ibi import IBI
from backend.apply.sites.jobvite import Jobvite
from backend.apply.sites.lever import Lever
from backend.apply.sites.linkedin import LinkedIn
from backend.apply.sites.matrix import Matrix
from backend.apply.sites.ness import Ness
from backend.apply.sites.recipe import Recipe
from backend.apply.sites.recorded import Recorded
from backend.apply.sites.sela import Sela
from backend.apply.sites.smartrecruiters import SmartRecruiters
from backend.apply.sites.successfactors import SuccessFactors
from backend.apply.sites.workday import Workday

__all__ = ["BUILTIN", "GENERIC", "Recipe", "delete_recorded", "distrust", "is_careful", "is_trusted", "load",
           "pick_recipe", "save_recorded", "source", "trust"]

BUILTIN: list[Recipe] = [Greenhouse(), Comeet(), Ashby(), Lever(), GotFriends(), Matrix(), Entrypoint(),
                         SmartRecruiters(), Jobvite(), Workday(), SuccessFactors(), AllJobs(), Ness(), Elbit(), IBI(),
                         Sela(), Bylith(), LinkedIn()]
GENERIC = Generic()


def load() -> dict:
    """The recipes document: recorded macros and the approved-submission count per recipe."""
    doc = store.get_doc("recipes") or {}
    return {"recorded": doc.get("recorded", []), "trusted": doc.get("trusted", {})}


def pick_recipe(url: str, recorded: list[dict], forced: str = "") -> Recipe:
    candidates = [Recorded(entry) for entry in recorded] + BUILTIN
    if forced == GENERIC.key:  # except where only a careful recipe should go
        return next((recipe for recipe in BUILTIN if recipe.careful and recipe.matches(url)), GENERIC)
    for recipe in candidates:
        if forced and recipe.key == forced:
            return recipe
    return next((recipe for recipe in candidates if recipe.matches(url)), GENERIC)


def source(recipe: Recipe) -> tuple[str, str]:
    """A recipe as it is written, with a name for its file: Python for a built-in one, its steps for a macro."""
    if isinstance(recipe, Recorded):
        return "macro.json", json.dumps(recipe.entry, indent=2, ensure_ascii=False)
    return "recipe.py", Path(inspect.getfile(type(recipe))).read_text(encoding="utf-8")


def is_careful(key: str) -> bool:
    """Whether the recipe's site is one to open rarely, watched, and never to send on without your review."""
    return any(recipe.key == key and recipe.careful for recipe in BUILTIN)


def is_trusted(key: str, recipes_doc: dict | None) -> bool:
    """A site may submit in Automatic mode once one submission there was approved; the generic recipe and the careful
    ones never may."""
    if key == GENERIC.key or is_careful(key):
        return False
    return (recipes_doc or {}).get("trusted", {}).get(key, 0) >= 1


def trust(key: str) -> None:
    """Count one approved submission with this recipe."""
    doc = load()
    doc["trusted"][key] = doc["trusted"].get(key, 0) + 1
    store.put_doc("recipes", doc)


def distrust(key: str) -> None:
    """Take one back: that submission failed after all."""
    doc = load()
    doc["trusted"][key] = max(0, doc["trusted"].get(key, 0) - 1)
    store.put_doc("recipes", doc)


def save_recorded(entry: dict) -> None:
    """Keep a recorded macro, in place of one with the same key; its trust goes, since new steps were never sent."""
    doc = load()
    doc["recorded"] = [e for e in doc["recorded"] if e["key"] != entry["key"]] + [entry]
    doc["trusted"].pop(entry["key"], None)
    store.put_doc("recipes", doc)


def delete_recorded(key: str) -> bool:
    """Forget a recorded macro; False when there is none with that key."""
    doc = load()
    kept = [e for e in doc["recorded"] if e["key"] != key]
    if len(kept) == len(doc["recorded"]):
        return False
    doc["recorded"] = kept
    doc["trusted"].pop(key, None)
    store.put_doc("recipes", doc)
    return True

