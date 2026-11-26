from tools.matching import coverage_gaps, draft_text, rank_parts


def _row(pid, kws, *, status="verified", lang="en", uses=1, claim="", section="exp_bullet", text="t", label=""):
    return {"part_id": pid, "keywords": kws, "status": status, "lang": lang, "uses": uses, "claim_group": claim,
            "section": section, "text": text, "label": label, "entity": ""}


ROWS = [
    _row("a", ["SQL", "Python"], uses=2, claim="c1"),
    _row("b", ["SQL", "Python"], uses=5, claim="c1"),
    _row("c", ["SQL"], uses=9),
    _row("d", ["Python"], status="embellished"),
    _row("e", ["Java"], lang="he"),
]


def test_rank_orders_by_score_then_uses_and_dedupes_claims():
    ranked = rank_parts(ROWS, {"SQL", "Python"}, statuses={"verified"})
    assert [r["part_id"] for r in ranked] == ["b", "c"]
    assert ranked[0]["matched"] == ["Python", "SQL"] and ranked[0]["score"] == 2


def test_rank_keeps_paraphrases_when_asked():
    ranked = rank_parts(ROWS, {"SQL"}, statuses={"verified"}, one_per_claim=False)
    assert [r["part_id"] for r in ranked] == ["c", "b", "a"]


def test_rank_filters_status_and_language():
    assert [r["part_id"] for r in rank_parts(ROWS, {"Python"}, statuses={"embellished"})] == ["d"]
    assert rank_parts(ROWS, {"Java"}, statuses={"verified"}, langs={"en"}) == []


def test_coverage_gaps():
    assert coverage_gaps(ROWS, {"SQL", "Python", "Go"}, {"verified"}) == ["Go"]


def test_draft_text_orders_sections():
    parts = [_row("x", [], section="skills_line", text="SQL | Python"),
             _row("y", [], section="title", text="Engineer"),
             _row("z", [], section="exp_bullet", text="Did things", label="Support")]
    assert draft_text(parts) == ("## title\nEngineer\n\n## exp_bullet\n- Support: Did things\n\n"
                                 "## skills_line\nSQL | Python\n")
