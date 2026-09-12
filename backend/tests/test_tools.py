"""Tool registry allow/deny + record shape tests."""

import app.lib.tools as tools_mod
from app.lib.tools import TOOLS, check, record_call

REQUIRED = [
    "search_jobs",
    "read_posting",
    "normalize_job",
    "score_job",
    "tailor_resume",
    "generate_cover",
    "answer_question",
    "open_page",
    "fill_fields",
    "upload_document",
    "submit_application",
    "update_status",
    "read_inbox",
]


def test_required_tools_present():
    for name in REQUIRED:
        assert name in TOOLS, f"missing tool {name}"


def test_each_tool_shape():
    for name, spec in TOOLS.items():
        assert isinstance(spec["agents"], list) and spec["agents"], name
        assert isinstance(spec["side_effects"], bool), name
        assert isinstance(spec["idempotent"], bool), name
        assert isinstance(spec["timeout_s"], int) and spec["timeout_s"] > 0, name


def test_submit_application_flags():
    spec = TOOLS["submit_application"]
    assert spec["side_effects"] is True
    assert spec["idempotent"] is False
    assert spec.get("requires_policy") == ["approval_gate"]


def test_researcher_allowed_only_discovery():
    for tool in ("search_jobs", "read_posting", "normalize_job", "score_job"):
        ok, _ = check("researcher", tool)
        assert ok is True, tool


def test_researcher_cannot_submit():
    ok, reason = check("researcher", "submit_application")
    assert ok is False
    assert reason


def test_researcher_cannot_tailor_or_upload():
    for tool in (
        "tailor_resume",
        "generate_cover",
        "answer_question",
        "upload_document",
    ):
        ok, _ = check("researcher", tool)
        assert ok is False, tool


def test_preparer_cannot_submit():
    ok, _ = check("preparer", "submit_application")
    assert ok is False


def test_preparer_can_read_generate_answer():
    for tool in ("read_posting", "tailor_resume", "generate_cover", "answer_question"):
        ok, reason = check("preparer", tool)
        assert ok is True, f"{tool}: {reason}"


def test_preparer_cannot_browser_or_tracker_tools():
    for tool in ("open_page", "fill_fields", "upload_document", "update_status"):
        ok, _ = check("preparer", tool)
        assert ok is False, tool


def test_browser_can_navigate_fill_upload_submit():
    for tool in ("open_page", "fill_fields", "upload_document", "submit_application"):
        ok, reason = check("browser", tool)
        assert ok is True, f"{tool}: {reason}"


def test_browser_submit_notes_policy_gate():
    ok, reason = check("browser", "submit_application")
    assert ok is True
    assert "approval_gate" in reason


def test_browser_cannot_research_or_track():
    for tool in ("search_jobs", "score_job", "update_status", "read_inbox"):
        ok, _ = check("browser", tool)
        assert ok is False, tool


def test_tracker_update_read_only():
    assert check("tracker", "update_status")[0] is True
    assert check("tracker", "read_inbox")[0] is True


def test_tracker_cannot_submit_or_generate():
    for tool in (
        "submit_application",
        "tailor_resume",
        "generate_cover",
        "search_jobs",
    ):
        assert check("tracker", tool)[0] is False, tool


def test_unknown_tool_denied():
    ok, reason = check("researcher", "nope_tool")
    assert ok is False
    assert "unknown tool" in reason


def test_unknown_agent_denied():
    ok, _ = check("ghost", "search_jobs")
    assert ok is False


def test_record_call_shape():
    row = record_call(
        "browser",
        "submit_application",
        user_id="u1",
        run_id="r1",
        workflow="apply",
        decision="ALLOW",
    )
    assert row == {
        "user_id": "u1",
        "run_id": "r1",
        "agent": "browser",
        "tool": "submit_application",
        "workflow": "apply",
        "decision": "ALLOW",
    }


def test_record_call_defaults():
    row = record_call("tracker", "read_inbox", user_id="u9")
    assert row["run_id"] is None
    assert row["workflow"] == ""
    assert row["decision"] == ""


def test_record_call_has_no_supabase_import():
    import pathlib

    src = pathlib.Path(tools_mod.__file__).read_text()
    assert "import supabase" not in src
    assert "from supabase" not in src
