"""Generate synthetic ground-truth resumes r011-r050 (deterministic, seeded).

r001-r010 were written by hand. This script produces the other 40 from hand-written pools
of fictional people and employers, deliberately covering the benchmark edge cases:
two-word names, Arabic-name transliterations (bin/bint/Abu/Al-/El-), career gaps,
multiple roles at one company, international phone numbers, Gulf addresses (incl. PO Box),
job titles and institutions outside the parser's keyword lexicons.

All people, emails and employers are fictional; phone numbers use reserved/fictional
ranges where the country has one (US/CA 555-01xx, UK 07700 900xxx).

    uv run python scripts/make_ground_truth.py

Example:
    >>> from scripts.make_ground_truth import make_resume
    >>> make_resume(11)["name"] != make_resume(12)["name"]
    True
"""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

from ats_parser.config import DATA_DIR
from ats_parser.schema import Resume

OUT = DATA_DIR / "ground_truth"
SEED = 20261203

# (first names, family-name builder, country key)
ARABIC_FIRST = [
    "Khalid",
    "Noura",
    "Hamad",
    "Mariam",
    "Saeed",
    "Layla",
    "Abdulrahman",
    "Huda",
    "Faisal",
    "Reem",
    "Tariq",
    "Aisha",
    "Yousef",
    "Hessa",
    "Majid",
    "Salma",
]
ARABIC_FAMILY = [
    "Al-Qahtani",
    "Al Suwaidi",
    "Al-Kuwari",
    "Al Hashimi",
    "Al-Otaibi",
    "El-Sayed",
    "Haddad",
    "Al-Balushi",
    "Al Mazrouei",
    "Nasser",
    "Al-Shammari",
    "Khoury",
]
SOUTH_ASIAN = [
    ("Arjun", "Menon"),
    ("Sana", "Qureshi"),
    ("Rohit", "Deshpande"),
    ("Ayesha", "Siddiqui"),
    ("Vikram", "Iyer"),
    ("Fatima", "Sheikh"),
    ("Kiran", "Nair"),
    ("Imran", "Chaudhry"),
]
WESTERN = [
    ("Emily", "Carter"),
    ("Lucas", "Moreau"),
    ("Hannah", "Schmidt"),
    ("Daniel", "Reyes"),
    ("Grace", "Okafor"),
    ("Liam", "O'Brien"),
    ("Sofia", "Rossi"),
    ("Noah", "Bennett"),
]
FILIPINO = [("Maria Clara", "Dela Cruz"), ("Jose", "Santos"), ("Angelica", "Reyes-Bautista")]

