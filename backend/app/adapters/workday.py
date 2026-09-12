"""Workday adapter (Phase 3, built last per PRD 7). No public API: multi-step wizard engine.
Each step fills what it can, saves state, clicks Next/Continue. Any step can resume."""

from .base import (
    FormStateStore,
    fill_first,
    looks_submitted,
    run_with_attempts,
    upload_resume,
)

STEPS = ["start", "personal", "experience", "questions", "review", "submitted"]
NEXT = [
    "button:has-text('Next')",
    "button:has-text('Continue')",
    "button[data-automation-id='bottom-navigation-next-button']",
    "button:has-text('Save and Continue')",
]
NAME = [
    "input[data-automation-id='legalNameSection_firstName']",
    "input[autocomplete='given-name']",
]
EMAIL = ["input[data-automation-id='email']", "input[type='email']"]
PHONE = ["input[data-automation-id='phone-number']", "input[type='tel']"]
RESUME = ["input[type='file']", "input[data-automation-id='file-upload-input']"]
SUBMIT = [
    "button:has-text('Submit')",
    "button[data-automation-id='bottom-navigation-submit-button']",
]

store = FormStateStore()


async def click_next(page, attempts: list, step: str) -> bool:
    for sel in NEXT:
        try:
            loc = page.locator(sel)
            if await loc.count() > 0:
                await loc.first.click()
                attempts.append(f"{step}: next via {sel}")
                return True
        except Exception as e:
            attempts.append(f"{step}: next {sel} failed ({type(e).__name__})")
    attempts.append(f"{step}: NO next button")
    return False


async def submit_flow(
    page, attempts: list, *, job_url: str, answers: dict, resume_path: str
) -> bool:
    key = f"workday:{job_url}"
    state = await store.load(key) or {"step": "start"}
    start_at = STEPS.index(state["step"]) if state["step"] in STEPS else 0
    attempts.append(f"goto {job_url} (resume from {state['step']})")
    await page.goto(job_url, wait_until="domcontentloaded", timeout=45000)

    if start_at <= STEPS.index("personal"):
        await fill_first(
            page, NAME, (answers.get("name") or "").split(" ")[0], "wd:name", attempts
        )
        await fill_first(page, EMAIL, answers.get("email", ""), "wd:email", attempts)
        await fill_first(page, PHONE, answers.get("phone", ""), "wd:phone", attempts)
        if resume_path:
            await upload_resume(page, RESUME, resume_path, attempts)
        await store.save(key, {"step": "personal"})
        await click_next(page, attempts, "wd:personal")

    # experience/questions/review steps: answer known customs, then Next.
    for step in ["experience", "questions", "review"]:
        if STEPS.index(step) < start_at:
            continue
        for q, v in (answers.get("custom") or {}).items():
            await fill_first(
                page,
                [f"label:has-text('{q}') + input", f"input[name='{q}']"],
                str(v),
                f"wd:{step}:{q}",
                attempts,
            )
        await store.save(key, {"step": step})
        await page.wait_for_timeout(1500)
        if step == "review":
            for sel in SUBMIT:
                try:
                    loc = page.locator(sel)
                    if await loc.count() > 0:
                        await loc.first.click()
                        attempts.append(f"wd:submit via {sel}")
                        break
                except Exception as e:
                    attempts.append(f"wd:submit {sel} failed ({type(e).__name__})")
        else:
            await click_next(page, attempts, f"wd:{step}")

    await page.wait_for_timeout(5000)
    ok = await looks_submitted(page)
    attempts.append(f"confirm: {'SUBMITTED' if ok else 'no confirmation text'}")
    await store.save(key, {"step": "submitted" if ok else "unconfirmed"})
    return ok


async def submit(
    job_url: str, answers: dict, resume_path: str = ""
) -> tuple[bool, list]:
    return await run_with_attempts(
        "workday/submit",
        lambda page, attempts: submit_flow(
            page, attempts, job_url=job_url, answers=answers, resume_path=resume_path
        ),
    )
