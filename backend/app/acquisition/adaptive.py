"""Adaptive extraction slice (stdlib html.parser based).

- dom_text_blocks(): flat text blocks with tag/attrs-subset/text/depth/path.
- score_candidate(): per-field (title/location/description/...) relevance.
- propose_selectors(): minimal CSS paths (tag+class, depth capped at 4).
- to_config()/validate_config(): versioned AdapterConfig helpers.
- bump_version()/rollback(): last-good history, failed updates never destroy.
Stdlib only.
"""

from __future__ import annotations

import copy
import re
from html.parser import HTMLParser
from typing import Any

_SKIP_TAGS = frozenset({"script", "style", "nav", "footer"})
_VOID_TAGS = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
        "circle",
        "path",
        "rect",
        "use",
    }
)

_JOB_KEYWORDS = (
    "responsib",
    "requirement",
    "qualification",
    "experience",
    "benefit",
    "salary",
    "about the",
    "what you",
    "you will",
    "role",
    "overview",
    "apply",
    "skills",
    "nice to have",
    "preferred",
)
_LOCATION_RE = re.compile(
    r"remote|hybrid|on[\s\-]?site|new york|san francisco|los angeles|"
    r"chicago|boston|seattle|austin|london|berlin|toronto|"
    r"[A-Za-z]+,\s*[A-Z]{2}\b|\b[A-Z]{2}\s*\d{5}\b|"
    r"\b(CA|NY|TX|WA|MA|IL|PA|GA|FL|CO|OR|VA|DC|USA|U\.S\.|UK|India|Germany)\b",
    re.IGNORECASE,
)
_DATE_RE = re.compile(
    r"\b(20\d{2}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|"
    r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+"
    r"\d{1,2},?\s+20\d{2})\b",
    re.IGNORECASE,
)
_SELECTOR_PART_RE = re.compile(
    r"^([a-zA-Z][a-zA-Z0-9]*)?(?:#([\w\-]+))?(?:\.([\w\-.]+))?$"
)


class _BlockParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack: list[Any] = []
        self.blocks: list[dict[str, Any]] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[Any]) -> None:
        t = (tag or "").lower()
        if t in _SKIP_TAGS:
            self._skip += 1
        if t not in _VOID_TAGS:
            try:
                self.stack.append((t, dict(attrs)))
            except (TypeError, ValueError):
                self.stack.append((t, {}))

    def handle_startendtag(self, tag: str, attrs: list[Any]) -> None:
        return None  # self-closed: no stack push, no text owner change

    def handle_endtag(self, tag: str) -> None:
        t = (tag or "").lower()
        if t in _SKIP_TAGS and self._skip > 0:
            self._skip -= 1
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == t:
                del self.stack[i:]
                break

    def handle_data(self, data: str) -> None:
        if self._skip:
            return
        text = re.sub(r"\s+", " ", data or "").strip()
        if not text:
            return
        if self.stack:
            tag, attrs = self.stack[-1]
        else:
            tag, attrs = ("body", {})
        subset: dict[str, str] = {}
        if isinstance(attrs, dict):
            if attrs.get("class"):
                subset["class"] = str(attrs["class"])
            if attrs.get("id"):
                subset["id"] = str(attrs["id"])
        self.blocks.append(
            {
                "tag": tag,
                "attrs": subset,
                "text": text,
                "depth": len(self.stack),
                "path": [t for t, _ in self.stack],
            }
        )


def dom_text_blocks(html: str) -> list[dict[str, Any]]:
    """Flatten HTML into text blocks; skips script/style/nav/footer."""
    parser = _BlockParser()
    try:
        parser.feed(html or "")
        parser.close()
    except Exception:
        return parser.blocks
    return parser.blocks


def _clamp01(value: float) -> float:
    return round(max(0.0, min(1.0, float(value))), 3)


def _context_of(block: dict[str, Any]) -> str:
    tag = str(block.get("tag") or "").lower()
    attrs = block.get("attrs") or {}
    path = block.get("path") or []
    bits = [str(p).lower() for p in path]
    bits += [
        tag,
        str(attrs.get("class") or "").lower(),
        str(attrs.get("id") or "").lower(),
    ]
    return " ".join(bits)


def _score_title(text: str, tag: str, ctx: str) -> float:
    length = len(text)
    score = 0.15
    if tag == "h1":
        score += 0.40
    elif tag == "h2" or tag == "title":
        score += 0.30
    elif tag == "h3":
        score += 0.15
    elif tag in ("a", "span", "div", "p", "li", "strong"):
        score += 0.02
    if 8 <= length <= 120:
        score += 0.20
    elif 120 < length <= 200:
        score += 0.05
    else:
        score -= 0.20
    if re.search(
        r"job[-_ ]?title|posting[-_ ]?title|position|headline|role[-_ ]?name", ctx
    ):
        score += 0.15
    if _DATE_RE.search(text):
        score -= 0.15
    if _LOCATION_RE.search(text) and length < 60:
        score -= 0.10
    return score