COUNTRIES: dict[str, dict[str, Any]] = {
    "ae": {
        "phone": lambda r: f"+97150{r.randint(1000000, 9999999)}",
        "home": [
            "Al Nahda, Sharjah, UAE",
            "Jumeirah Lake Towers, Dubai, UAE",
            "PO Box 52341, Dubai, UAE",
            "Al Reem Island, Abu Dhabi, UAE",
        ],
        "cities": ["Dubai, UAE", "Abu Dhabi, UAE", "Sharjah, UAE"],
    },
    "sa": {
        "phone": lambda r: f"+96655{r.randint(1000000, 9999999)}",
        "home": [
            "Al Olaya, Riyadh, Saudi Arabia",
            "Al Rawdah, Jeddah, Saudi Arabia",
            "PO Box 3110, Al Khobar, Saudi Arabia",
        ],
        "cities": ["Riyadh, Saudi Arabia", "Jeddah, Saudi Arabia", "Dammam, Saudi Arabia"],
    },
    "qa": {
        "phone": lambda r: f"+9745{r.randint(1000000, 9999999)}",
        "home": ["Al Sadd, Doha, Qatar", "The Pearl, Doha, Qatar"],
        "cities": ["Doha, Qatar"],
    },
    "kw": {
        "phone": lambda r: f"+9656{r.randint(1000000, 9999999)}",
        "home": ["Hawalli, Kuwait", "Salmiya, Kuwait"],
        "cities": ["Kuwait City, Kuwait"],
    },
    "bh": {
        "phone": lambda r: f"+9733{r.randint(1000000, 9999999)}",
        "home": ["Juffair, Manama, Bahrain"],
        "cities": ["Manama, Bahrain"],
    },
    "om": {
        "phone": lambda r: f"+9689{r.randint(1000000, 9999999)}",
        "home": ["Al Khuwair, Muscat, Oman"],
        "cities": ["Muscat, Oman"],
    },
    "jo": {
        "phone": lambda r: f"+96279{r.randint(1000000, 9999999)}",
        "home": ["Abdoun, Amman, Jordan"],
        "cities": ["Amman, Jordan"],
    },
    "eg": {
        "phone": lambda r: f"+2010{r.randint(10000000, 99999999)}",
        "home": ["Maadi, Cairo, Egypt", "Smouha, Alexandria, Egypt"],
        "cities": ["Cairo, Egypt", "Alexandria, Egypt"],
    },
    "lb": {
        "phone": lambda r: f"+9613{r.randint(100000, 999999)}",
        "home": ["Hamra, Beirut, Lebanon"],
        "cities": ["Beirut, Lebanon"],
    },
    "in": {
        "phone": lambda r: f"+9198{r.randint(10000000, 99999999)}",
        "home": ["Koramangala, Bengaluru, India", "Andheri East, Mumbai, India"],
        "cities": ["Bengaluru, India", "Mumbai, India", "Pune, India"],
    },
    "pk": {
        "phone": lambda r: f"+9230{r.randint(10000000, 99999999)}",
        "home": ["Gulberg, Lahore, Pakistan", "Clifton, Karachi, Pakistan"],
        "cities": ["Lahore, Pakistan", "Karachi, Pakistan"],
    },
    "gb": {
        "phone": lambda r: f"+447700900{r.randint(100, 999)}",
        "home": ["Leeds, United Kingdom", "Bristol, United Kingdom"],
        "cities": ["London, UK", "Manchester, UK"],
    },
    "us": {
        "phone": lambda r: f"+1{r.choice(['206', '303', '617', '713'])}55501{r.randint(10, 99)}",
        "home": ["Denver, CO, USA", "Seattle, WA, USA", "Boston, MA, USA"],
        "cities": ["Denver, CO", "Seattle, WA", "Boston, MA"],
    },
    "ca": {
        "phone": lambda r: f"+141655501{r.randint(10, 99)}",
        "home": ["Toronto, ON, Canada"],
        "cities": ["Toronto, ON"],
    },
    "ph": {
        "phone": lambda r: f"+63917{r.randint(1000000, 9999999)}",
        "home": ["Makati, Metro Manila, Philippines"],
        "cities": ["Manila, Philippines"],
    },
}

# (field, [titles by seniority low->high], [employers], [skills], [bullets])
FIELDS: list[dict[str, Any]] = [
    {
        "titles": ["Junior Accountant", "Accountant", "Senior Accountant", "Finance Manager"],
        "skills": ["IFRS", "Oracle Financials", "Budgeting", "Excel", "VAT Compliance"],
        "bullets": [
            "Closed monthly books three days faster.",
            "Prepared VAT returns for 4 entities.",
        ],
    },
    {
        "titles": ["Staff Nurse", "Charge Nurse", "Nurse Manager"],
        "skills": ["Patient Care", "Cerner", "BLS", "Infection Control"],
        "bullets": ["Supervised a 20-bed ward.", "Trained 12 new nurses."],
    },
    {
        "titles": [
            "Software Developer",
            "Software Engineer",
            "Senior Software Engineer",
            "Engineering Manager",
        ],
        "skills": ["Java", "Spring Boot", "React", "Docker", "PostgreSQL", "Kafka"],
        "bullets": [
            "Built a payments service handling 1M transactions a day.",
            "Cut CI time from 40 to 12 minutes.",
        ],
    },
    {
        "titles": ["Barista", "Shift Supervisor", "Store Manager"],
        "skills": ["Customer Service", "Inventory", "Cash Handling", "Scheduling"],
        "bullets": ["Ran a team of 9 across two shifts.", "Raised store NPS from 41 to 63."],
    },
    {
        "titles": ["Site Engineer", "Civil Engineer", "Senior Civil Engineer", "Project Director"],
        "skills": ["AutoCAD", "Primavera P6", "FIDIC", "Quantity Surveying"],
        "bullets": ["Delivered a 22-storey tower on budget.", "Managed 15 subcontractors."],
    },
    {
        "titles": ["Flight Attendant", "Senior Flight Attendant", "Cabin Crew Purser"],
        "skills": ["Safety Procedures", "First Aid", "Customer Service", "Arabic", "French"],
        "bullets": [
            "Led cabin service on long-haul routes.",
            "Completed annual safety recertification.",
        ],
    },
    {
        "titles": ["Paralegal", "Legal Counsel", "Senior Legal Counsel"],
        "skills": ["Contract Drafting", "Corporate Law", "Compliance", "Arabic Legal Translation"],
        "bullets": ["Drafted 200 commercial contracts.", "Advised on DIFC regulatory filings."],
    },
    {
        "titles": ["Marketing Coordinator", "Marketing Executive", "Head of Marketing"],
        "skills": ["Google Ads", "Meta Ads", "Content Strategy", "Salesforce Marketing Cloud"],
        "bullets": ["Launched campaigns in 6 GCC markets.", "Lowered cost per lead by 28%."],
    },
    {
        "titles": ["Electrician", "Lead Electrician", "Maintenance Supervisor"],
        "skills": ["Electrical Installation", "PLC", "HVAC", "Preventive Maintenance"],
        "bullets": ["Maintained power systems for a 300-room hotel.", "Reduced downtime by 15%."],
    },
    {
        "titles": ["Data Analyst", "Business Intelligence Developer", "Analytics Manager"],
        "skills": ["SQL", "Power BI", "Python", "dbt", "Snowflake"],
        "bullets": ["Built executive dashboards used weekly.", "Automated 30 manual reports."],
    },
    {
        "titles": ["Teaching Assistant", "Mathematics Teacher", "Head of Department"],
        "skills": ["Curriculum Design", "IGCSE", "Classroom Management", "Google Classroom"],
        "bullets": ["Raised A-level pass rate to 94%.", "Mentored 5 new teachers."],
    },
    {
        "titles": ["HR Assistant", "HR Generalist", "HR Business Partner"],
        "skills": ["Recruitment", "Emiratisation", "Payroll", "Employee Relations"],
        "bullets": ["Hired 120 staff for a new branch.", "Rolled out an HRIS to 900 employees."],
    },
]

