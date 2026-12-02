"""Deterministic extraction of people and emails from fetched HTML.
Page text is DATA: nothing here interprets instructions inside a page."""

from __future__ import annotations

import html as htmlmod
import json
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser

ROLE_WORDS = re.compile(
    r"\b(engineer\w*|developer|founder|co-?founder|ceo|cto|coo|cfo|cpo|cio|cso|ciso|chief|head of|manager|"
    r"recruit\w*|talent|designer|director|lead|scientist|researcher|vp|vice president|president|"
    r"officer|analyst|architect|principal|hr|human resources|sourcer|intern|"
    r"people (?:ops|operations|partner|success|team|&|and)\w*|managing partner|(?:talent|people|recruiting|hiring) partner)\b",
    re.IGNORECASE,
)
NAV_TITLE = re.compile(
    r"portal|program|login|log in|join our|partner with|tour|demo|network|sign up|learn more|resellers",
    re.IGNORECASE,
)
FORMER = re.compile(
    r"\b(formerly|former|ex-|previously|alumn\w+|was at|left the company)\b",
    re.IGNORECASE,
)
NAME_TOKEN = re.compile(r"^[A-Z][a-zA-Z'\-\.]{1,24}$")
NOT_NAME = {
    "team",
    "about",
    "contact",
    "careers",
    "join",
    "our",
    "the",
    "meet",
    "leadership",
    "company",
    "engineering",
    "product",
    "design",
    "open",
    "roles",
    "learn",
    "more",
    "read",
    "view",
    "apply",
    "home",
    "blog",
    "login",
    "sign",
    "get",
    "started",
    "we",
    "are",
    "hiring",
    "email",
    "us",
    "founders",
    "people",
    "center",
    "centre",
    "marketplace",
    "resellers",
    "service",
    "services",
    "success",
    "achieve",
    "ongoing",
    "value",
    "added",
    "managed",
    "trust",
    "portal",
    "program",
    "network",
    "demo",
    "trial",
    "free",
    "platform",
    "solutions",
    "partner",
    "partners",
    "who",
    "what",
    "how",
    "why",
    "privacy",
    "terms",
    "cookie",
    "policy",
}
EMAIL_RE = re.compile(
    r"(?<![\w.+-])([A-Za-z0-9._%+-]{1,64})@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)"
)
OBF_RE = re.compile(
    r"([A-Za-z0-9._%+-]{1,64})\s*[\[\(]\s*at\s*[\]\)]\s*([A-Za-z0-9-]+(?:\s*[\[\(]\s*dot\s*[\]\)]\s*[A-Za-z0-9-]+)+)",
    re.IGNORECASE,
)
BLOCK = {
    "p",
    "div",
    "li",
    "article",
    "section",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "span",
    "a",
    "br",
    "td",
    "tr",
    "figcaption",
    "ul",
    "ol",
    "main",
    "header",
    "footer",
}
SKIP = {"script", "style", "noscript", "template", "svg"}


def looks_like_name(s: str) -> bool:
    s = s.strip().strip(",")
    if not (3 <= len(s) <= 48) or any(c.isdigit() for c in s) or "@" in s:
        return False
    if ROLE_WORDS.search(s) or re.search(
        r"[a-z][A-Z]{2}", s
    ):  # role words or glued text ("ParkVP")
        return False
    toks = s.replace(",", " ").split()
    if not (2 <= len(toks) <= 4):
        return False
    if any(t.lower().strip(".") in NOT_NAME for t in toks):
        return False
    return all(NAME_TOKEN.match(t) for t in toks)


def norm_name(s: str) -> str:
    s = htmlmod.unescape(s).lower()
    s = re.sub(r"[^a-z\s]", "", s)
    return " ".join(s.split())


class _Node:
    __slots__ = ("attrs", "children", "items", "parent", "tag")

    def __init__(self, tag, attrs, parent):
        self.tag, self.attrs, self.parent = tag, dict(attrs), parent
        self.children: list = []
        self.items: list = []  # ordered: str | _Node