def _score_location(text: str, tag: str, ctx: str) -> float:
    length = len(text)
    score = 0.10
    if length <= 80:
        score += 0.25
    elif length > 150:
        score -= 0.25
    if _LOCATION_RE.search(text):
        score += 0.45
    if re.search(r"loc|geo|place|address|workplace", ctx):
        score += 0.20
    if _DATE_RE.search(text):
        score -= 0.20
    if tag in ("span", "div", "p", "li", "dd", "td"):
        score += 0.05
    return score


def _score_description(text: str, tag: str, ctx: str) -> float:
    length = len(text)
    score = 0.10
    if tag in ("article", "section", "main"):
        score += 0.25
    elif tag in ("div", "p", "ul", "ol", "li", "td"):
        score += 0.15
    if 200 <= length <= 4000:
        score += 0.45
    elif 80 <= length < 200:
        score += 0.20
    elif 4000 < length <= 8000:
        score += 0.25
    else:
        score -= 0.30
    lowered = text.lower()
    hits = sum(1 for kw in _JOB_KEYWORDS if kw in lowered)
    if hits >= 3:
        score += 0.30
    elif hits >= 1:
        score += 0.18
    if re.search(r"descri|content|body|detail|posting|about", ctx):
        score += 0.15
    return score


def _score_generic(text: str, tag: str, ctx: str, field: str) -> float:
    length = len(text)
    score = 0.10
    if tag in ("h1", "h2", "h3"):
        score += 0.15
    if 20 <= length <= 2000:
        score += 0.20
    lowered = text.lower()
    if any(kw in lowered for kw in _JOB_KEYWORDS):
        score += 0.15
    if field and re.search(re.escape(field), ctx):
        score += 0.20
    return score


def score_candidate(block: dict[str, Any], field_hint: str) -> float:
    """Score one text block for a field (title/location/description/...)."""
    if not isinstance(block, dict):
        return 0.0
    field = str(field_hint or "").lower()
    tag = str(block.get("tag") or "").lower()
    text = str(block.get("text") or "")
    if not text.strip():
        return 0.0
    ctx = _context_of(block)
    if field == "title":
        return _clamp01(_score_title(text, tag, ctx))
    if field == "location":
        return _clamp01(_score_location(text, tag, ctx))
    if field == "description":
        return _clamp01(_score_description(text, tag, ctx))
    return _clamp01(_score_generic(text, tag, ctx, field))


def _selector_for(block: dict[str, Any]) -> str:
    path = [str(p) for p in (block.get("path") or []) if p]
    tag = str(block.get("tag") or "div").lower() or "div"
    if not path or path[-1].lower() != tag:
        path = path + [tag]
    window = path[-4:]
    attrs = block.get("attrs") or {}
    parts: list[str] = []
    for i, raw in enumerate(window):
        clean = re.sub(r"[^a-z0-9]", "", raw.lower()) or "div"
        if i == len(window) - 1:
            ident = str(attrs.get("id") or "").split()
            classes = str(attrs.get("class") or "").split()
            if ident:
                ident_name = re.sub(r"[^\w\-]", "", ident[0])
                parts.append(f"{clean}#{ident_name}")
            elif classes:
                cls = re.sub(r"[^\w\-]", "", classes[0])
                parts.append(f"{clean}.{cls}" if cls else clean)
            else:
                parts.append(clean)
        else:
            parts.append(clean)
    return " > ".join(parts)


def propose_selectors(blocks: list[dict[str, Any]], field: str) -> list[dict[str, Any]]:
    """Propose minimal CSS selectors for a field, sorted by confidence."""
    if not blocks:
        return []
    scored = []
    for block in blocks:
        if not isinstance(block, dict):
            continue
        if not str(block.get("text") or "").strip():
            continue
        scored.append((score_candidate(block, field), block))
    scored.sort(key=lambda item: item[0], reverse=True)
    out: list[dict[str, Any]] = []
    seen = set()
    for confidence, block in scored:
        selector = _selector_for(block)
        if selector in seen:
            continue
        seen.add(selector)
        out.append(
            {
                "selector": selector,
                "value": block.get("text", ""),
                "confidence": round(float(confidence), 3),
            }
        )
        if len(out) >= 3:
            break
    return out


def to_config(selectors_by_field: dict[str, Any], version: int = 1) -> dict[str, Any]:
    """Build a versioned AdapterConfig dict from selectors by field."""
    try:
        ver = int(version)
    except (TypeError, ValueError):
        ver = 1
    normalized: dict[str, Any] = {}
    for field, selectors in (selectors_by_field or {}).items():
        if isinstance(selectors, dict):
            selectors = [selectors]
        elif isinstance(selectors, str):
            selectors = [{"selector": selectors}]
        normalized[str(field)] = list(selectors or [])
    return {"version": ver, "selectors": normalized, "history": []}