EMPLOYERS = [
    "Sandstone Ventures",
    "Bluewave Retail",
    "Crescent Health Hospital",
    "Gulf Horizon Contracting LLC",
    "Najma Airways",
    "Dune Capital",
    "Harbourline Logistics",
    "Palmgrove Hotels",
    "Al Noor Trading Co.",
    "Qamar Software",
    "Falaj Engineering",
    "Saffron Foods Group",
    "Lighthouse Learning Academy",
    "Mirage Media",
    "Oryx Systems",
    "Pinnacle Advisory Ltd",
    "Wadi Telecom",
    "Coral Bay Resorts",
    "Atlas Legal Partners",
    "Sahara Energy Services",
    "Northwind Analytics",
    "Cedar Bank",
    "Riverside Clinic",
    "Zenith Pharma Holdings",
    "Granite & Steel Construction",
    "Jasmine Retail Group",
]

DEGREES = [
    "Bachelor of Commerce",
    "Bachelor of Science in Nursing",
    "BSc Computer Science",
    "Bachelor of Engineering in Civil Engineering",
    "Bachelor of Arts in English Literature",
    "Master of Business Administration",
    "MSc Data Analytics",
    "LLB Law",
    "Diploma in Hospitality Management",
    "Bachelor of Business Administration",
    "Master of Arts in Education",
    "Higher Diploma in Electrical Engineering",
]
INSTITUTIONS = [
    "Zayed University",
    "Qatar University",
    "University of Jordan",
    "Cairo University",
    "University of Mumbai",
    "Lahore University of Management Sciences",
    "INSEAD",
    "Imperial College London",
    "London School of Economics",
    "University of Toronto",
    "Ateneo de Manila University",
    "Higher Colleges of Technology",
    "American University of Beirut",
    "Sultan Qaboos University",
    "Heriot-Watt University",
]
LANGS = {
    "ae": ["Arabic", "English"],
    "sa": ["Arabic", "English"],
    "qa": ["Arabic", "English"],
    "kw": ["Arabic", "English"],
    "bh": ["Arabic", "English"],
    "om": ["Arabic", "English"],
    "jo": ["Arabic", "English"],
    "eg": ["Arabic", "English"],
    "lb": ["Arabic", "French", "English"],
    "in": ["English", "Hindi"],
    "pk": ["English", "Urdu"],
    "gb": ["English"],
    "us": ["English", "Spanish"],
    "ca": ["English", "French"],
    "ph": ["English", "Filipino"],
}
CERTS = [
    ("Certified Management Accountant", "IMA"),
    ("PMP", "PMI"),
    ("CIPD Level 5", "CIPD"),
    ("AWS Certified Solutions Architect", "Amazon Web Services"),
    ("NEBOSH IGC", "NEBOSH"),
]


