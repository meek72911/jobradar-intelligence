from app.acquisition.career_collect import extract_career_page
import json

def test_jsonld_full_jd_and_all_titles():
    jd = "<p>Responsibilities</p>" + "<p>Long description " + "abcdef " * 2000 + "</p>"
    raw = {"@context":"https://schema.org","@graph":[
        {"@type":"JobPosting","title":"Vice President","url":"/jobs/123","description":jd,
         "identifier":{"value":"123"},"datePosted":"2026-12-15","jobLocationType":"TELECOMMUTE",
         "applicantLocationRequirements":[{"@type":"Country","name":"India"}]},
        {"@type":["Thing","JobPosting"],"name":"Moonshot Wizard","url":"/jobs/124",
         "description":"<p>Launch experiments.</p>"}]}
    result = extract_career_page("<script type='application/ld+json'>"+json.dumps(raw)+"</script>",
                                 "https://example.test/careers")
    assert len(result["jobs"]) == 2
    a = result["jobs"][0]
    assert len(a["description"]) > 12000
    assert a["raw"]["description"] == jd
    assert a["locations"] == ["Remote: India"]
    assert a["date_posted"] == "2026-12-15"
    assert a["source_job_id"] == "123"
    assert a["description_complete"]
    assert sorted(result["role_urls"]) == ["https://example.test/jobs/123", "https://example.test/jobs/124"]

def test_page_link_discovery_does_not_gate_roles_on_title():
    body = """<h1>Careers</h1><a href="/jobs/engineering">Engineering</a>
              <a href="/jobs/123?utm_source=ads">Moonshot Wizard</a>
              <a href="/openings/456">See role</a><a href="/career?gh_jid=789">Details</a>
              <a rel="next" href="/jobs?page=2">Next</a>
              <iframe src="https://jobs.lever.co/company"></iframe>
              <script>const board="https:\\/\\/boards.greenhouse.io/example"</script>
              <a href="/privacy">Privacy</a>"""
    r = extract_career_page(body, "https://example.test/jobs")
    assert "https://example.test/jobs/123" in r["role_urls"]
    assert "https://example.test/openings/456" in r["role_urls"]
    assert "https://example.test/career?gh_jid=789" in r["role_urls"]
    assert "https://example.test/jobs/engineering" not in r["role_urls"]
    assert r["next_urls"] == ["https://example.test/jobs?page=2"]
    assert set(r["ats_urls"]) == {"https://jobs.lever.co/company","https://boards.greenhouse.io/example"}
    assert not r["jobs"]

def test_custom_role_detail_keeps_full_visible_text():
    long = "You will build software " * 200
    r=extract_career_page(f"""<header>Menu</header><main><h1>Product Builder</h1>
      <h2>Responsibilities</h2><p>{long}</p><a href="/apply/123">Apply now</a></main>
      <footer>Footer</footer>""", "https://example.test/careers/product-builder")
    j=r["jobs"][0]
    assert r["page_kind"]=="role_detail" and j["description_complete"]
    assert len(j["description"])>4000 and "Footer" not in j["description"]
    assert j["application_url"]=="https://example.test/apply/123"
    assert j["date_posted"] is None

def test_inline_cards_and_listing_only_snippet():
    r=extract_career_page("""<main><h1>Open positions</h1><article class="job-card"><h2>Engineer</h2>
      <p>Remote India</p><a href="/jobs/1">Details</a></article>
      <article class="job-card"><h2>Chief of Staff</h2><h3>Responsibilities</h3>
      <p>Manage cross-functional communication, strategic planning, partnerships and coordination between stakeholders throughout the organization. Support operating rhythms and prioritization.</p>
      <a href="/apply/2">Apply now</a></article></main>""","https://example.test/careers")
    assert r["page_kind"]=="career_listing"
    jobs={x["title"]:x for x in r["jobs"]}
    assert jobs["Engineer"]["description_status"]=="listing_only"
    assert jobs["Engineer"]["url"]=="https://example.test/jobs/1"
    assert jobs["Chief of Staff"]["description_status"]=="inline_role_text"
    assert jobs["Chief of Staff"]["application_url"]=="https://example.test/apply/2"

def test_generic_or_closed_is_not_live_job():
    body="""<main><h1>Careers at Acme</h1><p>What we offer</p>
            <a href="/jobs/openings">Openings</a></main>"""
    assert not extract_career_page(body,"https://example.test/careers")["jobs"]
    r=extract_career_page("<main><h1>Engineer</h1><p>This position has been filled</p></main>",
                          "https://example.test/jobs/123")
    assert r["closed_signal"] and not r["jobs"]

def test_marketing_category_paths_not_role_urls():
    result=extract_career_page("""<main><h1>Careers</h1>
      <a href="/careers/department/engineering">Engineering</a>
      <a href="/roles/designers">For designers</a>
      <a href="/careers/jobs/analytics-manager">Analytics Manager</a>
      <a href="/roles/business-systems">Business Systems</a></main>""", "https://example.test/careers")
    assert "https://example.test/roles/designers" not in result["role_urls"]
    assert "https://example.test/careers/jobs/analytics-manager" in result["role_urls"]
    assert "https://example.test/roles/business-systems" in result["role_urls"]

def test_custom_role_keeps_original_date_and_structured_location():
    result=extract_career_page("""<main><h1>Junior Developer</h1>
       <time itemprop="datePosted" datetime="2026-12-13">Dec 13</time>
       <div itemprop="jobLocation">Pune, India</div><h2>Requirements</h2>
       <p>Portfolio and projects accepted</p><a href="/apply/1">Apply</a></main>""",
       "https://example.test/careers/junior-developer")
    assert result["jobs"][0]["date_posted"] == "2026-12-13"
    assert result["jobs"][0]["locations"] == ["Pune, India"]

def test_card_heading_link_unknown_role_path_is_discovered():
    result=extract_career_page("""<main><h1>Open positions</h1><div class="job-card">
        <h2><a href="/frontend-engineer">Frontend Engineer</a></h2>
        <p>Remote India</p></div></main>""","https://example.test/careers")
    assert result["jobs"][0]["url"] == "https://example.test/frontend-engineer"
    assert result["jobs"][0]["description_status"] == "listing_only"
    assert "https://example.test/frontend-engineer" in result["role_urls"]
