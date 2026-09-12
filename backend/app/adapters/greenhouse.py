"""Greenhouse submitter. Discovery uses the public board API; submit is browser-driven."""

from .base import (
    FormStateStore,
    fill_first,
    looks_submitted,
    run_with_attempts,
    upload_resume,
)

FIRST = ["#first_name", "input[name='first_name']", "input[autocomplete='given-name']"]
LAST = ["#last_name", "input[name='last_name']", "input[autocomplete='family-name']"]
EMAIL = [
    "#email",
    "input[name='email']",
    "input[type='email']",
    "input[autocomplete='email']",
]
PHONE = [
    "#phone",
    "input[name='phone']",
    "input[type='tel']",
    "input[autocomplete='tel']",
]
RESUME = ["input[type='file']", "#resume", "input[name='resume']"]
SUBMIT = [
    "#submit_app",
    "button[type='submit']",
    "input[type='submit']",
    "button:has-text('Submit Application')",
]

store = FormStateStore()


async def submit_flow(
    page, attempts: list, *, job_url: str, answers: dict, resume_path: str
) -> bool:
    key = f"greenhouse:{job_url}"
    state = await store.load(key) or {"step": "start"}
    attempts.append(f"goto {job_url} (resume from {state['step']})")
    await page.goto(job_url, wait_until="domcontentloaded", timeout=30000)

    name = (answers.get("name") or "").split(" ", 1)
    first, last = (name + [""])[:2]
    await fill_first(page, FIRST, first, "first_name", attempts)
    await fill_first(page, LAST, last, "last_name", attempts)
    await fill_first(page, EMAIL, answers.get("email", ""), "email", attempts)
    await fill_first(page, PHONE, answers.get("phone", ""), "phone", attempts)
    for q, v in (answers.get("custom") or {}).items():
        await fill_first(
            page,
            [f"label:has-text('{q}') + input", f"input[name='{q}']"],
            str(v),
            f"custom:{q}",
            attempts,
        )
    await store.save(key, {"step": "filled"})
    if resume_path:
        await upload_resume(page, RESUME, resume_path, attempts)
    await store.save(key, {"step": "resume"})
    for sel in SUBMIT:
        try:
            loc = page.locator(sel)
            if await loc.count() > 0:
                await loc.first.click()
                attempts.append(f"submit: clicked {sel}")
                break
        except Exception as e:
            attempts.append(f"submit: {sel} failed ({type(e).__name__})")
    await page.wait_for_timeout(4000)
    ok = await looks_submitted(page)
    attempts.append(f"confirm: {'SUBMITTED' if ok else 'no confirmation text'}")
    await store.save(key, {"step": "submitted" if ok else "unconfirmed"})
    return ok


async def submit(
    job_url: str, answers: dict, resume_path: str = ""
) -> tuple[bool, list]:
    return await run_with_attempts(
        "greenhouse/submit",
        lambda page, attempts: submit_flow(
            page, attempts, job_url=job_url, answers=answers, resume_path=resume_path
        ),
    )
