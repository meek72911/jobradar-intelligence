def test_diff():
    from app.lib.diff import render_diff

    d = render_diff(["a", "b"], ["b", "c"])
    assert d == {"kept": ["b"], "added": ["c"], "removed": ["a"]}


def test_competition_orders_fresh_small_first():
    from app.workers.matching import competition_score

    assert competition_score(45, 1) < competition_score(5000, 30)
    assert competition_score(None, 0) == 0.4  # unknown size treated as big, fresh
    assert competition_score(10, 30) == 0.6  # small but stale
