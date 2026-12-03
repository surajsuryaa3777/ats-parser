"""Heuristic parser: section segmentation + regex + lexicons, with spaCy as fallback.

All headings, date formats and keyword lexicons come from ``data/headings.yaml``.

Example:
    >>> from ats_parser.ingest.base import IngestedDoc, Line
    >>> from ats_parser.parsers.heuristic import HeuristicBackend
    >>> doc = IngestedDoc(path="x.txt", kind="txt", lines=[Line(text=t) for t in [
    ...     "Jane Doe", "jane@example.com | +1 415 555 0132 | Austin, TX",
    ...     "EXPERIENCE", "Engineer | Acme Inc. | Jan 2020 - Present"]])
    >>> r = HeuristicBackend().parse(doc, "ex").extracted
    >>> (r.name, r.work[0].company, r.work[0].start_iso, r.work[0].end_iso)
    ('Jane Doe', 'Acme Inc.', '2020-01', None)
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, Literal

from ats_parser.ingest.base import IngestedDoc, Line
from ats_parser.normalize.dates import find_dates, find_range, strip_dates
from ats_parser.normalize.headings import canonical_heading, heading_key
from ats_parser.normalize.names import normalize_name
from ats_parser.normalize.phones import find_phone
from ats_parser.normalize.text import clean_line, fold
from ats_parser.parsers.base import ParserBackend, register
from ats_parser.resources import load_resources
from ats_parser.schema import (
    Certification,
    Contact,
    EducationItem,
    ParseResult,
    Resume,
    WorkItem,
)

log = logging.getLogger(__name__)

EMAIL_RE = re.compile(r"[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)+")
URL_RE = re.compile(r"(https?://\S+|www\.\S+|linkedin\.com/\S+)", re.IGNORECASE)
_STRONG_SEP = re.compile(r"\s+[|·•]\s+|\s+-\s+")
_AT = re.compile(r"^(?P<left>.*\S)\s+(?:at|@)\s+(?P<right>\S.*)$", re.IGNORECASE)
_LIST_SPLIT = re.compile(r"\s*[,;|•·]\s*")
_DESC_WORDS = 12

Kind = Literal["title", "org", "inst", "degree", "geo", "unknown"]


# ---------------------------------------------------------------- lexicon helpers


def _kw_pattern(words: list[str]) -> re.Pattern[str]:
    alts = sorted((re.escape(fold(w)) for w in words), key=len, reverse=True)
    return re.compile(r"(?<![a-z0-9])(?:" + "|".join(alts) + r")(?![a-z0-9])")


@lru_cache(maxsize=1)
def _patterns() -> dict[str, re.Pattern[str]]:
    lex = load_resources().lexicon
    return {
        "title": _kw_pattern(lex.job_title_keywords),
        "org": _kw_pattern(lex.company_suffixes),
        "degree": _kw_pattern(lex.degree_keywords),
        "inst": _kw_pattern(lex.institution_keywords),
    }


def _has(kind: str, text: str) -> bool:
    return bool(_patterns()[kind].search(fold(text)))


def is_geo(text: str) -> bool:
    """True if the last comma-piece (or the whole string) is a known place.

    Example: ``is_geo("Al Barsha, Dubai, UAE")`` -> ``True``; ``is_geo("Acme Inc.")`` -> ``False``.
    """
    terms = load_resources().lexicon.geo_terms()
    pieces = [fold(p).strip(" .") for p in text.split(",") if p.strip()]
    if not pieces:
        return False
    return pieces[-1] in terms


def _has_any_kw(text: str) -> bool:
    return any(_has(k, text) for k in ("title", "org", "degree", "inst"))


def _classify(piece: str, mode: Literal["work", "edu"]) -> Kind:
    if mode == "edu":
        if _has("degree", piece):
            return "degree"
        if _has("inst", piece):
            return "inst"
    else:
        if _has("inst", piece) or re.search(
            r"(?<![a-z])("
            + "|".join(re.escape(fold(s)) for s in load_resources().lexicon.company_suffixes)
            + r")\.?$",
            fold(piece).strip(),
        ):
            return "org"
        if _has("title", piece):
            return "title"
        if _has("org", piece):
            return "org"
    if is_geo(piece) and not _has_any_kw(piece):
        return "geo"
    return "unknown"


def _split_geo_suffix(text: str) -> tuple[str, str | None]:
    """Split 'Org, City, Country' into ('Org', 'City, Country')."""
    pieces = [p.strip() for p in text.split(",")]
    pieces = [p for p in pieces if p]
    if len(pieces) < 2 or not is_geo(pieces[-1]):
        if len(pieces) == 1 and is_geo(pieces[0]) and not _has_any_kw(pieces[0]):
            return "", pieces[0]
        return text, None
    terms = load_resources().lexicon.geo_terms()
    k = 1
    while k < len(pieces):
        idx = len(pieces) - k - 1
        cand = pieces[idx]
        if _has_any_kw(cand) or len(cand.split()) > 3:
            break
        if idx == 0 and fold(cand).strip(" .") not in terms:
            break
        k += 1
    head = ", ".join(pieces[: len(pieces) - k])
    if not head:
        return "", ", ".join(pieces)
    return head, ", ".join(pieces[len(pieces) - k :])


def _tokens(text: str, mode: Literal["work", "edu"]) -> list[tuple[Kind, str]]:
    out: list[tuple[Kind, str]] = []
    for part in _STRONG_SEP.split(text):
        part = part.strip(" ,;:|")
        if not part:
            continue
        m = _AT.match(part)
        if (
            mode == "work"
            and m
            and (_has("title", m.group("left")) or _has("org", m.group("right")))
        ):
            out.append(("title", m.group("left").strip(" ,")))
            part = m.group("right")
        head, geo = _split_geo_suffix(part)
        if head:
            pieces = (
                [head]
                if mode == "work" and not _has("title", head)
                else [p.strip() for p in head.split(",") if p.strip()]
            )
            for piece in pieces:
                out.append((_classify(piece, mode), piece.strip(" ,;:")))
        if geo:
            out.append(("geo", geo))
    return out


# ---------------------------------------------------------------- segmentation


@dataclass
class Sections:
    """Lines grouped by canonical section; ``top`` is everything before the first heading."""

    top: list[Line] = field(default_factory=list)
    by_name: dict[str, list[Line]] = field(default_factory=dict)
    headings: list[str] = field(default_factory=list)


def _heading_of(line: Line) -> tuple[str | None, str]:
    if line.bullet or len(line.text.split()) > 6:
        if ":" in line.text:
            head, _, rest = line.text.partition(":")
            canon = canonical_heading(head)
            if canon and len(head.split()) <= 4:
                return canon, rest.strip()
        return None, ""
    canon = canonical_heading(line.text)
    if canon:
        return canon, ""
    if ":" in line.text:
        head, _, rest = line.text.partition(":")
        canon = canonical_heading(head)
        if canon and len(head.split()) <= 4:
            return canon, rest.strip()
    return None, ""


def segment(lines: list[Line]) -> Sections:
    """Split lines into sections using ``headings.yaml``.

    Example: ``segment([Line(text="SKILLS"), Line(text="Go")]).by_name["skills"][0].text == "Go"``.
    """
    sec = Sections()
    current: str | None = None
    for ln in lines:
        canon, rest = _heading_of(ln)
        if canon:
            current = canon
            sec.headings.append(heading_key(ln.text))
            sec.by_name.setdefault(canon, [])
            if rest:
                sec.by_name[canon].append(ln.model_copy(update={"text": rest}))
            continue
        if current is None:
            sec.top.append(ln)
        else:
            sec.by_name[current].append(ln)
    return sec


# ---------------------------------------------------------------- spaCy fallback


@lru_cache(maxsize=1)
def _nlp() -> Any:
    try:
        import spacy

        return spacy.load("en_core_web_sm", disable=["parser", "lemmatizer"])
    except (ImportError, OSError) as exc:
        log.warning("spaCy model unavailable, NER fallback disabled: %s", exc)
        return None


def _ents(text: str, label: str) -> list[str]:
    nlp = _nlp()
    if nlp is None or not text:
        return []
    return [e.text for e in nlp(text).ents if e.label_ == label]


# ---------------------------------------------------------------- field extractors


def _strip_label(text: str) -> str:
    labels = load_resources().lexicon.contact_labels
    m = re.match(r"^\s*([A-Za-z\- ]{2,12})\s*:\s*(.*)$", text)
    if m and fold(m.group(1)).strip() in labels:
        return m.group(2).strip()
    return text


def _contact_segments(lines: list[Line]) -> list[str]:
    segs: list[str] = []
    for ln in lines:
        for s in re.split(r"\s+[|·•;]\s+|\s{3,}", ln.text):
            s = _strip_label(s.strip())
            if s:
                segs.append(s)
    return segs


def _extract_contact(
    top: list[Line], all_lines: list[Line], conf: dict[str, float]
) -> tuple[str | None, Contact]:
    pool = top if top else all_lines[:8]
    text = "\n".join(ln.text for ln in pool)
    email_m = EMAIL_RE.search(text) or EMAIL_RE.search("\n".join(ln.text for ln in all_lines))
    email = email_m.group(0).lower().rstrip(".") if email_m else None
    phone = None
    for ln in pool + all_lines:
        if find_range(ln.text):
            continue
        phone = find_phone(EMAIL_RE.sub(" ", ln.text))
        if phone:
            break
    url_m = URL_RE.search(text)
    location = None
    name = None
    for seg in _contact_segments(pool):
        po_box = bool(re.match(r"(?i)^p\.?\s?o\.?\s*box\s+\d+", seg))
        if (
            EMAIL_RE.search(seg)
            or URL_RE.search(seg)
            or (sum(c.isdigit() for c in seg) >= 5 and not po_box)
        ):
            continue
        if (
            location is None
            and is_geo(seg)
            and not (_has("title", seg) or _has("org", seg) or _has("inst", seg))
        ):
            location = seg
            continue
        if name is None and _looks_like_name(seg):
            name = seg
    conf["email"] = 1.0 if email else 0.0
    conf["phone"] = 1.0 if phone else 0.0
    conf["location"] = 0.9 if location else 0.0
    if name:
        conf["name"] = 0.9
    else:
        persons = _ents(text, "PERSON")
        if persons:
            name = persons[0]
            conf["name"] = 0.6
        else:
            conf["name"] = 0.0
    linkedin = url_m.group(0) if url_m and "linkedin" in url_m.group(0).lower() else None
    url = url_m.group(0) if url_m and not linkedin else None
    return normalize_name(name), Contact(
        email=email, phone=phone, location=location, url=url, linkedin=linkedin
    )


def _looks_like_name(seg: str) -> bool:
    words = seg.replace(",", " ").split()
    if not 1 < len(words) <= 6 or any(c.isdigit() for c in seg):
        return False
    if canonical_heading(seg) or _has("title", seg) or _has("org", seg):
        return False
    alpha = [w for w in words if re.fullmatch(r"[A-Za-zÀ-ɏ'\-.]+", w)]
    return len(alpha) == len(words)


@dataclass
class _Entry:
    header: list[str] = field(default_factory=list)
    date_line: str = ""
    start: str | None = None
    end: str | None = None
    has_dates: bool = False
    bullets: list[str] = field(default_factory=list)


def _is_description(ln: Line) -> bool:
    t = ln.text
    if ln.bullet or len(t.split()) >= _DESC_WORDS:
        return True
    # A sentence ending in a full stop, unless the stop belongs to "Co." / "Inc." etc.
    # Short achievement lines usually open with a past-tense verb ("Supervised a ward.").
    words = t.split()
    sentence = len(words) > 5 or (len(words) >= 3 and words[0].lower().endswith("ed"))
    return t.endswith(".") and sentence and not _patterns()["org"].search(fold(words[-1]))


Wants = Callable[["_Entry", str], bool]


def _entries(
    lines: list[Line], allow_single_date: bool, wants: Wants | None = None
) -> list[_Entry]:
    """Group lines into entries anchored on date lines.

    ``wants(entry, line)`` lets a line that directly follows a date line complete that
    entry (e.g. an institution printed under "Degree (2014 - 2018)").
    """
    entries: list[_Entry] = []
    pending: list[str] = []
    just_closed = False
    for ln in lines:
        rng = None if ln.bullet else find_range(ln.text)
        if rng is None and _is_description(ln):
            if entries:
                entries[-1].bullets.append(ln.text)
            just_closed = False
            continue
        if rng:
            rest = strip_dates(ln.text).strip(" ,;:|-()")
            header = [*pending, rest] if rest else list(pending)
            entries.append(
                _Entry(header=header, start=rng.start, end=rng.end, has_dates=True, date_line=rest)
            )
            pending = []
            just_closed = True
            continue
        if allow_single_date:
            dates = find_dates(ln.text)
            if dates:
                rest = strip_dates(ln.text).strip(" ,;:|-")
                rest = re.sub(r"(?i)^(graduated|expected|completed|class of)\s*", "", rest)
                header = [*pending, rest] if rest else list(pending)
                entries.append(_Entry(header=header, end=dates[-1], has_dates=True, date_line=rest))
                pending = []
                just_closed = True
                continue
        if (
            just_closed
            and not pending
            and wants is not None
            and entries
            and wants(entries[-1], ln.text)
        ):
            entries[-1].header.append(ln.text)
            just_closed = False
            continue
        just_closed = False
        pending.append(ln.text)
    if pending and entries and not entries[-1].header:
        entries[-1].header = pending
    elif pending:
        entries.append(_Entry(header=pending))
    return entries


def _extract_work(lines: list[Line], conf: dict[str, float]) -> list[WorkItem]:
    items: list[WorkItem] = []
    prev_company: str | None = None
    for e in _entries(lines, allow_single_date=False, wants=_work_wants):
        toks = [t for h in e.header for t in _tokens(h, "work")]
        title = next((v for k, v in toks if k == "title"), None)
        company = next((v for k, v in toks if k == "org"), None)
        location = next((v for k, v in toks if k == "geo"), None)
        unknown = [v for k, v in toks if k == "unknown"]
        if title is None and unknown and len(e.header) > 1 and e.date_line:
            # "Company" line, then "Title, dates": the title shares the date line.
            dl = [v for k, v in _tokens(e.date_line, "work") if k == "unknown"]
            if dl and dl[0] in unknown:
                title = dl[0]
                unknown.remove(dl[0])
        if title is None and unknown:
            title = unknown.pop(0)
        if company is None and unknown:
            company = unknown.pop(0)
        if company is None:
            orgs = _ents(" | ".join(e.header), "ORG")
            company = orgs[0] if orgs else prev_company
        if title is None and company is None and not e.has_dates:
            continue
        prev_company = company
        items.append(
            WorkItem(
                title=title,
                company=company,
                location=location,
                start_iso=e.start,
                end_iso=e.end,
                bullets=e.bullets,
            )
        )
    conf["work"] = (
        0.9 if items and all(w.title and w.company for w in items) else (0.5 if items else 0.0)
    )
    return items


def _kinds(text: str, mode: Literal["work", "edu"]) -> set[str]:
    return {k for k, _ in _tokens(text, mode)}


def _work_wants(entry: _Entry, line: str) -> bool:
    have = {k for h in entry.header for k, _ in _tokens(h, "work")}
    got = _kinds(line, "work")
    return (
        not have & {"org", "unknown"}
        and "title" in have
        and "title" not in got
        and bool(got & {"org", "unknown"})
    )


def _edu_wants(entry: _Entry, line: str) -> bool:
    have = {k for h in entry.header for k, _ in _tokens(h, "edu")}
    got = _kinds(line, "edu")
    return (
        not have & {"inst", "unknown"}
        and "degree" in have
        and "degree" not in got
        and bool(got & {"inst", "unknown"})
    )


def _extract_education(lines: list[Line], conf: dict[str, float]) -> list[EducationItem]:
    items: list[EducationItem] = []
    for e in _entries(lines, allow_single_date=True, wants=_edu_wants):
        toks = [t for h in e.header for t in _tokens(h, "edu")]
        degree = next((v for k, v in toks if k == "degree"), None)
        inst = next((v for k, v in toks if k == "inst"), None)
        location = next((v for k, v in toks if k == "geo"), None)
        unknown = [v for k, v in toks if k == "unknown"]
        if inst is None and unknown:
            inst = unknown.pop(0)
        if degree is None and unknown:
            degree = unknown.pop(0)
        if degree is None and inst is None:
            continue
        items.append(
            EducationItem(
                degree=degree, institution=inst, location=location, start_iso=e.start, end_iso=e.end
            )
        )
    conf["education"] = (
        0.9 if items and all(x.degree and x.institution for x in items) else (0.5 if items else 0.0)
    )
    return items


def _split_list(lines: list[Line]) -> list[str]:
    out: list[str] = []
    for ln in lines:
        text = re.sub(r"^[A-Za-z &]{2,30}:\s*", "", ln.text) if ":" in ln.text else ln.text
        for item in _LIST_SPLIT.split(text):
            item = item.strip(" .")
            if item and item not in out:
                out.append(item)
    return out


def _extract_certs(lines: list[Line]) -> list[Certification]:
    out: list[Certification] = []
    for ln in lines:
        dates = find_dates(ln.text)
        text = strip_dates(ln.text).strip(" ,;|-")
        parts = [p.strip() for p in re.split(r",\s*|\s+[|–-]\s+", text) if p.strip()]
        if not parts:
            continue
        out.append(
            Certification(
                name=parts[0],
                issuer=parts[1] if len(parts) > 1 else None,
                date_iso=dates[-1] if dates else None,
            )
        )
    return out


# ---------------------------------------------------------------- backend


def parse_resume(doc: IngestedDoc) -> tuple[Resume, dict[str, float], list[str]]:
    """Run the heuristic pipeline on an ingested document.

    Example: ``parse_resume(doc)[0].contact.email``.
    """
    lines = doc.parse_lines()
    conf: dict[str, float] = {}
    warnings: list[str] = list(doc.warnings)
    sec = segment(lines)
    name, contact = _extract_contact(sec.top, lines, conf)
    work = _extract_work(sec.by_name.get("experience", []), conf)
    education = _extract_education(sec.by_name.get("education", []), conf)
    skills = _split_list(sec.by_name.get("skills", []))
    conf["skills"] = 1.0 if skills else 0.0
    summary_lines = sec.by_name.get("summary", [])
    summary = clean_line(" ".join(ln.text for ln in summary_lines)) or None
    resume = Resume(
        name=name,
        contact=contact,
        summary=summary,
        skills=skills,
        work=work,
        education=education,
        certifications=_extract_certs(sec.by_name.get("certifications", [])),
        languages=_split_list(sec.by_name.get("languages", [])),
    )
    if "experience" not in sec.by_name:
        warnings.append("no experience section heading recognised")
    if "education" not in sec.by_name:
        warnings.append("no education section heading recognised")
    return resume, dict(sorted(conf.items())), warnings


@register("heuristic")
class HeuristicBackend(ParserBackend):
    """Regex + lexicon + spaCy heuristic parser (always available)."""

    name = "heuristic"

    def parse(self, doc: IngestedDoc, resume_id: str) -> ParseResult:
        """Parse a document. Example: ``HeuristicBackend().parse(doc, "r001").backend``."""
        resume, conf, warnings = parse_resume(doc)
        return ParseResult(
            resume_id=resume_id,
            backend=self.name,
            extracted=resume,
            confidence=conf,
            raw_text=doc.text,
            warnings=warnings,
        )
