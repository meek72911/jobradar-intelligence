---
name: company-discovery
description: Add a company to the people registry and crawl its official pages. Use when asked to add or refresh a company.
---
Inputs: name, domain, optional ATS (greenhouse|lever|ashby) and slug.
Steps: POST /people/companies; POST /people/refresh {company_id}; inspect crawl stats (pages_ok, robots_blocked).
Outputs: jobs snapshot, people with evidence.
Validate: `pytest tests/people -k "robots or rebrand or ssrf"`. Never crawl pages disallowed by robots.txt.
