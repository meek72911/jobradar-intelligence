from app.lib.eligibility import geography, screen
from app.acquisition.normalize import normalize_job

def job(title="Software Developer Intern", loc="Remote India", desc="Freshers may apply. Build web applications and test features. Show a portfolio of personal projects. Learn from mentors."):
    return {"title":title,"locations":[loc],"description":desc}

def test_valid_portfolio_fresher():
    assert screen(job())["tier"]=="review"

def test_senior_is_not_junior():
    assert screen(job(title="Senior Software Engineer"))["tier"]=="reject"

def test_us_remote_is_not_india():
    assert geography("Remote - US")=="outside"
    assert screen(job(loc="Remote - US"))["tier"]=="reject"

def test_unknown_remote_not_verified():
    assert screen(job(loc="Remote"))["tier"]=="conditional"

def test_pune_allowed():
    assert screen(job(loc="Pune hybrid"))["tier"]=="review"

def test_work_experience_required():
    assert screen(job(desc="Required: 3 years of professional software engineering experience. Build web applications with React and APIs for clients."))["tier"]=="reject"

def test_preferred_experience_not_blocked():
    assert screen(job(desc="Freshers welcome. Build web applications and test features. Portfolio of personal projects accepted. 3 years of experience preferred."))["tier"]=="review"

def test_technical_degree_and_cohort():
    assert screen(job(desc="Graduated in 2023 or earlier: BE, B.Tech, BCA, MCA or M.Sc. in CS, IT, AI, ML, Data Science. Complete academic projects."))["tier"]=="reject"
    assert screen(job(desc="Bachelor's degree in computer science required. Build web applications using modern frameworks and maintain tests."))["tier"]=="reject"

def test_equivalent_portfolio_accepted():
    assert screen(job(desc="Bachelor's degree in computer science or equivalent practical experience. Show your portfolio or personal projects. Build web applications."))["tier"]=="review"

def test_enrolled_students_only():
    assert screen(job(desc="Currently enrolled in a university degree. Build web applications and test features. Work with mentors and modern development tools."))["tier"]=="reject"

def test_closed_role_and_fee():
    assert screen(job(desc="This role is closed. Build web applications and test features. Show a portfolio of personal projects. Learn from mentors."))["tier"]=="reject"
    assert screen(job(desc="Unpaid internship. Build web applications and test features. Show a portfolio of personal projects. Learn from mentors."))["tier"]=="reject"
    assert screen(job(desc="We never charge application fees. Freshers may apply. Build web applications and test features. Show a portfolio of personal projects."))["tier"]=="review"

def test_requires_actual_store_launch():
    assert screen(job(desc="Shipped at least one app to a store in React Native or Flutter. Build cross-platform apps and test features. Show a portfolio."))["tier"]=="reject"

def test_modified_date_is_not_original():
    j=normalize_job({},origin={"kind":"greenhouse","payload":{"id":1,"title":"Software Engineer","updated_at":"2026-12-17"},"source_url":"https://example.com"})["job"]
    assert j["date_posted"] is None

def test_be_verb_is_not_degree():
    assert screen(job(desc="You will be working with mentors. No prior experience needed. Degree not required. Build web applications and show your portfolio."))["tier"]=="review"

def test_no_nav_or_service_cards():
    from scripts.career_cards import extract_cards
    body = """<html><header><a href='/services/software-development'>Software Development</a></header>
    <main><section><article><h3>Web Developer Intern</h3><p>Remote India. Freshers welcome. Apply for the role.</p><a href='/careers/web-intern'>Apply Now</a></article></section></main></html>"""
    cards=extract_cards(body,"https://example.com/careers")
    assert any(x["title"]=="Web Developer Intern" and "https://example.com/careers/web-intern" in x["links"] for x in cards)
    assert all(x["title"]!="Software Development" for x in cards)
