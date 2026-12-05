"""Small, testable facts used for alternative-title AI role matching."""

from __future__ import annotations

import re

# The verb and its direct object must appear together. A technology list or a
# company slogan alone cannot establish a responsibility.
_AI_WORK = re.compile(
    r"\b(?:build|develop|implement|deploy|integrate|deliver)\s+"
    r"(?:(?:production|custom|enterprise|end.to.end|customer.facing)\s+){0,2}"
    r"(?:LLM[- ]powered agents?|AI agents?|RAG pipelines?|"
    r"(?:GenAI|generative AI|AI)[- ](?:integrations?|workflows?|automations?|solutions?))\b",
    re.IGNORECASE,
)
_CUSTOMER = re.compile(
    r"\b(?:(?:for|with|at|to)\s+(?:(?:our|enterprise|external)\s+)?"
    r"(?:customers?|clients?)|customer[- ]facing|client[- ]facing)\b",
    re.IGNORECASE,
)
_SALES = re.compile(
    r"\b(?:sales[- ]first|quota[- ]carrying|carry (?:an? |the )?(?:sales |revenue )?quota|"
    r"own (?:an? |the )?(?:sales|revenue) (?:quota|target)|"
    r"meet (?:your |monthly |quarterly )?(?:sales quotas?|revenue targets?)|"
    r"cold[- ]call(?:ing)? (?:potential )?(?:customers?|leads?|prospects?))\b",
    re.IGNORECASE,
)
_ENTRY = re.compile(
    r"\b(?:open to freshers|fresh graduates (?:are )?welcome|new graduates (?:are )?welcome|"
    r"(?:0|zero)\s*(?:to|[-–])\s*[123]\s*(?:years?|yrs?))\b",
    re.IGNORECASE,
)
_SALES_FACT = "Sales quota or prospecting duty"
_CUSTOMER_FACT = "Customer-facing AI implementation duty"
_ENTRY_FACT = "Employer explicitly welcomes early-career candidates"


def duty_facts(text: str) -> list[str]:
    facts = []
    for match in _AI_WORK.finditer(text):
        prefix = text[max(0, match.start() - 45) : match.start()]
        if re.search(
            r"\b(?:we|our team|our company|not|never|how to|ability to)\s+$",
            prefix,
            re.IGNORECASE,
        ):
            continue
        fact = match.group()
        if fact not in facts:
            facts.append(fact)
        clause = re.split(r"[.!?;\n]", text[match.end() : match.end() + 90])[0]
        if _CUSTOMER.search(fact + " " + clause) and _CUSTOMER_FACT not in facts:
            facts.append(_CUSTOMER_FACT)
    if _SALES.search(text):
        facts.append(_SALES_FACT)
    if _ENTRY.search(text):
        facts.append(_ENTRY_FACT)
    return facts


_BUILDER_ROLES = {
    "genai engineer",
    "ai automation engineer",
    "genai automation engineer",
    "generative ai engineer",
}
_SOLUTIONS_ROLES = {
    "forward deployed engineer",
    "ai solutions engineer",
    "solutions engineer intern",
}


def sales_first(role: str, description: str) -> bool:
    if role not in _BUILDER_ROLES | _SOLUTIONS_ROLES:
        return False
    return bool(
        _SALES.search(description) or _SALES_FACT.casefold() in description.casefold()
    )


def alternate_duty(title: str, role: str, description: str) -> str | None:
    technical = re.search(
        r"\b(?:engineer(?:ing)?|developer|implementation|integration|solutions|technical consultant)\b",
        title,
    )
    if not technical or re.search(
        r"\b(?:sales|marketing|senior|lead|staff|manager|director|principal)\b", title
    ):
        return None
    solutions = role in _SOLUTIONS_ROLES
    if role not in _BUILDER_ROLES and not solutions:
        return None
    facts = duty_facts(description)
    entry = (
        re.search(
            r"\b(?:junior|intern|internship|associate|graduate|apprentice)\b", title
        )
        or _ENTRY_FACT.casefold() in description
        or _ENTRY_FACT in facts
    )
    if sales_first(role, description) or not entry:
        return None
    if (
        solutions
        and _CUSTOMER_FACT.casefold() not in description
        and _CUSTOMER_FACT not in facts
    ):
        return None
    for fact in facts:
        if _AI_WORK.fullmatch(fact) and (
            solutions or not fact.casefold().endswith(("solution", "solutions"))
        ):
            return fact
    return None


_EXPERIENCE = re.compile(
    r"\b(\d{1,2})(?:\s*(?:[–-]|to)\s*\d{1,2})?\s*\+?\s*years?\s+"
    r"(?:of\s+)?(?:(?:relevant|professional|work|hands-on|industry|software|"
    r"engineering|development|technical|product|backend|frontend|full-stack|"
    r"platform|architecture|commercial|applied|ai|ml|data|machine|learning)\s+){0,6}"
    r"experience\b",
    re.IGNORECASE,
)
_EXPERIENCE_HEADING = re.compile(
    r"\b(?:(?P<optional>preferred qualifications?|nice to have|bonus points?|"
    r"optional qualifications?)|requirements|minimum qualifications?|"
    r"required qualifications?|qualifications|what you bring|"
    r"what we(?:'re| are) looking for)\b\s*:?"
)
_EMPLOYER_EXPERIENCE = re.compile(
    r"\b(?:our|the) (?:engineering )?(?:team|company|founders?|leadership|"
    r"engineers|employees) (?:has|have|brings?|combined with|with)\b[^.!?;]{0,45}$"
)


def _required_experience(text: str, match: re.Match[str]) -> bool:
    if re.match(
        r"\s*(?:(?:is|would be) )?(?:preferred|a plus|nice to have)\b",
        text[match.end() :],
    ):
        return False
    clause = re.split(r"[.!?;]", text[max(0, match.start() - 96) : match.start()])[-1]
    if _EMPLOYER_EXPERIENCE.search(clause):
        return False
    if re.search(r"\b(?:required|minimum|must have|at least)\b[^,]{0,25}$", clause):
        return True
    headings = list(_EXPERIENCE_HEADING.finditer(text, 0, match.start()))
    return not headings or not headings[-1].group("optional")


def experience_requirements(text: str):
    """Yield only experience ranges required of the applicant."""
    for match in _EXPERIENCE.finditer(text):
        if _required_experience(text, match):
            yield match