def _name(r: random.Random, kind: str) -> tuple[str, str, str]:
    """Return (full name, email local part, country)."""
    if kind == "arabic":
        first = r.choice(ARABIC_FIRST)
        fam = r.choice(ARABIC_FAMILY)
        style = r.randint(0, 3)
        if style == 0:
            full = f"{first} bin {r.choice(ARABIC_FIRST)} {fam}"
        elif style == 1:
            full = f"{first} Abu {r.choice(['Bakr', 'Hamdan', 'Zaid'])}"
        else:
            full = f"{first} {fam}"
        country = r.choice(["ae", "sa", "qa", "kw", "bh", "om", "jo", "eg", "lb"])
    elif kind == "south_asian":
        first, last = r.choice(SOUTH_ASIAN)
        full = f"{first} {last}"
        country = r.choice(["in", "pk", "ae", "qa", "sa"])
    elif kind == "filipino":
        first, last = r.choice(FILIPINO)
        full = f"{first} {last}"
        country = r.choice(["ph", "ae", "sa"])
    else:
        first, last = r.choice(WESTERN)
        full = f"{first} {last}"
        country = r.choice(["gb", "us", "ca", "ae"])
    local = "".join(c for c in full.lower().replace(" ", ".") if c.isalnum() or c == ".")
    return full, local, country


def _ym(y: int, m: int) -> str:
    return f"{y:04d}-{m:02d}"


def make_resume(n: int) -> dict[str, Any]:
    """Build ground truth for resume number ``n`` (deterministic per n).

    Example: ``make_resume(11)["contact"]["email"].endswith("@example.com")``.
    """
    r = random.Random(SEED + n)
    kind = ["arabic", "arabic", "south_asian", "western", "filipino"][n % 5]
    full, local, country = _name(r, kind)
    c = COUNTRIES[country]
    field = FIELDS[n % len(FIELDS)]
    n_roles = r.randint(1, min(4, len(field["titles"])))
    titles = field["titles"][-n_roles:]
    # Build roles newest first, walking back in time; maybe a gap and a same-company promotion.
    end_y, end_m = 2026, 11
    current = r.random() < 0.7
    work = []
    employers = r.sample(EMPLOYERS, k=n_roles)
    promote = n_roles >= 2 and r.random() < 0.4
    for i, title in enumerate(reversed(titles)):
        months = r.randint(14, 50)
        start_total = end_y * 12 + end_m - 1 - months
        sy, sm = divmod(start_total, 12)
        company = employers[i - 1] if promote and i == 1 else employers[i]
        work.append(
            {
                "title": title,
                "company": company,
                "location": r.choice(c["cities"]),
                "start_iso": _ym(sy, sm + 1),
                "end_iso": None if (i == 0 and current) else _ym(end_y, end_m),
                "bullets": r.sample(field["bullets"], k=r.randint(1, 2)),
            }
        )
        gap = r.choice([0, 0, 0, 1, 7, 14])  # occasional career gap (months)
        end_total = start_total - 1 - gap
        end_y, end_m = divmod(end_total, 12)
        end_m += 1
    edu_end_y = end_y if end_m > 6 else end_y - 1
    education = []
    for k in range(r.choice([1, 1, 2])):
        y_end = edu_end_y - 2 * k - (k * 2)
        years = 4 if k == 0 or r.random() < 0.5 else 2
        education.append(
            {
                "degree": r.choice(DEGREES),
                "institution": r.choice(INSTITUTIONS),
                "location": r.choice(c["cities"]),
                "start_iso": _ym(y_end - years, 9),
                "end_iso": _ym(y_end, 6),
            }
        )
    if len(education) == 2:
        education.sort(key=lambda e: e["end_iso"], reverse=True)
    certs = []
    if r.random() < 0.4:
        name, issuer = r.choice(CERTS)
        certs.append(
            {
                "name": name,
                "issuer": issuer,
                "date_iso": _ym(r.randint(2015, 2024), r.randint(1, 12)),
            }
        )
    return {
        "name": full,
        "contact": {
            "email": f"{local}@example.com",
            "phone": c["phone"](r),
            "location": r.choice(c["home"]),
            "url": None,
            "linkedin": None,
        },
        "summary": f"{titles[-1]} with {n_roles} role(s) of experience across the region.",
        "skills": r.sample(field["skills"], k=r.randint(3, len(field["skills"]))),
        "work": work,
        "education": education,
        "certifications": certs,
        "projects": [],
        "languages": LANGS[country],
    }


def main() -> None:
    """Write r011..r050 to ``data/ground_truth``."""
    for n in range(11, 51):
        data = make_resume(n)
        Resume.model_validate(data)
        path: Path = OUT / f"r{n:03d}.json"
        path.write_text(
            json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8"
        )


if __name__ == "__main__":
    main()
