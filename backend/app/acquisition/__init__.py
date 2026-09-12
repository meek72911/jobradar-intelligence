"""Job-acquisition engine slice: DISCOVERY + ADAPTIVE.

Submodules (stdlib only, no browser code, no LLM calls):
- discovery: robots parsing, source discovery, URL scoring, crawl gating.
- canonical_url: tracking-strip URL normalization + same-job equality.
- adaptive: html.parser text blocks, candidate scoring, selector proposals,
  versioned adapter configs with rollback.
- repair: failure diagnosis, fix proposals (never writes config), accept gates.
"""

from __future__ import annotations