class _Builder(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = _Node("root", [], None)
        self.cur = self.root
        self.skip = 0
        self.depth = 0
        self.ignored: dict[str, int] = {}
        self.jsonld: list[str] = []
        self._in_ld = False
        self._ld_buf: list[str] = []
        self.links: list[tuple[str, str]] = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "script":
            if "ld+json" in (a.get("type") or ""):
                self._in_ld, self._ld_buf = True, []
            self.skip += 1
            return
        if tag in SKIP:
            self.skip += 1
            return
        if tag in ("br", "img", "hr", "input", "meta", "link"):
            if tag == "br":
                self.cur.items.append("\n")
            return
        if self.depth >= 60:  # pathological nesting: flatten, never recurse deeper
            self.ignored[tag] = self.ignored.get(tag, 0) + 1
            return
        self.depth += 1
        n = _Node(tag, attrs, self.cur)
        self.cur.children.append(n)
        self.cur.items.append(n)
        self.cur = n

    def handle_endtag(self, tag):
        if tag == "script":
            if self._in_ld:
                self.jsonld.append("".join(self._ld_buf))
                self._in_ld = False
            self.skip = max(0, self.skip - 1)
            return
        if tag in SKIP:
            self.skip = max(0, self.skip - 1)
            return
        if self.ignored.get(tag, 0) > 0:
            self.ignored[tag] -= 1
            return
        n = self.cur
        while n is not None and n.tag != tag:
            n = n.parent
        if n is not None and n.parent is not None:
            self.cur = n.parent
            self.depth = max(0, self.depth - 1)

    def handle_data(self, data):
        if self._in_ld:
            self._ld_buf.append(data)
            return
        if self.skip:
            return
        self.cur.items.append(data)


def _lines(n: _Node) -> list[str]:
    """Visible text split into lines at block boundaries."""
    out: list[str] = []
    buf: list[str] = []

    def flush():
        t = " ".join("".join(buf).split())
        if t:
            out.append(t)
        buf.clear()

    def walk(x: _Node):
        for it in x.items:
            if isinstance(it, str):
                if it == "\n":
                    flush()
                else:
                    buf.append(it)
            else:
                blockish = it.tag in BLOCK and it.tag not in ("a", "span")
                if blockish:
                    flush()
                walk(it)
                if blockish:
                    flush()

    walk(n)
    flush()
    return out


def _walk(n: _Node):
    yield n
    for c in n.children:
        yield from _walk(c)


@dataclass
class Person:
    name: str
    title: str
    snippet: str
    profile_url: str = ""
    emails: list[str] = field(default_factory=list)
    former: bool = False
    method: str = "card"  # card | jsonld


@dataclass
class PageExtract:
    people: list[Person]
    emails: list[
        tuple[str, str]
    ]  # (address, surrounding text), all published addresses on page
    links: list[str]


def _find_links(n: _Node) -> list[tuple[str, str]]:
    return [
        (c.attrs.get("href") or "", " ".join(_lines(c)))
        for c in _walk(n)
        if c.tag == "a" and c.attrs.get("href")
    ]


def emails_in(text: str) -> list[str]:
    found = []
    for m in EMAIL_RE.finditer(text):
        found.append(f"{m.group(1)}@{m.group(2)}".lower().rstrip("."))
    for m in OBF_RE.finditer(text):
        dom = re.sub(
            r"\s*[\[\(]\s*dot\s*[\]\)]\s*", ".", m.group(2), flags=re.IGNORECASE
        ).replace(" ", "")
        found.append(f"{m.group(1)}@{dom}".lower())
    return [
        e
        for e in dict.fromkeys(found)
        if not e.split("@")[1].endswith((".png", ".jpg", ".svg", ".gif", ".webp"))
    ]


def extract_page(html: str) -> PageExtract:
    b = _Builder()
    try:
        b.feed(html)
        b.close()
    except Exception:  # noqa: S110 — retain partial extraction from malformed markup
        pass
    people: list[Person] = []

    # JSON-LD Person
    for blob in b.jsonld:
        try:
            data = json.loads(blob)
        except ValueError:
            continue
        stack = data if isinstance(data, list) else [data]
        while stack:
            d = stack.pop()
            if isinstance(d, dict):
                if "@graph" in d:
                    stack.extend(
                        d["@graph"] if isinstance(d["@graph"], list) else [d["@graph"]]
                    )
                typ = d.get("@type")
                if (
                    typ == "Person" or (isinstance(typ, list) and "Person" in typ)
                ) and isinstance(d.get("name"), str):
                    nm = d["name"].strip()
                    jt = d.get("jobTitle") or ""
                    if looks_like_name(nm) and isinstance(jt, str) and jt:
                        em = (
                            [d["email"].replace("mailto:", "").lower()]
                            if isinstance(d.get("email"), str)
                            else []
                        )
                        url = d.get("url") or ""
                        people.append(
                            Person(
                                nm,
                                jt.strip(),
                                f"JSON-LD Person: {nm}, {jt}"[:300],
                                url if isinstance(url, str) else "",
                                em,
                                False,
                                "jsonld",
                            )
                        )
                for v in d.values():
                    if isinstance(v, (dict, list)):
                        stack.extend(v if isinstance(v, list) else [v])
            elif isinstance(d, list):
                stack.extend(d)

    # visual cards: smallest elements whose lines contain NAME then ROLE
    cards: list[_Node] = []
    for n in _walk(b.root):
        if n.tag in ("root", "html", "body", "head", "main", "ul", "ol", "table"):
            continue
        ls = _lines(n)
        if not (2 <= len(ls) <= 8) or sum(len(x) for x in ls) > 420:
            continue
        if any(looks_like_name(l) for l in ls) and any(
            ROLE_WORDS.search(l) and not looks_like_name(l) for l in ls
        ):
            cards.append(n)
    card_set = set(map(id, cards))
    minimal = [
        n
        for n in cards
        if not any(id(c) in card_set for d in n.children for c in _walk(d))
    ]
    for n in minimal:
        ls = _lines(n)
        idx = next((i for i, l in enumerate(ls) if looks_like_name(l)), None)
        if idx is None:
            continue
        name = ls[idx].strip().strip(",")
        title = next(
            (
                l
                for l in ls[idx + 1 :] + ls[:idx]
                if ROLE_WORDS.search(l) and not looks_like_name(l)
            ),
            "",
        )
        if not title or len(title) > 90 or NAV_TITLE.search(title):
            continue
        text = " | ".join(ls)
        links = _find_links(n)
        prof = next(
            (
                h
                for h, _ in links
                if re.search(
                    r"linkedin\.com/in/|github\.com/[^/]+/?$|twitter\.com/|x\.com/", h
                )
            ),
            "",
        )
        ems = emails_in(text) + [
            h[7:].split("?")[0].lower()
            for h, _ in links
            if h.lower().startswith("mailto:")
        ]
        people.append(
            Person(
                name,
                title,
                text[:300],
                prof,
                list(dict.fromkeys(ems)),
                bool(FORMER.search(text)),
            )
        )

    page_emails: list[tuple[str, str]] = []
    alltext = " ".join(_lines(b.root))
    for e in emails_in(alltext):
        i = alltext.lower().find(e.split("@")[0])
        page_emails.append((e, alltext[max(0, i - 60) : i + len(e) + 60]))
    for h, t in _find_links(b.root):
        if h.lower().startswith("mailto:"):
            e = h[7:].split("?")[0].strip().lower()
            if EMAIL_RE.fullmatch(e) and e not in [x for x, _ in page_emails]:
                page_emails.append((e, (t or "mailto link")[:120]))
    # dedupe people by normalized name within page, keep richest
    uniq: dict[str, Person] = {}
    for p in people:
        k = norm_name(p.name)
        if (
            k not in uniq
            or len(p.emails) > len(uniq[k].emails)
            or (p.method == "jsonld" and uniq[k].method != "jsonld")
        ):
            uniq[k] = p
    return PageExtract(
        list(uniq.values()), page_emails, [h for h, _ in _find_links(b.root)]
    )
