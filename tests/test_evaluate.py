from backend.evaluate import evaluate
from backend.feed.pool import Job
from backend.resumes import DEFAULT_OPTIONS
from tests.test_generate import KWS, ROWS, _profile, _row


def _job(title, description):
    return Job(id=title, source="manual", company="", title=title, url="", description=description)


def test_evaluate_measures_the_generated_resumes():
    rows = ROWS + [_row("SKL-1", "Ownership", section="skills_line", entity="", kws=["Ownership"])]
    jobs = [_job("Linux Engineer", "Linux, SQL and Kubernetes; ownership."),
            _job("Office Manager", "Run the office.")]                            # too few keywords to judge
    r = evaluate(jobs, _profile(), rows, KWS, [], DEFAULT_OPTIONS)
    assert r["postings"] == 1 and r["repeated"] == 0
    assert r["unbacked"] == {"Kubernetes": 1, "SQL": 1}                          # SQL: only an unreviewed part
    assert r["lost"] == {} and r["coverage"] == r["backed"] == 0.5             # Linux, Ownership of 4
    assert r["headlines"] == {"Linux Engineer": 1}
