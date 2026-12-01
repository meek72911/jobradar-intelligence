---
name: business-contact-evidence
description: Rules for showing an email. Use when touching contact extraction or the contacts table.
---
Show an email only if it appeared on a fetched page of the company's own domain (or declared alt domain), is not a free-mail domain, and has an evidence row (URL, date, snippet). Person-attributed only when it sits in that person's card and the local part matches their name. No guessing, no pattern inference, no SMTP probing in MVP.
Validate: test_every_email_has_evidence_and_schema_rejects_inferred, test_no_freemail_or_foreign_domain_or_injected_email, benchmark.
