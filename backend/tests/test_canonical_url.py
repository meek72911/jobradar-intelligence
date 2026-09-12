"""Canonical job-URL normalization: branch coverage for edge cases.

Pure stdlib — deterministic, no network, no DB.
"""

from app.acquisition import canonical_url as cu
from app.acquisition.canonical_url import normalize, same_job_url


def test_empty_and_blank():
    assert normalize("") == ""
    assert normalize("   ") == ""
    assert normalize(None) == ""  # type: ignore[arg-type]


def test_bare_host_gets_https():
    assert normalize("acme.com/jobs/123") == "https://acme.com/jobs/123"
    assert normalize("ACME.COM/Jobs") == "https://acme.com/Jobs"


def test_protocol_relative():
    assert normalize("//acme.com/jobs") == "https://acme.com/jobs"


def test_unresolvable_relative_uses_path_only():
    assert cu._normalize_relative("jobs/123?utm_source=x&b=2") == "jobs/123?b=2"
    assert cu._normalize_relative("/jobs/?") == "/jobs"
    assert normalize("???") == "/"


def test_scheme_host_case_and_default_ports():
    assert normalize("HTTPS://ACME.COM:443/jobs/") == "https://acme.com/jobs"
    assert normalize("http://acme.com:80/jobs") == "http://acme.com/jobs"
    assert normalize("https://acme.com:8443/jobs") == "https://acme.com:8443/jobs"


def test_bad_port_is_dropped():
    assert normalize("http://example.com:abc/jobs") == "http://example.com/jobs"


def test_no_host_returns_empty():
    assert normalize("https:///jobs") == ""


def test_ipv6_bracketed():
    assert normalize("http://[::1]:8080/jobs") == "http://[::1]:8080/jobs"
    assert normalize("http://[::1]/") == "http://[::1]/"


def test_trailing_slash_and_root():
    assert normalize("https://acme.com/jobs/") == "https://acme.com/jobs"
    assert normalize("https://acme.com/") == "https://acme.com/"
    assert normalize("https://acme.com") == "https://acme.com/"


def test_tracking_params_dropped():
    out = normalize(
        "https://acme.com/j?utm_source=google&utm_medium=cpc&fbclid=ABC&gclid=1&ref=home&msclkid=2&_ga=3&srs=4"
    )
    assert out == "https://acme.com/j"
    assert normalize("https://acme.com/j?UTM_SOURCE=x") == "https://acme.com/j"


def test_empty_values_dropped_and_sort_stable():
    out = normalize("https://acme.com/j?z=1&empty=&a=2&Z=0")
    assert out == "https://acme.com/j?a=2&Z=0&z=1"


def test_original_case_preserved():
    out = normalize("https://acme.com/j?gh_JID=AbC123&jobId=x9")
    assert "gh_JID=AbC123" in out and "jobId=x9" in out


def test_base_resolution():
    assert (
        normalize("/jobs/123", base="https://acme.com/careers")
        == "https://acme.com/jobs/123"
    )
    assert same_job_url(
        "/jobs/123?a=1", "https://acme.com/jobs/123?a=1", base="https://acme.com"
    )


def test_same_job_url():
    assert same_job_url("https://acme.com/a/", "https://acme.com/a")
    assert same_job_url("HTTPS://acme.com:443/a?utm_x=1", "https://acme.com/a")
    assert not same_job_url("https://acme.com/a", "https://acme.com/b")


def test_identifier_helpers():
    assert cu._looks_like_identifier("abc-123_X.~") is True
    assert cu._looks_like_identifier("") is False
    assert cu._looks_like_identifier("   ") is False
    assert cu._looks_like_identifier("x" * 129) is False
    assert cu._looks_like_identifier("has space") is False
    assert cu._is_tracking_param("utm_campaign") is True
    assert cu._is_tracking_param("FBCLID") is True
    assert cu._is_tracking_param("job_id") is False
    assert cu._is_keep_param("lever-abc", "req_123") is True
    assert cu._is_keep_param("lever-abc", "not an id!!") is False
    assert cu._is_keep_param("job_id", "abc123") is True
    assert cu._is_keep_param("job_id", "has space") is False
    assert cu._is_keep_param("title", "engineer") is False


def test_relative_query_sort_and_lowercase():
    out = cu._normalize_relative("p?B=2&a=1&utm_x=9&EMPTY=")
    assert out == "p?a=1&b=2"
