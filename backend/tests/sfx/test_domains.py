import pytest

from scoutforge.identity import company_id
from scoutforge.urls import is_ip_literal, same_site
from scoutforge.urls import registrable_domain as rd


@pytest.mark.parametrize(
    "host,expect",
    [
        ("company.co.in", "company.co.in"),
        ("www.company.co.in", "company.co.in"),
        ("a.b.company.co.uk", "company.co.uk"),
        ("x.company.com.au", "company.com.au"),
        ("project.github.io", "project.github.io"),
        ("jobs.acme.com", "acme.com"),
        ("myapp.herokuapp.com", "myapp.herokuapp.com"),
        ("a.pages.dev", "a.pages.dev"),
        ("bücher.de", "xn--bcher-kva.de"),
        ("BÜCHER.de.", "xn--bcher-kva.de"),
        ("example.com:8080", "example.com"),
        ("1.2.3.4", "1.2.3.4"),
        ("[::1]", "::1"),
        ("localhost", "localhost"),
        ("co.uk", "co.uk"),
    ],
)
def test_registrable_domain(host, expect):
    assert rd(host) == expect


@pytest.mark.parametrize(
    "bad",
    [
        "exa mple.com",
        "a..b.com",
        "-bad.com",
        "evil.com@x.com",
        "",
        "a/b.com",
        "x" * 64 + ".com",
        "ex_ample.com?x",
    ],
)
def test_malformed_hosts_rejected(bad):
    assert rd(bad) == "" or bad == "ex_ample.com?x" and rd(bad) == ""


def test_same_site_uses_psl_not_naive_split():
    assert not same_site(
        "https://a.github.io/", "https://b.github.io/"
    )  # unrelated tenants of a private suffix
    assert not same_site("https://acme.co.uk/", "https://evil.co.uk/")
    assert same_site("https://jobs.acme.com/x", "https://www.acme.com/")
    assert not same_site("http://1.2.3.4/", "http://1.2.3.5/") and same_site(
        "http://1.2.3.4/a", "http://1.2.3.4/b"
    )
    assert not same_site(
        "http://exa mple.com/", "http://exa mple.com/"
    )  # malformed never matches itself


def test_company_identity_is_single_source():
    assert (
        company_id("www.acme.co.in")
        == company_id("jobs.acme.co.in:443")
        != company_id("acme.in")
    )
    assert is_ip_literal("[::1]") and not is_ip_literal("acme.com")
