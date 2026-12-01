# JobRadar Intelligence PRD (MVP, built on the available JobFlow codebase)
Users ask in plain language; the system returns companies, jobs, public professionals, official links, publicly published business emails, evidence URLs, collection dates, confidence and status. Never invents, guesses or buys contact data.
A Jobs: Greenhouse/Lever/Ashby public APIs for registry companies; filter by city/role; link to official posting.
B People/companies: official team/about/leadership pages (robots.txt respected) and JSON-LD Person; current role, former and board/advisor flags; evidence per person.
C Hiring intelligence: role category (recruiting/engineering/leadership). Relevance is explained, never asserted: "recruiting-title person listed publicly", not "hiring manager" unless the title says so.
Non-goals: cold email, LinkedIn login scraping, CAPTCHA bypass, paid data, private/personal email, guessing patterns.
Acceptance (all enforced by tests/benchmark): every shown email has stored public-page evidence; 0 fabricated names/emails/URLs; same-name people at different companies never merged; former employees not shown as current; missing data says "NO PUBLIC BUSINESS EMAIL FOUND".
Cost: $0 per query (no paid APIs, no LLM). Latency: search is a DB read (ms); a company refresh is about 6 page fetches at 1 request/second/host (~10 s).
