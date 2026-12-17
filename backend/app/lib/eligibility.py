"""Evidence-oriented candidate screening. Screening is not application verification.

Unknown geography, level, compensation or skills remain review conditions.
No LLM, network or external database required.
"""
import re
from datetime import date
from html import unescape

ROLE = re.compile(r"\b(?:software|sde\b|frontend|front.end|backend|back.end|full.stack|web (?:design|dev|engineer)|mobile|android|ios|flutter|react native|qa\b|quality assurance|test automation|software test|ui.?ux|ux.?ui|ui designer|ux designer|product designer|design intern|applied ai|ai (?:engineer|developer|automation|intern)|automation (?:engineer|developer|intern)|engineering intern|developer|developer trainee|vibe cod|creative (?:developer|engineer))", re.I)
BAD = re.compile(r"\b(?:senior|sr\.?|staff|principal|lead|head|manager|director|architect|vp|sales|marketing|recruiter|support|account|customer success|hardware|embedded|mechanical|civil|automotive|devops|sre|site reliability|security|solutions engineer|field engineer|data scientist|research scientist|ml research|data eng(?:ineer|ineering)|gtm|evangelist|developer success)\b", re.I)
JUNIOR = re.compile(r"\b(?:junior|intern(?:ship)?|trainee|fresher|associate|entry.level|new grad(?:uate)?|graduate|engineer i\b|developer i\b|early.career)\b",re.I)
PROOF = re.compile(r"\b(?:freshers?|personal projects?|side projects?|portfolio|open.source|github|bootcamp|self.taught|equivalent (?:practical |relevant )?experience|no (?:prior )?experience|recent grad|0\s*[-–]\s*[12]|early.career)\b",re.I)
FOREIGN = re.compile(r"\b(?:united states|u\.?s\.?a?\b|canada|uk|united kingdom|europe|eu|emea|latam|americas|australia|germany|france|poland|japan|singapore|philippines|brazil|argentina|mexico|indonesia)\b",re.I)
INDIA = re.compile(r"\b(?:india|indian)\b",re.I)
PUNE = re.compile(r"\b(?:pune|pimpri.chinchwad|hinjawadi|hinjewadi|kharadi)\b",re.I)
REMOTE = re.compile(r"\b(?:remote|work from home|work from anywhere|wfh|distributed)\b",re.I)
WORLD = re.compile(r"\b(?:worldwide|anywhere in the world|remote anywhere|global remote|remote globally|work from any country)\b",re.I)
RESTRICT = re.compile(r"\b(?:us.only|u\.s\. only|europe.based|within europe|must be based in europe|within the us|united states only|only (?:in|from) (?:the )?(?:us|uk|europe|canada)|must (?:be )?(?:based|located|reside) in (?:the )?(?:us|u\.s\.|united states|uk|europe|canada)|(?:authorized|authorised|authorization|authorisation) to work in (?:the )?(?:us|u\.s\.|united states|uk|canada)|(?:us|u\.s\.) work authorization)\b",re.I)
EXP = re.compile(r"\b(?:(\d{1,2})\s*[-–]\s*\d{1,2}|(\d{1,2})\s*(?:\+|or more)?)\s*(?:years?|yrs?)\s*(?:of\s+)?(?:[\w/-]+\s+){0,4}(?:experience|working|developing|building|in\b|as\b)", re.I)
DEGREE = re.compile(r"\b(?:bachelor(?:'s|’s|s)?|master(?:'s|’s|s)?|degree|b\.?tech|b\.?e\.?|bsc|m\.?tech)\b[^;.!?\n]{0,90}\b(?:computer science|engineering|technical field|information technology|related technical|stem)\b|\b(?:computer science|engineering|technical)\s+degree\b",re.I)
ALT = re.compile(r"\b(?:or equivalent|equivalent (?:practical |work |professional |relevant )?experience|or comparable experience|degree not required|any degree|any graduate)\b",re.I)
PREF = re.compile(r"\b(?:preferred|nice.to.have|bonus|desirable|a plus|not required|optional)\b",re.I)
COHORT = re.compile(r"\b(?:graduated|graduation|pass.out|passing out)\s+(?:in\s+)?(?:20\d{2})(?:\s+or\s+earlier|\s+only|\s*[-–]\s*20\d{2})",re.I)
TECH_CREDENTIAL = re.compile(r"\b(?:B\.?Tech|M\.?Tech|BCA|MCA|B\.E\.?|BE|B\.?Sc|M\.?Sc)(?:\b|(?=\.))")
STUDENT = re.compile(r"\b(?:currently (?:enrolled|pursuing|studying)|must be (?:a |an )?student|enrolled in (?:a |an )?|pursuing (?:a |an )?(?:bachelor|master|degree))\b",re.I)
UNPAID = re.compile(r"\b(?:unpaid (?:internship|role|work|position)|no stipend|without compensation|volunteer (?:role|position)|application fee|training fee|pay to apply)\b",re.I)
CLOSED = re.compile(r"\b(?:no longer accepting applications|this (?:role|position|job) (?:is closed|has been filled|is no longer available)|applications (?:are|have) closed)\b",re.I)
STAFFING = re.compile(r"\b(?:on behalf of (?:our|a) client|our client is hiring|we are hiring for our client|this role is for one of our clients)\b",re.I)

def clean(value):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", unescape(str(value or "")))).strip()