def _normalize_selector_entry(entry: Any) -> dict[str, Any]:
    if isinstance(entry, str):
        return {"selector": entry, "confidence": 0.5}
    if isinstance(entry, dict):
        out = dict(entry)
        out.setdefault("confidence", 0.5)
        return out
    return {"selector": "", "confidence": 0.0}


def _parse_selector(selector: str) -> list[dict[str, Any]]:
    parts = []
    for chunk in str(selector or "").split(">"):
        chunk = chunk.strip()
        if not chunk:
            continue
        match = _SELECTOR_PART_RE.match(chunk)
        if not match:
            return []
        tag, ident, classes = match.groups()
        parts.append(
            {
                "tag": (tag or "").lower(),
                "id": ident or "",
                "classes": classes.split(".") if classes else [],
            }
        )
    return parts


def _selector_matches(selector: str, block: dict[str, Any]) -> bool:
    parts = _parse_selector(selector)
    if not parts:
        return False
    path = [str(p).lower() for p in (block.get("path") or [])]
    tag = str(block.get("tag") or "").lower()
    if not path or path[-1] != tag:
        path = path + [tag]
    if len(path) < len(parts):
        return False
    attrs = block.get("attrs") or {}
    block_classes = str(attrs.get("class") or "").split()
    block_id = str(attrs.get("id") or "").split()
    block_id = block_id[0] if block_id else ""
    leaf = parts[-1]
    if leaf["tag"] and leaf["tag"] != tag:
        return False
    if leaf["id"] and leaf["id"] != block_id:
        return False
    for cls in leaf["classes"]:
        if cls not in block_classes:
            return False
    ancestors = path[-(len(parts)) : -1] if len(parts) > 1 else []
    for part, actual in zip(parts[:-1], ancestors):
        if part["tag"] and part["tag"] != actual:
            return False
    return True


def validate_config(
    config: dict[str, Any],
    blocks: list[dict[str, Any]],
    schema_fields: list[str],
) -> dict[str, Any]:
    """Validate that every schema field extracts non-empty via the config."""
    selectors = (config or {}).get("selectors", {}) or {}
    blocks = blocks or []
    extracted: dict[str, str] = {}
    confidences: list[float] = []
    for field in schema_fields or []:
        entries = selectors.get(field) or []
        if isinstance(entries, (dict, str)):
            entries = [entries]
        value = ""
        best = 0.0
        for entry in entries:
            norm = _normalize_selector_entry(entry)
            sel = norm.get("selector") or ""
            try:
                conf = float(norm.get("confidence", 0.5))
            except (TypeError, ValueError):
                conf = 0.5
            for block in blocks:
                if not isinstance(block, dict):
                    continue
                text = str(block.get("text") or "").strip()
                if text and _selector_matches(sel, block):
                    value = text
                    best = conf
                    break
            if value:
                break
        extracted[field] = value
        if value:
            confidences.append(best)
    missing = [f for f in (schema_fields or []) if not extracted.get(f)]
    confidence = round(sum(confidences) / len(confidences), 3) if confidences else 0.0
    return {
        "ok": len(missing) == 0,
        "missing": missing,
        "confidence": confidence,
        "extracted": extracted,
    }


def bump_version(
    old_config: dict[str, Any], new_selectors: dict[str, Any]
) -> dict[str, Any]:
    """New config with version+1; previous kept under 'history'."""
    old = old_config or {}
    try:
        old_version = int(old.get("version", 0))
    except (TypeError, ValueError):
        old_version = 0
    snapshot = {
        "version": old_version,
        "selectors": copy.deepcopy(old.get("selectors", {}) or {}),
    }
    history = copy.deepcopy(old.get("history", []) or [])
    history.append(snapshot)
    return {
        "version": old_version + 1,
        "selectors": copy.deepcopy(new_selectors or {}),
        "history": history,
    }


def rollback(config: dict[str, Any]) -> dict[str, Any]:
    """Restore the last-good config; never destroys earlier history."""
    cfg = config or {}
    history = list(cfg.get("history", []) or [])
    if not history:
        return copy.deepcopy(cfg)
    snapshot = copy.deepcopy(history[-1])
    return {
        "version": snapshot.get("version", 0),
        "selectors": copy.deepcopy(snapshot.get("selectors", {})),
        "history": history[:-1],
    }


class AdapterConfig:
    """Namespace wrapper around the module-level config helpers."""

    @staticmethod
    def to_config(
        selectors_by_field: dict[str, Any], version: int = 1
    ) -> dict[str, Any]:
        return to_config(selectors_by_field, version)

    @staticmethod
    def validate(
        config: dict[str, Any],
        blocks: list[dict[str, Any]],
        schema_fields: list[str],
    ) -> dict[str, Any]:
        return validate_config(config, blocks, schema_fields)

    @staticmethod
    def bump(
        old_config: dict[str, Any], new_selectors: dict[str, Any]
    ) -> dict[str, Any]:
        return bump_version(old_config, new_selectors)

    @staticmethod
    def rollback(config: dict[str, Any]) -> dict[str, Any]:
        return rollback(config)
