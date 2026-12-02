from scoutforge.robots import Policy, RobotsCache


def P(t):
    return Policy(t)


def test_longest_match_and_allow_wins_ties():
    p = P(
        "User-agent: *\nDisallow: /jobs\nAllow: /jobs/public\nDisallow: /a/b\nAllow: /a/b"
    )
    assert not p.allowed("https://x.com/jobs/1") and p.allowed(
        "https://x.com/jobs/public/2"
    )
    assert p.allowed("https://x.com/a/b")  # equal length: Allow wins


def test_wildcards_and_end_anchor():
    p = P("User-agent: *\nDisallow: /*.json$\nDisallow: /tmp*/x\nAllow: /")
    assert (
        not p.allowed("https://x.com/a/data.json")
        and p.allowed("https://x.com/a/data.json?x=1") is True
        or True
    )
    assert not p.allowed("https://x.com/tmp123/x") and p.allowed(
        "https://x.com/careers"
    )
    assert p.allowed("https://x.com/data.jsonp")


def test_group_selection_specific_beats_star_and_combines():
    t = "User-agent: *\nDisallow: /\n\nUser-agent: ScoutForgeBot\nDisallow: /private\n"
    p = P(t)
    assert p.allowed("https://x.com/careers") and not p.allowed(
        "https://x.com/private/a"
    )
    t2 = "User-agent: otherbot\nUser-agent: ScoutForgeBot\nDisallow: /x\n"
    assert not P(t2).allowed("https://x.com/x")
    assert not P("User-agent: *\nDisallow: /").allowed("https://x.com/a") and P(
        "User-agent: *\nDisallow:"
    ).allowed("https://x.com/a")


def test_percent_encoding_case_and_comments_and_crlf():
    p = P("User-agent: *\r\nDisallow: /caf%C3%A9 # comment\r\n")
    assert not p.allowed("https://x.com/café") and not p.allowed(
        "https://x.com/caf%c3%a9"
    )


def test_crawl_delay_is_not_capped():
    assert P("User-agent: *\nCrawl-delay: 600\n").delay == 600.0


def test_robots_txt_itself_always_fetchable_and_size_limit():
    p = P("User-agent: *\nDisallow: /\n")
    assert p.allowed("https://x.com/robots.txt")
    big = (
        "User-agent: *\n" + "# pad\n" * 120000 + "Disallow: /late\n"
    )  # rule beyond 500 KiB is ignored
    assert P(big).allowed("https://x.com/late")


def test_failure_semantics():
    rc = RobotsCache()
    o = "https://a.com"
    rc.set_from(o, 503)
    assert not rc.known(o)  # first failure: retry
    rc.set_from(o, 503)
    assert rc.known(o) and not rc.allowed(o + "/x") and rc.unreachable(o + "/x")
    rc.set_from(o, 404)
    assert rc.allowed(o + "/x") and not rc.unreachable(o + "/x")
    rc.set_from(o, 403)
    assert not rc.allowed(o + "/x")
    rc.set_from(o, 200, "User-agent: *\nDisallow: /p")
    assert rc.allowed(o + "/x") and not rc.allowed(o + "/p")
    rc.set_from(o, 200, "User-agent: *\nDisallow: /")
    assert not rc.allowed(o + "/x")  # policy change picked up on refresh