def geography(loc, desc="", workplace=""):
    """Return explicit supported place, a review condition, or incompatible."""
    loc,desc,workplace=map(clean,(loc,desc,workplace))
    if RESTRICT.search(desc):return "outside"
    if PUNE.search(loc):return "Pune"
    if FOREIGN.search(loc) and not INDIA.search(loc) and not PUNE.search(loc):return "outside"
    # Explicit job-level phrasing, not India somewhere in a company bio.
    india_remote=bool(re.search(r"\b(?:remote|work from home|work from anywhere)\s*(?:[-–:(,]|from|within|in)*\s*India\b|\bIndia\s*[-–:(,]?\s*remote\b",loc+" "+desc,re.I))
    if (INDIA.search(loc) and REMOTE.search(loc+" "+workplace)) or india_remote:return "India remote"
    if REMOTE.search(loc+" "+workplace) or re.search(r"\b(?:fully remote|100% remote|remote position|remote role|work from anywhere)\b",desc,re.I):
        return "worldwide review" if WORLD.search(loc+" "+desc) else "remote country unknown"
    # Explicitly Pune in the location clause (not a footer/contact address).
    if re.search(r"\b(?:job location|location|based in)\s*[:–-]?\s*(?:our\s+)?Pune\b",desc,re.I):return "Pune"
    return "outside" if loc else "location unknown"

def requirements(desc):
    """Return conservative evidence; 'preferred' exemptions apply to local clause only."""
    clauses = re.split(r"(?<=[.!?;])\s+|[\n•]+",unescape(str(desc or "")))
    # If ATS flattened headings/markup, local snippets prevent a single 'bonus'
    # from cancelling unrelated required qualifications.
    degree=[]; experience=[]; students=[]
    for clause in clauses:
        c=clean(clause)
        for m in DEGREE.finditer(c):
            snippet=c[max(0,m.start()-35):min(len(c),m.end()+45)]
            if not ALT.search(snippet) and not PREF.search(snippet):degree.append(snippet)
        for m in EXP.finditer(c):
            snippet=c[max(0,m.start()-25):min(len(c),m.end()+35)]
            if not PREF.search(snippet):experience.append((int(m.group(1) or m.group(2)),snippet))
        for m in STUDENT.finditer(c):
            snippet=c[max(0,m.start()-20):min(len(c),m.end()+55)]
            if not re.search(r"recent grad|graduated|or (?:a )?graduate",snippet,re.I):students.append(snippet)
    return degree,experience,students

def screen(job, *, employer_size=None):
    title=clean(job.get("title"));desc=str(job.get("description") or job.get("jd_text") or "")
    loc=clean(" | ".join(job.get("locations") or []) if isinstance(job.get("locations"),list) else job.get("location") or job.get("locations"))
    g=geography(loc,desc,str(job.get("raw_workplace_type") or job.get("remote_type") or ""))
    def reject(reason):return {"tier":"reject","reason":reason,"geo":g,"score":0}
    if not ROLE.search(title) or BAD.search(title):return reject("role or senior title")
    if employer_size is not None and employer_size>200:return reject("company above 200 staff (configured preference)")
    if len(clean(desc))<100:return reject("missing job description")
    if CLOSED.search(desc):return reject("closed")
    if UNPAID.search(desc):
        for m in UNPAID.finditer(desc):
            if not re.search(r"never charges?|no (?:application|training|recruitment) fees?|does not charge|do not charge|without any fees?",desc[max(0,m.start()-75):m.end()+20],re.I):
                return reject("unpaid or fee language")
    if STAFFING.search(desc):return reject("third-party staffing")
    if g=="outside":return reject("location incompatible")
    deg,exp,student=requirements(desc)
    if student:return reject("current student requirement")
    if COHORT.search(desc):return reject("restricted graduation cohort")
    for m in TECH_CREDENTIAL.finditer(desc):
        snippet=desc[max(0,m.start()-100):m.end()+100]
        if not ALT.search(snippet) and not PREF.search(snippet) and re.search(r"graduat|qualif|educat|degree|eligib|only",snippet,re.I):return reject("technical credential requirement")
    if deg:return reject("technical degree language without local equivalent")
    maxyrs=max((e[0] for e in exp),default=0)
    if maxyrs>=3:return reject("3+ years required")
    junior=bool(JUNIOR.search(title)); proof=bool(PROOF.search(desc))
    if not junior and not proof and not exp:return reject("no evidence of early-career fit")
    if maxyrs>=2:return reject("2+ years required")
    if re.search(r"\b(?:at least |minimum |around )?\d{1,2}(?:\s*[-–]\s*\d{1,2})?\s+months?\s+of\s+commercial experience",desc,re.I):return reject("commercial work experience required")
    if re.search(r"\b(?:shipped|published|released) at least one app (?:to|on) (?:a|the) store",desc,re.I):return reject("requires a published app")
    flags=[]
    if g not in ("India remote","Pune"):flags.append(g)
    if maxyrs>=1:flags.append(f"{maxyrs}+ year experience wording")
    if not junior:flags.append("level/skills require review")
    if not proof:flags.append("portfolio acceptance not explicit")
    score=(45 if g=="India remote" else 40 if g=="Pune" else 10)+(25 if junior else 0)+(15 if proof else 0)-10*maxyrs
    return {"tier":"review" if g in ("India remote","Pune") and maxyrs==0 else "conditional","reason":"; ".join(flags),"geo":g,"score":score}
