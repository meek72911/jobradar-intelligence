"""Phase 3 tests: Ashby board parsing, Workday step resume, inbox classification."""

from app.adapters import ashby, workday
from tests.test_adapters import FakePage

ASHBY_PRESENT = [
    "input[name='name']",
    "input[name='email']",
    "input[name='phone']",
    "input[type='file']",
    "button[type='submit']",
]


async def test_ashby_happy_path():
    page = FakePage(ASHBY_PRESENT)
    ok = await ashby.submit_flow(
        page,
        [],
        job_url="https://ashby",
        answers={"name": "Meek", "email": "m@x.co", "phone": "1"},
        resume_path="/tmp/r.pdf",
    )
    assert ok is True


async def test_ashby_fetch_parses_board():
    from app.adapters import ashby as mod

    payload = {
        "jobs": [
            {
                "id": "j1",
                "title": "AI Eng",
                "locationName": "Remote",
                "jobUrl": "https://u",
                "descriptionHtml": "<p>x</p>",
                "publishedAt": "2026-09-01",
            }
        ]
    }

    class R:
        def raise_for_status(self):
            pass

        def json(self):
            return payload

    class C:
        async def get(self, *a, **k):
            return R()

    out = await mod.fetch_ashby_board(C(), "board1")
    assert out[0]["ats_job_id"] == "j1" and out[0]["location"] == "Remote"


WD_PRESENT = [
    "input[data-automation-id='legalNameSection_firstName']",
    "input[data-automation-id='email']",
    "input[data-automation-id='phone-number']",
    "input[type='file']",
    "button:has-text('Next')",
    "button[data-automation-id='bottom-navigation-submit-button']",
]


async def test_workday_full_run():
    page = FakePage(WD_PRESENT)
    ok = await workday.submit_flow(
        page,
        [],
        job_url="https://wd",
        answers={"name": "Meek M", "email": "m@x.co", "phone": "1"},
        resume_path="/tmp/r.pdf",
    )
    assert ok is True
    assert any("wd:personal" in a for a in page.clicked) or page.filled


async def test_workday_resumes_from_saved_step():
    await workday.store.save("workday:https://wd2", {"step": "questions"})
    page = FakePage(["button:has-text('Next')"])
    attempts: list = []
    await workday.submit_flow(
        page,
        attempts,
        job_url="https://wd2",
        answers={"name": "N", "email": "e", "phone": "p"},
        resume_path="",
    )
    assert any("resume from questions" in a for a in attempts)
    assert (
        "input[data-automation-id='legalNameSection_firstName']" not in page.filled
    )  # personal skipped
