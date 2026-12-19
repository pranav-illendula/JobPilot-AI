"""Acceptance tests for eligibility checks, weighted scoring, and classification."""

from __future__ import annotations

from app.config.settings import load_preferences, load_profile
from app.extraction.job_parser import JobParser
from app.matching.scoring_engine import ScoringEngine
from app.storage.models import (
    EligibilityStatus,
    MatchClassification,
    RawJobListing,
)


def test_cgpa_year_nationality_and_documents_eligibility() -> None:
    profile = load_profile()
    prefs = load_preferences()
    parser = JobParser(llm_provider=None)
    scorer = ScoringEngine(profile, prefs)

    # Eligible listing: CGPA 7.5 <= 7.6, 3rd year, Indian citizen, Bonafide & NOC required
    eligible_raw = RawJobListing(
        source_name="gov:drdo",
        organization="DRDO Research Lab",
        title="AI Research Intern",
        url="https://www.drdo.gov.in/intern/1",
        location_text="Remote, India",
        work_mode_text="Remote",
        stipend_text="₹15,000/month",
        duration_text="3 months",
        deadline_text="Rolling",
        description=(
            "Fully remote research internship in India for 3rd year B.Tech AI students. "
            "Minimum CGPA 7.5/10. Indian citizens only. Required: Bonafide certificate and NOC. "
            "Skills: Python, PyTorch, NLP, Large Language Models, FastAPI, Git."
        ),
        organization_category="Government",
        opportunity_type="Research Internship",
    )
    parsed = parser.parse(eligible_raw, use_llm=False)
    score = scorer.score(eligible_raw, parsed)

    assert score.cgpa_eligibility == EligibilityStatus.ELIGIBLE
    assert score.academic_year_eligibility == EligibilityStatus.ELIGIBLE
    assert score.nationality_eligibility == EligibilityStatus.ELIGIBLE
    assert score.overall_eligibility == EligibilityStatus.ELIGIBLE
    assert score.classification == MatchClassification.STRONG_MATCH
    assert 75.0 <= score.overall_score <= 100.0
    assert "Python" in score.matching_skills
    assert "PyTorch" in score.matching_skills

    # Ineligible listing due to CGPA 8.5 > 7.6 despite 100% skill match
    high_cgpa_raw = RawJobListing(
        source_name="company",
        organization="AlphaAI",
        title="LLM Engineering Intern",
        url="https://alphaai.example.com/jobs/2",
        location_text="Work From Home, India",
        work_mode_text="Remote",
        stipend_text="₹25,000/month",
        description=(
            "Remote India. Minimum CGPA 8.5 required. "
            "Skills: Python, FastAPI, Gemini API, PyTorch, Docker."
        ),
    )
    parsed_high = parser.parse(high_cgpa_raw, use_llm=False)
    score_high = scorer.score(high_cgpa_raw, parsed_high)
    assert score_high.cgpa_eligibility == EligibilityStatus.NOT_ELIGIBLE
    assert score_high.classification == MatchClassification.INELIGIBLE


def test_missing_skills_and_stretch_opportunity() -> None:
    profile = load_profile()
    prefs = load_preferences()
    parser = JobParser(llm_provider=None)
    scorer = ScoringEngine(profile, prefs)

    stretch_raw = RawJobListing(
        source_name="internshala",
        organization="CloudAgents Startup",
        title="AI Agent Intern",
        url="https://internshala.com/internship/detail/123",
        location_text="Work From Home, India",
        work_mode_text="Work From Home",
        stipend_text="Unpaid",
        duration_text="4 months",
        description=(
            "Work from home in India. Build AI Agents using Python, REST APIs, "
            "LangChain, Kubernetes, and AWS."
        ),
        organization_category="Startup",
    )
    parsed = parser.parse(stretch_raw, use_llm=False)
    score = scorer.score(stretch_raw, parsed)

    assert "LangChain" in score.missing_essential_skills
    assert "Kubernetes" in score.missing_essential_skills
    assert "AWS" in score.missing_essential_skills
    assert "Python" in score.matching_skills
    assert score.classification in {
        MatchClassification.STRETCH_OPPORTUNITY,
        MatchClassification.LOW_MATCH,
    }
    assert 0.0 <= score.overall_score <= 100.0
    assert "Tech:" in score.explanation


def test_six_domains_equal_priority() -> None:
    profile = load_profile()
    prefs = load_preferences()
    parser = JobParser(llm_provider=None)
    scorer = ScoringEngine(profile, prefs)

    role_scores = []
    for title, desc in [
        ("AI/ML Intern", "Remote India. Build PyTorch machine learning models."),
        ("Generative AI LLM Intern", "Remote India. Build LLM RAG applications."),
        ("Data Science Intern", "Remote India. Statistical data science with Python."),
        ("Computer Vision Intern", "Remote India. Image processing with OpenCV and YOLOv8."),
        ("NLP Intern", "Remote India. Natural language processing with Transformers."),
        ("AI Agent Intern", "Remote India. Autonomous AI agents and tool calling."),
    ]:
        raw = RawJobListing(
            source_name="company",
            organization="TechCo",
            title=title,
            url=f"https://techco.example.com/{title.replace(' ', '_')}",
            location_text="Remote, India",
            work_mode_text="Remote",
            description=desc,
        )
        parsed = parser.parse(raw, use_llm=False)
        breakdown = scorer.score(raw, parsed)
        role_scores.append(breakdown.role_relevance_score)

    assert len(set(role_scores)) == 1

