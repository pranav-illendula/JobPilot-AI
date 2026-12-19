"""Deterministic normalization, fraud screening, skill extraction, and schema mapping for discovered jobs."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse

from app.connectors.base import ConnectorListing
from app.core.constants import CANONICAL_TECH_DOMAINS, Q1_OPPORTUNITY_TYPES
from app.core.security import is_safe_http_url, sanitize_untrusted_text
from app.extraction.eligibility_parser import (
    extract_academic_year_requirement,
    extract_cgpa_cutoff,
)
from app.extraction.fraud_filter import evaluate_fraud_risk
from app.extraction.job_parser import parse_duration_deterministic
from app.storage.models import RawJobListing
from app.utils.deduplication import generate_job_id, normalize_url

UNAVAILABLE = "Unavailable"

# Canonical skill catalog: (canonical_name, category, regex_aliases)
_SKILL_CATALOG: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("Python", "language", (r"python",)),
    ("JavaScript", "language", (r"javascript", r"js")),
    ("TypeScript", "language", (r"typescript", r"ts")),
    ("Java", "language", (r"java",)),
    ("Go", "language", (r"golang", r"go")),
    ("Rust", "language", (r"rust",)),
    ("C++", "language", (r"c\+\+", r"cpp")),
    ("C#", "language", (r"c#", r"csharp")),
    ("C", "language", (r"c",)),
    ("Kotlin", "language", (r"kotlin",)),
    ("Swift", "language", (r"swift",)),
    ("Ruby", "language", (r"ruby",)),
    ("PHP", "language", (r"php",)),
    ("Scala", "language", (r"scala",)),
    ("R", "language", (r"r",)),
    ("SQL", "language", (r"sql",)),
    ("Bash", "language", (r"bash", r"shell\s+scripting")),
    ("Solidity", "language", (r"solidity",)),
    ("React", "framework", (r"react\.?js", r"react")),
    ("Next.js", "framework", (r"next\.?js", r"nextjs")),
    ("Angular", "framework", (r"angular",)),
    ("Vue.js", "framework", (r"vue\.?js", r"vuejs")),
    ("Tailwind CSS", "framework", (r"tailwind\s*css", r"tailwind")),
    ("FastAPI", "framework", (r"fastapi",)),
    ("Django", "framework", (r"django",)),
    ("Flask", "framework", (r"flask",)),
    ("Node.js", "framework", (r"node\.?js", r"nodejs")),
    ("Express", "framework", (r"express\.?js", r"express")),
    ("Spring Boot", "framework", (r"spring\s*boot",)),
    ("GraphQL", "framework", (r"graphql",)),
    ("gRPC", "framework", (r"grpc",)),
    ("REST APIs", "framework", (r"rest\s*apis?", r"restful\s*apis?")),
    ("React Native", "framework", (r"react\s*native",)),
    ("Flutter", "framework", (r"flutter",)),
    ("PyTorch", "library", (r"pytorch",)),
    ("TensorFlow", "library", (r"tensorflow",)),
    ("Keras", "library", (r"keras",)),
    ("Scikit-learn", "library", (r"scikit-learn", r"sklearn")),
    ("Hugging Face", "library", (r"hugging\s*face", r"huggingface")),
    ("Transformers", "library", (r"transformers",)),
    ("LangChain", "library", (r"langchain",)),
    ("LangGraph", "library", (r"langgraph",)),
    ("LlamaIndex", "library", (r"llamaindex",)),
    ("OpenCV", "library", (r"opencv",)),
    ("Pandas", "library", (r"pandas",)),
    ("NumPy", "library", (r"numpy",)),
    ("Apache Spark", "library", (r"apache\s+spark", r"pyspark", r"spark")),
    ("Kafka", "library", (r"kafka",)),
    ("Airflow", "tool", (r"airflow",)),
    ("dbt", "tool", (r"dbt",)),
    ("PostgreSQL", "database", (r"postgresql", r"postgres")),
    ("MySQL", "database", (r"mysql",)),
    ("SQLite", "database", (r"sqlite",)),
    ("MongoDB", "database", (r"mongodb", r"mongo")),
    ("Redis", "database", (r"redis",)),
    ("Elasticsearch", "database", (r"elasticsearch",)),
    ("Snowflake", "database", (r"snowflake",)),
    ("Vector Databases", "database", (r"vector\s+databases?", r"pgvector", r"pinecone", r"qdrant", r"weaviate")),
    ("AWS", "cloud", (r"aws", r"amazon\s+web\s+services")),
    ("GCP", "cloud", (r"gcp", r"google\s+cloud")),
    ("Azure", "cloud", (r"azure",)),
    ("Docker", "tool", (r"docker",)),
    ("Kubernetes", "tool", (r"kubernetes", r"k8s")),
    ("Terraform", "tool", (r"terraform",)),
    ("CI/CD", "tool", (r"ci/cd", r"github\s+actions", r"jenkins")),
    ("Linux", "tool", (r"linux",)),
    ("Git", "tool", (r"git",)),
    ("Pytest", "tool", (r"pytest",)),
    ("Playwright", "tool", (r"playwright",)),
    ("Selenium", "tool", (r"selenium",)),
    ("Cypress", "tool", (r"cypress",)),
    ("LLMs", "other", (r"llms?", r"large\s+language\s+models?")),
    ("RAG", "other", (r"rag", r"retrieval[- ]augmented\s+generation")),
    ("AI Agents", "other", (r"ai\s+agents?", r"agentic", r"multi[- ]agent")),
    ("Prompt Engineering", "other", (r"prompt\s+engineering",)),
    ("Computer Vision", "other", (r"computer\s+vision",)),
    ("NLP", "other", (r"nlp", r"natural\s+language\s+processing")),
    ("Machine Learning", "other", (r"machine\s+learning",)),
    ("Deep Learning", "other", (r"deep\s+learning",)),
    ("Microservices", "other", (r"microservices?",)),
    ("Embedded C", "other", (r"embedded\s+c", r"rtos", r"firmware")),
    ("Cybersecurity", "other", (r"cybersecurity", r"owasp", r"penetration\s+testing")),
)

_COMPILED_SKILLS: list[tuple[str, str, list[re.Pattern[str]]]] = []
for _name, _cat, _aliases in _SKILL_CATALOG:
    _pats: list[re.Pattern[str]] = []
    for _alias in _aliases:
        if "+" in _alias or "#" in _alias:
            _pats.append(re.compile(rf"(?i)(?<![a-z0-9]){_alias}(?![a-z0-9+#])"))
        else:
            _pats.append(re.compile(rf"(?i)(?<![a-z0-9]){_alias}(?![a-z0-9])"))
    _COMPILED_SKILLS.append((_name, _cat, _pats))


_DOMAIN_KEYWORDS: dict[str, tuple[str, ...]] = {
    "GenAI/LLM/AI Agents": (
        "generative ai",
        "genai",
        "llm",
        "large language model",
        "rag",
        "retrieval-augmented",
        "ai agent",
        "agentic",
        "prompt engineering",
        "langchain",
        "langgraph",
        "llamaindex",
        "fine-tuning",
    ),
    "AI/ML": (
        "machine learning",
        "deep learning",
        "artificial intelligence",
        "pytorch",
        "tensorflow",
        "computer vision",
        "nlp",
        "natural language processing",
        "ml engineer",
        "mlops",
        "neural network",
        "opencv",
    ),
    "Data Science": (
        "data science",
        "data scientist",
        "predictive modeling",
        "statistical modeling",
        "a/b testing",
        "scikit-learn",
        "quantitative analyst",
    ),
    "Data Engineering": (
        "data engineer",
        "data engineering",
        "etl",
        "elt",
        "data pipeline",
        "apache spark",
        "kafka",
        "airflow",
        "dbt",
        "snowflake",
        "bigquery",
        "data warehouse",
    ),
    "Full Stack": (
        "full stack",
        "full-stack",
        "fullstack",
    ),
    "Frontend": (
        "frontend",
        "front-end",
        "front end",
        "react",
        "next.js",
        "angular",
        "vue.js",
        "ui engineer",
        "web ui",
        "tailwind",
    ),
    "Backend": (
        "backend",
        "back-end",
        "back end",
        "fastapi",
        "django",
        "flask",
        "spring boot",
        "node.js",
        "microservices",
        "distributed systems",
        "api engineer",
    ),
    "Mobile": (
        "mobile engineer",
        "mobile developer",
        "ios",
        "android",
        "flutter",
        "react native",
        "swiftui",
        "jetpack compose",
    ),
    "Cloud/DevOps/SRE": (
        "devops",
        "site reliability",
        "sre",
        "cloud engineer",
        "platform engineer",
        "kubernetes",
        "terraform",
        "infrastructure engineer",
        "ci/cd",
    ),
    "Cybersecurity": (
        "cybersecurity",
        "security engineer",
        "appsec",
        "infosec",
        "penetration testing",
        "vulnerability",
        "soc analyst",
        "owasp",
    ),
    "Blockchain/Web3": (
        "blockchain",
        "web3",
        "solidity",
        "smart contract",
        "ethereum",
        "defi",
    ),
    "Embedded Systems/IoT": (
        "embedded",
        "firmware",
        "iot",
        "rtos",
        "microcontroller",
        "fpga",
        "robotics",
    ),
    "Game Development": (
        "game developer",
        "game development",
        "unity",
        "unreal engine",
        "graphics programmer",
    ),
    "QA/Automation Testing": (
        "qa engineer",
        "quality assurance",
        "sdet",
        "test automation",
        "automation testing",
        "playwright",
        "selenium",
        "cypress",
    ),
    "Research/R&D": (
        "research scientist",
        "research engineer",
        "research intern",
        "r&d",
        "applied scientist",
        "fellowship",
    ),
    "Software Development/SDE": (
        "software engineer",
        "software developer",
        "sde",
        "swe",
        "software development",
        "systems engineer",
    ),
}

_COUNTRY_ALIASES: tuple[tuple[str, str], ...] = (
    ("united states", "United States"),
    ("usa", "United States"),
    ("u.s.", "United States"),
    ("india", "India"),
    ("united kingdom", "United Kingdom"),
    ("uk", "United Kingdom"),
    ("canada", "Canada"),
    ("germany", "Germany"),
    ("france", "France"),
    ("singapore", "Singapore"),
    ("australia", "Australia"),
    ("netherlands", "Netherlands"),
    ("ireland", "Ireland"),
    ("japan", "Japan"),
)


@dataclass
class NormalizedJobData:
    """Normalized job fields ready for relational persistence."""

    external_job_id: str
    title: str
    company_name: str
    company_website: str
    organization_type: str
    description: str
    description_hash: str
    technical_domain: str
    opportunity_type: str
    employment_arrangement: str
    experience_level: str
    experience_requirement: str
    min_experience_years: float | None
    education_requirement: str
    location: str
    country: str
    work_mode: str
    remote_scope: str
    work_authorization_required: str
    cgpa_cutoff: float | None
    compensation_text: str
    compensation_min_normalized: float | None
    compensation_max_normalized: float | None
    currency: str
    internship_duration: str
    duration_months: float | None
    application_deadline: datetime | None
    deadline_text: str
    posting_date: datetime | None
    posting_date_text: str
    source_key: str
    source_platform: str
    original_application_url: str
    canonical_url: str
    required_skills: list[tuple[str, str]] = field(default_factory=list)
    preferred_skills: list[tuple[str, str]] = field(default_factory=list)


@dataclass
class NormalizationResult:
    accepted: bool
    reason: str = ""
    data: NormalizedJobData | None = None


def classify_technical_domain(title: str, description: str, hints: list[str] | None = None) -> str:
    """Classify into CANONICAL_TECH_DOMAINS or 'Unavailable' when undetermined."""
    t_low = (title or "").lower()
    h_low = " ".join(hints or []).lower()
    d_low = (description or "")[:4000].lower()

    best_domain = UNAVAILABLE
    best_score = 0
    canonical_valid = set(CANONICAL_TECH_DOMAINS)

    for domain, keywords in _DOMAIN_KEYWORDS.items():
        if domain not in canonical_valid:
            continue
        score = 0
        for kw in keywords:
            pat = rf"(?<![a-z0-9]){re.escape(kw)}(?![a-z0-9])"
            if re.search(pat, t_low):
                score += 3
            elif re.search(pat, h_low):
                score += 2
            elif re.search(pat, d_low):
                score += 1
        if score > best_score:
            best_score = score
            best_domain = domain

    return best_domain if best_score > 0 else UNAVAILABLE


def classify_opportunity_type(
    title: str,
    opp_hint: str,
    emp_hint: str,
    description: str,
) -> str:
    """Classify into Q1_OPPORTUNITY_TYPES or 'Unavailable'."""
    t_low = f"{title} {opp_hint} {emp_hint}".lower()
    d_low = (description or "")[:1500].lower()
    combined = f"{t_low}\n{d_low}"

    if re.search(r"\b(intern|internship|co-?op)\b", t_low):
        return "Internship"
    if re.search(r"\b(apprentice|apprenticeship)\b", combined):
        return "Apprenticeship"
    if re.search(r"\b(graduate\s+trainee|new\s+grad|graduate\s+engineer|campus\s+hire)\b", combined):
        return "Graduate trainee"
    if re.search(r"\b(contract|contractor|freelance|consultant)\b", t_low):
        return "Contract/Freelance"
    if re.search(r"\bpart[-_ ]?time\b", t_low):
        return "Part-time"
    if re.search(r"\bfull[-_ ]?time\b|\bpermanent\b", t_low):
        return "Full-time"

    # Fall back to description if unambiguous
    if re.search(r"\b(internship|summer\s+intern)\b", d_low):
        return "Internship"
    if re.search(r"\bfull[-_ ]?time\b", d_low):
        return "Full-time"
    if re.search(r"\bpart[-_ ]?time\b", d_low):
        return "Part-time"
    if re.search(r"\b(contract|freelance)\b", d_low):
        return "Contract/Freelance"

    if opp_hint and opp_hint.strip() in Q1_OPPORTUNITY_TYPES:
        return opp_hint.strip()
    return UNAVAILABLE


def extract_employment_arrangement(emp_hint: str, opp_type: str, description: str) -> str:
    combined = f"{emp_hint} {opp_type} {(description or '')[:1500]}".lower()
    has_pt = bool(re.search(r"\bpart[-_ ]?time\b", combined))
    has_ft = bool(re.search(r"\bfull[-_ ]?time\b", combined))
    has_contract = bool(re.search(r"\b(contract|freelance)\b", combined))
    if has_pt and has_ft:
        return "Part-time / Full-time"
    if has_pt:
        return "Part-time"
    if has_ft:
        return "Full-time"
    if has_contract:
        return "Contract/Freelance"
    return UNAVAILABLE


def extract_experience(
    title: str, exp_hint: str, opp_type: str, description: str
) -> tuple[str, str, float | None]:
    """Return (experience_level, experience_requirement, min_experience_years)."""
    t_low = f"{title} {exp_hint}".lower()
    d_low = (description or "")[:3000].lower()
    combined = f"{t_low}\n{d_low}"

    min_years: float | None = None
    req_text = UNAVAILABLE

    years_patterns = [
        re.compile(r"(\d+(?:\.\d+)?)\s*(?:\+|-\s*\d+(?:\.\d+)?|to\s+\d+(?:\.\d+)?)?\s*years?\s+(?:of\s+)?(?:relevant\s+|industry\s+|software\s+|professional\s+)?experience"),
        re.compile(r"(?:minimum|min\.?|at\s+least)\s*(\d+(?:\.\d+)?)\s*\+?\s*years?"),
        re.compile(r"(\d+(?:\.\d+)?)\+\s*years?\s+experience"),
    ]
    for pat in years_patterns:
        m = pat.search(combined)
        if m:
            try:
                val = float(m.group(1))
                if 0.0 <= val <= 25.0:
                    min_years = val
                    req_text = m.group(0).strip()
                    break
            except ValueError:
                pass

    if req_text == UNAVAILABLE and re.search(
        r"\bno\s+(?:prior|formal)\s+experience\s+required\b|\bfresher\b|\bentry[- ]level\b", combined
    ):
        req_text = "No formal experience required"
        if min_years is None:
            min_years = 0.0

    if re.search(r"\b(principal|staff|lead|architect|distinguished)\b", t_low):
        level = "Lead/Principal"
    elif re.search(r"\b(senior|sr\.?)\b", t_low):
        level = "Senior"
    elif re.search(r"\b(mid[- ]?level|intermediate)\b", t_low):
        level = "Mid-level"
    elif re.search(r"\b(junior|jr\.?|associate)\b", t_low):
        level = "Junior"
    elif re.search(r"\b(intern|internship|fresher|entry[- ]?level|new\s+grad|trainee|apprentice)\b", t_low) or opp_type in {"Internship", "Apprenticeship", "Graduate trainee"}:
        level = "Entry-level/Fresher"
    elif min_years is not None:
        if min_years >= 8:
            level = "Lead/Principal"
        elif min_years >= 5:
            level = "Senior"
        elif min_years >= 2:
            level = "Mid-level"
        elif min_years >= 1:
            level = "Junior"
        else:
            level = "Entry-level/Fresher"
    else:
        level = UNAVAILABLE

    return level, req_text, min_years


def extract_education(edu_hint: str, description: str) -> str:
    combined = f"{edu_hint}\n{(description or '')[:3000]}"
    low = combined.lower()
    if re.search(r"\b(ph\.?d\.?|doctorate|doctoral)\b", low):
        if re.search(r"\b(master|m\.?s\.?|m\.?tech)\b", low):
            return "Master's / PhD"
        return "PhD"
    if re.search(r"\b(master'?s|m\.?tech|m\.?s\.?|m\.?e\.?|postgraduate)\b", low):
        if re.search(r"\b(bachelor|b\.?tech|b\.?e\.?|b\.?s\.?|undergraduate)\b", low):
            return "Bachelor's or Master's"
        return "Master's"
    if re.search(r"\b(bachelor'?s|b\.?tech|b\.?e\.?|b\.?s\.?|b\.?sc|undergraduate)\b", low):
        return "Bachelor's"
    acad = extract_academic_year_requirement(combined)
    if acad and acad != "Not specified":
        return acad
    return edu_hint.strip() if edu_hint and edu_hint.strip() else UNAVAILABLE


def extract_location_and_remote(
    location: str, work_mode_hint: str, description: str
) -> tuple[str, str, str, str]:
    """Return (location_clean, country, work_mode, remote_scope)."""
    loc_clean = (location or "").strip() or UNAVAILABLE
    hint_low = (work_mode_hint or "").lower()
    loc_low = loc_clean.lower()
    desc_head = (description or "")[:2500].lower()
    combined = f"{loc_low} {hint_low}\n{desc_head}"

    # Determine work_mode carefully (guarding against "not hybrid" / "no onsite")
    work_mode = UNAVAILABLE
    if "hybrid" in hint_low or re.search(r"(?<!not\s)\bhybrid\b", combined):
        work_mode = "Hybrid"
    elif any(k in hint_low for k in ("onsite", "on-site", "in-office")) or re.search(
        r"(?<!not\s)(?<!no\s)\b(on-?site|in-?office|work\s+from\s+office)\b", combined
    ):
        work_mode = "On-site"
    elif "remote" in hint_low or "remote" in loc_low or re.search(
        r"(?<!not\s)\b(fully\s+remote|remote|work\s+from\s+home|wfh)\b", combined
    ):
        work_mode = "Remote"

    # Determine country
    country = UNAVAILABLE
    for alias, canon in _COUNTRY_ALIASES:
        if re.search(rf"(?<![a-z]){re.escape(alias)}(?![a-z])", loc_low):
            country = canon
            break
    if country == UNAVAILABLE:
        for alias, canon in _COUNTRY_ALIASES:
            if re.search(rf"(?<![a-z]){re.escape(alias)}(?![a-z])", desc_head):
                if re.search(rf"\b(only|based\s+in|authorized\s+to\s+work\s+in|remote\s*[-–(]\s*{re.escape(alias)})\b", desc_head):
                    country = canon
                    break

    # Determine remote_scope
    remote_scope = UNAVAILABLE
    if work_mode in {"Hybrid", "On-site"}:
        remote_scope = "onsite_only"
    elif work_mode == "Remote":
        if any(
            kw in f"{loc_low} {desc_head}"
            for kw in ("worldwide", "global", "anywhere", "work from anywhere", "all countries")
        ):
            remote_scope = "anywhere"
            if country == UNAVAILABLE and loc_low in {"worldwide", "global", "anywhere"}:
                country = "Worldwide"
        elif re.search(
            r"\b(emea|apac|latam|europe\s+only|eu\s+only|north\s+america|americas)\b",
            f"{loc_low} {desc_head}",
        ):
            remote_scope = "region_restricted"
        elif country != UNAVAILABLE or re.search(
            r"\b(us\s+only|usa\s+only|uk\s+only|india\s+only|must\s+reside\s+in|residents?\s+only)\b",
            f"{loc_low} {desc_head}",
        ):
            remote_scope = "country_restricted"

    return loc_clean, country, work_mode, remote_scope


def extract_work_authorization(description: str, location: str) -> str:
    combined = f"{location}\n{(description or '')[:3000]}".lower()
    if re.search(r"\bno\s+(?:visa\s+)?sponsorship\b|\bwithout\s+visa\s+sponsorship\b", combined):
        return "No visa sponsorship / work authorization required"
    if re.search(r"\b(us\s+citizen|u\.s\.\s+citizen|us\s+person)\b", combined):
        return "US citizenship required"
    if re.search(r"\b(indian\s+citizen|citizens?\s+of\s+india)\b", combined):
        return "Indian citizenship required"
    if re.search(r"\bauthorized\s+to\s+work\s+in\s+(?:the\s+)?([a-z\s]{2,25})\b", combined):
        m = re.search(r"\bauthorized\s+to\s+work\s+in\s+(?:the\s+)?([a-z\s]{2,25}?)(?:[.,;\n]|$)", combined)
        if m:
            return f"Work authorization required ({m.group(1).strip().title()})"
    if re.search(r"\bvisa\s+sponsorship\s+(?:available|provided|offered)\b", combined):
        return "Visa sponsorship available"
    return UNAVAILABLE


def extract_compensation(
    comp_hint: str, description: str
) -> tuple[str, float | None, float | None, str]:
    """Return (compensation_text, min_normalized, max_normalized, currency)."""
    text = f"{comp_hint}\n{(description or '')[:3000]}".strip()
    low = text.lower()

    if re.search(r"\b(unpaid|no\s+stipend|without\s+stipend|voluntary)\b", low):
        return "Unpaid", 0.0, 0.0, UNAVAILABLE

    # Look for explicit currency/range numbers (e.g. $120k - $150k, INR 25,000/month, 12 - 18 LPA)
    lpa_match = re.search(
        r"(\d+(?:\.\d+)?)\s*(?:[-–to]+\s*(\d+(?:\.\d+)?))?\s*lpa\b",
        text,
        re.IGNORECASE,
    )
    if lpa_match:
        v1 = float(lpa_match.group(1)) * 100000.0
        v2 = float(lpa_match.group(2)) * 100000.0 if lpa_match.group(2) else v1
        return lpa_match.group(0).strip(), min(v1, v2), max(v1, v2), "INR"

    money_pat = re.compile(
        r"(?P<curr>₹|rs\.?|inr|\$|usd|€|eur|£|gbp|cad|aud)\s*"
        r"(?P<v1>\d[\d,]*(?:\.\d+)?)\s*(?P<k1>[kK])?"
        r"(?:\s*[-–to]+\s*(?:₹|rs\.?|inr|\$|usd|€|eur|£|gbp|cad|aud)?\s*"
        r"(?P<v2>\d[\d,]*(?:\.\d+)?)\s*(?P<k2>[kK])?)?"
        r"(?:\s*(?:/|per)\s*(?P<unit>year|yr|annum|annual|month|mo|week|wk|hour|hr))?",
        re.IGNORECASE,
    )
    m = money_pat.search(text)
    if m:
        raw_curr = m.group("curr").lower()
        if raw_curr in {"$", "usd"}:
            currency = "USD"
        elif raw_curr in {"₹", "rs", "rs.", "inr"}:
            currency = "INR"
        elif raw_curr in {"€", "eur"}:
            currency = "EUR"
        elif raw_curr in {"£", "gbp"}:
            currency = "GBP"
        elif raw_curr == "cad":
            currency = "CAD"
        elif raw_curr == "aud":
            currency = "AUD"
        else:
            currency = UNAVAILABLE

        def _parse_num(num_s: str, has_k: str | None) -> float:
            val = float(num_s.replace(",", ""))
            if has_k:
                val *= 1000.0
            return val

        v1 = _parse_num(m.group("v1"), m.group("k1"))
        v2 = _parse_num(m.group("v2"), m.group("k2")) if m.group("v2") else v1
        # If second value lacked 'k' but first had 'k' (e.g. "$100k - 130")? Only scale if < 1000 and k1 present
        if m.group("k1") and not m.group("k2") and m.group("v2") and v2 < 1000 and v1 >= 10000:
            v2 *= 1000.0

        comp_str = m.group(0).strip()
        return comp_str[:120], min(v1, v2), max(v1, v2), currency

    if comp_hint and comp_hint.strip():
        return comp_hint.strip()[:120], None, None, UNAVAILABLE
    return UNAVAILABLE, None, None, UNAVAILABLE


def parse_datetime_flexible(raw_text: str) -> tuple[datetime | None, str]:
    """Parse ISO-8601, RFC-2822, or common date formats into UTC datetime + clean text."""
    cleaned = (raw_text or "").strip()
    if not cleaned or cleaned.lower() in {"unavailable", "n/a", "none", "not specified"}:
        return None, UNAVAILABLE

    # Handle ISO 8601 with trailing Z
    iso_candidate = cleaned.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(iso_candidate)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        else:
            dt = dt.astimezone(timezone.utc)
        return dt, dt.date().isoformat()
    except ValueError:
        pass

    # Handle RFC 2822 RSS dates
    try:
        dt = parsedate_to_datetime(cleaned)
        if dt is not None:
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            else:
                dt = dt.astimezone(timezone.utc)
            return dt, dt.date().isoformat()
    except (TypeError, ValueError):
        pass

    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d %b %Y", "%d %B %Y", "%b %d, %Y", "%B %d, %Y"):
        try:
            dt = datetime.strptime(cleaned, fmt).replace(tzinfo=timezone.utc)
            return dt, dt.date().isoformat()
        except ValueError:
            continue

    return None, cleaned[:64]


def extract_skills_with_categories(
    title: str, description: str, hints: list[str] | None = None
) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """Extract (required_skills, preferred_skills) as lists of (canonical_name, category)."""
    hint_str = " ".join(hints or [])
    text = f"{title}\n{hint_str}\n{description}"

    pref_match = re.search(
        r"(?i)\b(preferred\s+(?:skills|qualifications)|nice\s+to\s+have|bonus\s+(?:points|skills)|good\s+to\s+have)\b",
        text,
    )
    pref_idx = pref_match.start() if pref_match else -1

    required: list[tuple[str, str]] = []
    preferred: list[tuple[str, str]] = []
    seen_req: set[str] = set()
    seen_pref: set[str] = set()

    for skill_name, category, patterns in _COMPILED_SKILLS:
        earliest_pos: int | None = None
        for pat in patterns:
            m = pat.search(text)
            if m is not None:
                if earliest_pos is None or m.start() < earliest_pos:
                    earliest_pos = m.start()
        if earliest_pos is None:
            continue
        if pref_idx != -1 and earliest_pos >= pref_idx:
            if skill_name not in seen_pref and skill_name not in seen_req:
                seen_pref.add(skill_name)
                preferred.append((skill_name, category))
        else:
            if skill_name not in seen_req:
                seen_req.add(skill_name)
                required.append((skill_name, category))

    return required, preferred


def normalize_listing(raw: ConnectorListing) -> NormalizationResult:
    """Validate against fraud filter and normalize a ConnectorListing into JobListing schema."""
    title = sanitize_untrusted_text(raw.title, max_length=255)
    company = sanitize_untrusted_text(raw.company_name, max_length=255)
    apply_url = (raw.original_application_url or "").strip()

    if not title:
        return NormalizationResult(accepted=False, reason="Missing job title")
    if not company or company.lower() in {"unknown", "confidential", "n/a", "none"}:
        return NormalizationResult(accepted=False, reason="Missing or unverifiable company name")
    if not apply_url:
        return NormalizationResult(accepted=False, reason="Missing application URL")

    # Run legacy reusable fraud screening
    fraud_probe = RawJobListing(
        source_name=raw.source_platform or raw.source_key,
        organization=company,
        title=title,
        url=raw.source_url or apply_url,
        apply_url=apply_url,
        stipend_text=raw.compensation_text,
        description=raw.description,
    )
    is_fraud, reason = evaluate_fraud_risk(fraud_probe)
    if is_fraud:
        return NormalizationResult(accepted=False, reason=reason)

    clean_desc = sanitize_untrusted_text(raw.description, max_length=12000) or UNAVAILABLE
    canonical_url = normalize_url(apply_url) or apply_url
    external_job_id = generate_job_id(company, title, canonical_url)
    desc_hash = hashlib.sha256(
        f"{company}::{title}::{clean_desc}".encode("utf-8")
    ).hexdigest()

    domain = classify_technical_domain(title, clean_desc, raw.skills_hint)
    opp_type = classify_opportunity_type(
        title, raw.opportunity_type_hint, raw.employment_arrangement_hint, clean_desc
    )
    emp_arr = extract_employment_arrangement(raw.employment_arrangement_hint, opp_type, clean_desc)
    exp_level, exp_req, min_exp_years = extract_experience(
        title, raw.experience_hint, opp_type, clean_desc
    )
    edu_req = extract_education(raw.education_hint, clean_desc)
    loc_clean, country, work_mode, remote_scope = extract_location_and_remote(
        raw.location, raw.work_mode_hint, clean_desc
    )
    work_auth = extract_work_authorization(clean_desc, loc_clean)
    cgpa_cutoff = extract_cgpa_cutoff(clean_desc)
    comp_text, comp_min, comp_max, currency = extract_compensation(raw.compensation_text, clean_desc)

    duration_str = UNAVAILABLE
    duration_months: float | None = None
    if opp_type in {"Internship", "Apprenticeship"} or raw.duration_hint:
        raw_dur, dur_m = parse_duration_deterministic(raw.duration_hint, clean_desc)
        if raw_dur and raw_dur != "Not specified":
            duration_str = raw_dur[:64]
            duration_months = dur_m

    posting_dt, posting_text = parse_datetime_flexible(raw.posting_date_text)
    deadline_dt, deadline_text = parse_datetime_flexible(raw.deadline_text)

    # Check company website safely without fabricating
    company_website = UNAVAILABLE
    if raw.company_website and is_safe_http_url(raw.company_website):
        parsed_ws = urlparse(raw.company_website.strip())
        if parsed_ws.netloc:
            company_website = f"{parsed_ws.scheme.lower()}://{parsed_ws.netloc.lower()}"

    org_type = (raw.organization_type_hint or "").strip() or UNAVAILABLE
    req_skills, pref_skills = extract_skills_with_categories(title, clean_desc, raw.skills_hint)

    data = NormalizedJobData(
        external_job_id=external_job_id,
        title=title[:255],
        company_name=company[:255],
        company_website=company_website[:512],
        organization_type=org_type[:64],
        description=clean_desc,
        description_hash=desc_hash,
        technical_domain=domain[:120],
        opportunity_type=opp_type[:64],
        employment_arrangement=emp_arr[:64],
        experience_level=exp_level[:48],
        experience_requirement=exp_req[:120],
        min_experience_years=min_exp_years,
        education_requirement=edu_req[:255],
        location=loc_clean[:255],
        country=country[:120],
        work_mode=work_mode[:32],
        remote_scope=remote_scope[:48],
        work_authorization_required=work_auth[:255],
        cgpa_cutoff=cgpa_cutoff,
        compensation_text=comp_text[:120],
        compensation_min_normalized=comp_min,
        compensation_max_normalized=comp_max,
        currency=currency[:16],
        internship_duration=duration_str[:64],
        duration_months=duration_months,
        application_deadline=deadline_dt,
        deadline_text=deadline_text[:64],
        posting_date=posting_dt,
        posting_date_text=posting_text[:64],
        source_key=raw.source_key,
        source_platform=raw.source_platform[:64],
        original_application_url=apply_url[:1024],
        canonical_url=canonical_url[:1024],
        required_skills=req_skills,
        preferred_skills=pref_skills,
    )
    return NormalizationResult(accepted=True, data=data)
