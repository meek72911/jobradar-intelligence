"""Policy engine matrix tests."""

from app.lib.policy import DECISIONS, PolicyEngine, decide_and_log, default_rules


def clean_ctx(**over):
    ctx = {
        "user_id": "u1",
        "approval_state": "approved",
        "auto": False,
        "submitted_today": 0,
        "max_per_day": 10,
        "score": 90,
        "min_score": 50,
        "company": "Acme",
        "role": "Engineer",
        "excluded_companies": [],
        "excluded_roles": [],
        "graph": "g",
        "node": "n",
    }
    ctx.update(over)
    return ctx


def engine():
    return PolicyEngine(default_rules())


def test_decisions_constant():
    assert DECISIONS == ("ALLOW", "DENY", "HUMAN")


def test_rule_shape():
    rules = default_rules()
    names = {r["name"] for r in rules}
    for expected in (
        "approval_gate",
        "auto_submit_disabled",
        "daily_cap",
        "min_score",
        "excluded_companies",
        "excluded_roles",
    ):
        assert expected in names
    for r in rules:
        assert {"name", "when", "decision", "reason"} <= set(r.keys())
        assert callable(r["when"])
        assert r["decision"] in DECISIONS


def test_default_allow_clean():
    out = engine().evaluate("submit_application", clean_ctx())
    assert out == {
        "decision": "ALLOW",
        "rule": "default-allow",
        "reason": out["reason"],
    }


def test_unknown_action_defaults_allow():
    out = engine().evaluate("do_anything_weird", clean_ctx())
    assert out["decision"] == "ALLOW"
    assert out["rule"] == "default-allow"


def test_approval_gate_human():
    out = engine().evaluate("submit_application", clean_ctx(approval_state="pending"))
    assert out["decision"] == "HUMAN"
    assert out["rule"] == "approval_gate"
    assert "approval required" in out["reason"]


def test_approval_gate_missing_defaults_allow():
    # Permissive default: missing approval_state must not block default ALLOW.
    ctx = clean_ctx()
    del ctx["approval_state"]
    out = engine().evaluate("submit_application", ctx)
    assert out["decision"] == "ALLOW"


def test_approval_gate_rejected_states():
    for bad in ("rejected", "requested", "", None):
        out = engine().evaluate("submit_application", clean_ctx(approval_state=bad))
        assert out["decision"] == "HUMAN"


def test_auto_submit_disabled_deny():
    out = engine().evaluate("submit_application", clean_ctx(auto=True))
    assert out["decision"] == "DENY"
    assert out["rule"] == "auto_submit_disabled"
    assert "auto-submit is kill-listed" in out["reason"]


def test_auto_false_allows():
    out = engine().evaluate("submit_application", clean_ctx(auto=False))
    assert out["decision"] == "ALLOW"


def test_daily_cap_deny_at_limit():
    out = engine().evaluate(
        "submit_application", clean_ctx(submitted_today=5, max_per_day=5)
    )
    assert out["decision"] == "DENY"
    assert out["rule"] == "daily_cap"


def test_daily_cap_deny_over():
    out = engine().evaluate(
        "submit_application", clean_ctx(submitted_today=11, max_per_day=10)
    )
    assert out["decision"] == "DENY"


def test_daily_cap_allow_under():
    out = engine().evaluate(
        "submit_application", clean_ctx(submitted_today=2, max_per_day=10)
    )
    assert out["decision"] == "ALLOW"


def test_daily_cap_configurable():
    # Same usage denied under tight cap, allowed under loose cap: no hardcoding.
    assert (
        engine().evaluate("x", clean_ctx(submitted_today=5, max_per_day=5))["decision"]
        == "DENY"
    )
    assert (
        engine().evaluate("x", clean_ctx(submitted_today=5, max_per_day=100))[
            "decision"
        ]
        == "ALLOW"
    )


def test_min_score_deny():
    out = engine().evaluate("submit_application", clean_ctx(score=40, min_score=50))
    assert out["decision"] == "DENY"
    assert out["rule"] == "min_score"
    assert "below threshold" in out["reason"]


def test_min_score_allow_equal_and_above():
    assert (
        engine().evaluate("x", clean_ctx(score=50, min_score=50))["decision"] == "ALLOW"
    )
    assert (
        engine().evaluate("x", clean_ctx(score=0.9, min_score=0.7))["decision"]
        == "ALLOW"
    )


def test_min_score_fractional_deny():
    out = engine().evaluate("x", clean_ctx(score=0.5, min_score=0.7))
    assert out["decision"] == "DENY"


def test_excluded_company_deny():
    out = engine().evaluate(
        "submit_application",
        clean_ctx(company="EvilCorp", excluded_companies=["EvilCorp"]),
    )
    assert out["decision"] == "DENY"
    assert out["rule"] == "excluded_companies"


def test_excluded_role_deny():
    out = engine().evaluate(
        "submit_application", clean_ctx(role="Spy", excluded_roles=["Spy"])
    )
    assert out["decision"] == "DENY"
    assert out["rule"] == "excluded_roles"


def test_excluded_allow_other():
    out = engine().evaluate(
        "submit_application",
        clean_ctx(company="Acme", excluded_companies=["EvilCorp"]),
    )
    assert out["decision"] == "ALLOW"


def test_first_match_wins_order():
    rules = [
        {"name": "first", "when": lambda ctx: True, "decision": "DENY", "reason": "r1"},
        {
            "name": "second",
            "when": lambda ctx: True,
            "decision": "HUMAN",
            "reason": "r2",
        },
    ]
    out = PolicyEngine(rules).evaluate("anything", {})
    assert out["rule"] == "first"
    assert out["decision"] == "DENY"


def test_custom_engine_empty_defaults_allow():
    assert PolicyEngine([]).evaluate("anything", {})["rule"] == "default-allow"


def test_evaluate_shape():
    out = engine().evaluate("a", clean_ctx())
    assert set(out.keys()) == {"decision", "rule", "reason"}
    assert out["decision"] in DECISIONS


def test_decide_and_log_row_shape():
    decision, row = decide_and_log("submit_application", clean_ctx())
    assert decision["decision"] == "ALLOW"
    assert set(row.keys()) == {
        "user_id",
        "action",
        "decision",
        "reason",
        "graph",
        "node",
    }
    assert row["user_id"] == "u1"
    assert row["action"] == "submit_application"
    assert row["decision"] == decision["decision"]
    assert row["reason"] == decision["reason"]
    assert row["graph"] == "g"
    assert row["node"] == "n"


def test_decide_and_log_denied_row():
    decision, row = decide_and_log("submit_application", clean_ctx(auto=True))
    assert decision["decision"] == "DENY"
    assert row["decision"] == "DENY"
    assert "kill-listed" in row["reason"]
