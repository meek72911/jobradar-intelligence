"""Phase 2 adapter tests. No browser: submit_flow runs against a FakePage."""

from app.adapters import greenhouse, lever
from app.adapters.base import FormStateStore, fill_first, looks_submitted, upload_resume


class FakeFirst:
    def __init__(self, page, sel):
        self.page, self.sel = page, sel

    async def fill(self, v):
        self.page.filled[self.sel] = v

    async def click(self):
        self.page.clicked.append(self.sel)

    async def set_input_files(self, p):
        self.page.uploaded[self.sel] = p


class FakeLocator:
    def __init__(self, page, sel):
        self.page, self.sel = page, sel
        self.first = FakeFirst(page, sel)

    async def count(self):
        return 1 if self.sel in self.page.present else 0


class FakePage:
    def __init__(self, present, body="Thank you! Application received."):
        self.present = set(present)
        self.filled, self.clicked, self.uploaded = {}, [], {}
        self._body = body
        self.visited = []

    def locator(self, sel):
        return FakeLocator(self, sel)

    async def goto(self, url, **k):
        self.visited.append(url)

    async def wait_for_timeout(self, ms):
        pass

    async def content(self):
        return self._body


GH = [
    "#first_name",
    "#last_name",
    "#email",
    "#phone",
    "input[type='file']",
    "#submit_app",
]


async def test_greenhouse_happy_path():
    page = FakePage(GH)
    ok = await greenhouse.submit_flow(
        page,
        [],
        job_url="https://x",
        answers={"name": "Meek M", "email": "m@x.co", "phone": "1"},
        resume_path="/tmp/r.pdf",
    )
    assert ok is True
    assert page.filled["#first_name"] == "Meek" and page.filled["#last_name"] == "M"
    assert page.uploaded["input[type='file']"] == "/tmp/r.pdf"
    assert "#submit_app" in page.clicked


async def test_greenhouse_no_confirmation_is_failure():
    page = FakePage(GH, body="Something went wrong")
    ok = await greenhouse.submit_flow(
        page,
        [],
        job_url="https://x",
        answers={"name": "A B", "email": "e", "phone": "p"},
        resume_path="",
    )
    assert ok is False


async def test_lever_happy_path():
    present = [
        "input[name='name']",
        "input[name='email']",
        "input[name='phone']",
        "input[type='file']",
        "button[type='submit']",
    ]
    page = FakePage(present)
    ok = await lever.submit_flow(
        page,
        [],
        job_url="https://y",
        answers={"name": "Meek", "email": "m@x.co", "phone": "1"},
        resume_path="/tmp/r.pdf",
    )
    assert ok is True


async def test_fill_first_tries_selectors_in_order():
    page = FakePage(["input[name='email']"])
    attempts: list = []
    assert (
        await fill_first(
            page, ["#email", "input[name='email']"], "v", "email", attempts
        )
        is True
    )
    assert page.filled["input[name='email']"] == "v"


async def test_fill_first_false_when_nothing_matches():
    attempts: list = []
    assert await fill_first(FakePage([]), ["#nope"], "v", "s", attempts) is False


async def test_upload_false_without_file_input():
    assert await upload_resume(FakePage([]), ["input[type='file']"], "/x", []) is False


async def test_state_store_roundtrip():
    s = FormStateStore()
    assert await s.load("k") is None
    await s.save("k", {"step": "filled"})
    assert (await s.load("k"))["step"] == "filled"


async def test_looks_submitted():
    assert await looks_submitted(FakePage([], body="Thank you for applying")) is True
    assert await looks_submitted(FakePage([], body="Error 500")) is False
