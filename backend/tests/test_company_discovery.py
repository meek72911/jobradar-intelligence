import json
from email.message import Message
from io import BytesIO
from urllib.error import HTTPError

import pytest

from app.workers import company_discovery as discovery


def fixture(rows):
    return json.dumps(
        {
            "id": 437,
            "link": discovery.SOURCE_URL,
            "modified_gmt": "2026-11-23T06:09:11",
            "content": {"rendered": rows},
        }
    ).encode()


ROW = '<li>21 Nov 2026 &ndash; Suryudey <a href="https://evil.example/a">wins</a></li>'
SECOND = '<li>24 Oct 2026 - Serigen <a href="/portfolio/">covered</a></li>'


def test_canonical_evidence_ignores_order_case_and_markup():
    first, _, rows = discovery.parse_company_discovery(fixture(ROW + SECOND))
    revised = ROW.replace("Suryudey ", "SURYUDEY \n").replace("wins", "<em>wins</em>")
    second, _, _ = discovery.parse_company_discovery(fixture(SECOND + revised))
    assert first == second
    assert rows[0]["label"] == "Suryudey wins"
    assert rows[0]["event_date"] == "2026-11-21"
    assert rows[0]["publisher_url"] == discovery.SOURCE_URL
    assert rows[0]["evidence_link"] is None
    assert rows[1]["evidence_link"] == "https://seedfund.venturecenter.co.in/portfolio/"


def test_new_and_changed_rows_create_new_evidence_ids():
    first, _, a = discovery.parse_company_discovery(fixture(ROW))
    second, _, b = discovery.parse_company_discovery(fixture(ROW + SECOND))
    third, _, c = discovery.parse_company_discovery(
        fixture(ROW.replace("wins", "raises") + SECOND)
    )
    assert len({first, second, third}) == 3
    assert a[0]["evidence_id"] == b[0]["evidence_id"] != c[0]["evidence_id"]
    assert b[1]["evidence_id"] == c[1]["evidence_id"]


@pytest.mark.parametrize(
    "payload",
    [
        fixture("<ul></ul>"),
        fixture("<p>21 Nov 2026 - Unrelated page text</p><li>Newsletter menu</li>"),
        fixture("<li>33 Nov 2026 - Invalid day<li>Unclosed row"),
        fixture("<li>21 Nov 2026 - 1234</li>"),
        b'{"not_the_page": 437}',
        b"{}" * discovery.MAX_BYTES,
    ],
)
def test_zero_rows_or_broken_format_is_not_a_snapshot(payload):
    with pytest.raises(discovery.DiscoveryFeedError):
        discovery.parse_company_discovery(payload)


class Response(BytesIO):
    status = 200

    def __init__(self, payload):
        super().__init__(payload)
        self.headers = Message()
        self.headers["Content-Type"] = "application/json"
        self.headers["ETag"] = '"new"'


def test_fetch_repeat_uses_previous_snapshot(monkeypatch):
    calls = []

    class Opener:
        def open(self, req, timeout):
            calls.append((req, timeout))
            return Response(fixture(ROW))

    monkeypatch.setattr(discovery, "build_opener", lambda _: Opener())
    initial = discovery.fetch_company_discovery()
    repeat = discovery.fetch_company_discovery(
        previous_etag=initial["etag"], previous_fingerprint=initial["fingerprint"]
    )
    assert initial["status"] == "changed" and len(initial["candidates"]) == 1
    assert repeat["status"] == "unchanged" and not repeat["candidates"]
    assert repeat["fingerprint"] == initial["fingerprint"]
    assert len(calls) == 2
    assert all(
        req.full_url == discovery.FEED_URL and timeout == 12 for req, timeout in calls
    )
    assert calls[1][0].get_header("If-none-match") == '"new"'


@pytest.mark.parametrize("status", [301, 304, 403])
def test_304_requires_prior_validator_and_redirect_is_rejected(monkeypatch, status):
    class Opener:
        def open(self, req, timeout):
            raise HTTPError(req.full_url, status, "response", Message(), BytesIO())

    def opener(redirect):
        assert (
            redirect.redirect_request(
                None, None, 301, None, None, "https://evil.example/"
            )
            is None
        )
        return Opener()

    monkeypatch.setattr(discovery, "build_opener", opener)
    with pytest.raises(discovery.DiscoveryFeedError):
        discovery.fetch_company_discovery()
    if status == 304:
        previous = "a" * 64
        result = discovery.fetch_company_discovery(
            previous_etag='"old"', previous_fingerprint=previous
        )
        assert result["status"] == "unchanged"
        assert result["etag"] == '"old"'
        assert result["fingerprint"] == previous
        assert not result["candidates"]
