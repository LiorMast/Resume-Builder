"""tools/pace.py: request starts spaced out, held back on request, and refused when the pause is too long."""
from tools.pace import Pacer


def fake_pacer(gap: float):
    now, slept = [100.0], []

    def sleep(s):
        slept.append(s)
        now[0] += s
    return Pacer(gap, sleep, lambda: now[0]), now, slept


def test_starts_are_spaced_by_the_gap():
    pacer, now, slept = fake_pacer(3.0)
    assert pacer.wait() and slept == []          # the first start is free
    now[0] += 1.0
    assert pacer.wait() and slept == [2.0]
    now[0] += 5.0
    assert pacer.wait() and slept == [2.0]       # already past the gap


def test_hold_delays_and_limit_refuses_a_long_pause():
    pacer, now, slept = fake_pacer(3.0)
    pacer.hold(30.0)
    assert pacer.wait(limit=60.0) and slept == [30.0]
    pacer.hold(900.0)
    assert not pacer.wait(limit=60.0) and slept == [30.0]
    now[0] += 900.0
    assert pacer.wait(limit=60.0)
