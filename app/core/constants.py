"""Canonical constants for AI CAREER MATCH (R3, R5, R6)."""

from __future__ import annotations

# R3 Q6: 16 canonical technical domains + Other
CANONICAL_TECH_DOMAINS: tuple[str, ...] = (
    "Software Development/SDE",
    "Frontend",
    "Backend",
    "Full Stack",
    "Mobile",
    "AI/ML",
    "GenAI/LLM/AI Agents",
    "Data Science",
    "Data Engineering",
    "Cloud/DevOps/SRE",
    "Cybersecurity",
    "Blockchain/Web3",
    "Embedded Systems/IoT",
    "Game Development",
    "QA/Automation Testing",
    "Research/R&D",
    "Other",
)

# R3 Q1: Opportunity types
Q1_OPPORTUNITY_TYPES: tuple[str, ...] = (
    "Internship",
    "Full-time",
    "Part-time",
    "Contract/Freelance",
    "Apprenticeship",
    "Graduate trainee",
)

# R3 Q2: Current professional statuses
Q2_PROFESSIONAL_STATUSES: tuple[str, ...] = (
    "Student",
    "Recent graduate",
    "Fresher",
    "Working professional",
    "Career switcher",
    "Unemployed/Job seeker",
)

EXPERIENCED_STATUSES: tuple[str, ...] = (
    "Working professional",
    "Career switcher",
)

# R3 Q3: Employment preference
Q3_EMPLOYMENT_PREFERENCES: tuple[str, ...] = (
    "Full-time",
    "Part-time",
    "Both",
    "Flexible",
)

# R3 Q4: Work modes & remote flexibility
Q4_WORK_MODES: tuple[str, ...] = (
    "Remote",
    "Hybrid",
    "On-site",
    "All",
)

Q4_REMOTE_FLEXIBILITIES: tuple[str, ...] = (
    "remote_anywhere",
    "remote_country_only",
    "remote_restricted_ok",
    "any",
)

# R3 Q5: Compensation units
Q5_COMPENSATION_UNITS: tuple[str, ...] = (
    "monthly_stipend",
    "annual",
    "hourly",
    "monthly",
    "project",
)

# R3 Q7: Skill proficiency levels & categories
SKILL_PROFICIENCY_LEVELS: tuple[str, ...] = (
    "Beginner",
    "Intermediate",
    "Advanced",
    "Expert",
)

SKILL_CATEGORIES: tuple[str, ...] = (
    "language",
    "framework",
    "library",
    "database",
    "cloud",
    "tool",
    "other",
)

# R3 Q9: Practical experience entry types
EXPERIENCE_ENTRY_TYPES: tuple[str, ...] = (
    "work",
    "internship",
    "academic_project",
    "personal_project",
    "open_source",
    "research",
)

# R3 Q10: Preferred opportunity levels (distinct from actual experience)
Q10_OPPORTUNITY_LEVELS: tuple[str, ...] = (
    "Entry-level",
    "Fresher",
    "Junior",
    "Mid-level",
    "Senior",
    "Lead/Principal",
    "No preference",
)

# R3 Q11: Availability options
Q11_AVAILABILITY_OPTIONS: tuple[str, ...] = (
    "Immediately",
    "Within 15 days",
    "Within 30 days",
    "Within 60 days",
    "Within 2–3 months",
    "Custom date",
)

# R3 Q12: Conditional internship durations
Q12_INTERNSHIP_DURATIONS: tuple[str, ...] = (
    "1 month",
    "2–3 months",
    "4–6 months",
    "6–12 months",
    ">12 months",
    "Flexible",
)

# R3 Q13: Organization preferences
Q13_ORG_PREFERENCES: tuple[str, ...] = (
    "Startups",
    "MNCs",
    "Product-based",
    "Service-based",
    "Government organizations",
    "Research labs",
    "Universities",
    "Non-profits",
    "No preference",
)

# R3 Q14: Preferred job sources (includes Glassdoor)
Q14_JOB_SOURCES: tuple[str, ...] = (
    "Official company career pages",
    "LinkedIn",
    "Internshala",
    "Wellfound",
    "Indeed",
    "Naukri",
    "Glassdoor",
    "Government portals",
    "University/research portals",
    "Other verified sources",
)

# R3 Q15: Additional preference flags
Q15_ADDITIONAL_FLAGS: tuple[str, ...] = (
    "Fresher-friendly",
    "No formal experience required",
    "Skill gaps acceptable",
    "Paid only",
    "Unpaid acceptable",
    "Visa sponsorship",
    "Mentorship opportunities",
    "Research-oriented opportunities",
    "Flexible hours",
    "Strong learning environment",
)

# R6: Application tracking statuses (8 statuses)
APPLICATION_STATUSES: tuple[str, ...] = (
    "Saved",
    "Interested",
    "Applied",
    "Assessment",
    "Interview",
    "Offer",
    "Rejected",
    "Withdrawn",
)

# R5: Match classification bands & eligibility statuses
MATCH_BANDS: tuple[str, ...] = (
    "Excellent",
    "Strong",
    "Stretch",
    "Low",
)

ELIGIBILITY_STATUSES: tuple[str, ...] = (
    "Eligible",
    "Ineligible",
    "Needs Review",
)

# R5: Exact 100% weight distribution
MATCH_WEIGHTS: dict[str, float] = {
    "technical_skills": 0.25,
    "domain_relevance": 0.20,
    "experience_eligibility": 0.15,
    "location_work_mode": 0.15,
    "compensation": 0.10,
    "education": 0.05,
    "availability_duration": 0.05,
    "organization_preferences": 0.05,
}
