"""Syllabus validation: hierarchy checks, duplicate detection, gap warnings, confidence flags."""

import re
from dataclasses import dataclass, field
from typing import Any

from app.schemas.ai_outputs import ExtractedSyllabusPayload

_NON_ALNUM = re.compile(r"[^\w\u0900-\u097F]+", re.UNICODE)


def normalize_label(value: str) -> str:
    return re.sub(r"\s+", " ", _NON_ALNUM.sub(" ", value.lower())).strip()


def _token_jaccard(a: str, b: str) -> float:
    ta = {tok for tok in normalize_label(a).split() if len(tok) > 1}
    tb = {tok for tok in normalize_label(b).split() if len(tok) > 1}
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


@dataclass
class ValidationReport:
    validated_payload: ExtractedSyllabusPayload
    duplicate_warnings: list[dict[str, Any]] = field(default_factory=list)
    validation_issues: list[dict[str, Any]] = field(default_factory=list)
    low_confidence_items: list[dict[str, Any]] = field(default_factory=list)
    summary: dict[str, int] = field(default_factory=dict)

    @property
    def status(self) -> str:
        if self.summary.get("subjects", 0) == 0:
            return "partial"
        if any(issue["severity"] == "error" for issue in self.validation_issues):
            return "partial"
        return "succeeded"


def validate_extracted_syllabus(
    payload: ExtractedSyllabusPayload, *, low_confidence_threshold: float = 0.6
) -> ValidationReport:
    """Validate structure without inventing or silently discarding extracted syllabus content."""
    report = ValidationReport(validated_payload=payload)
    total_subjects = 0
    total_units = 0
    total_topics = 0
    total_subtopics = 0

    if not payload.semesters:
        report.validation_issues.append(
            {
                "severity": "error",
                "code": "NO_SEMESTERS_EXTRACTED",
                "message": "No semesters or subjects could be identified in this document.",
                "path": "semesters",
            }
        )

    sem_numbers = [s.semester_number for s in payload.semesters]
    if len(sem_numbers) != len(set(sem_numbers)):
        report.validation_issues.append(
            {
                "severity": "warning",
                "code": "DUPLICATE_SEMESTER_NUMBER",
                "message": "Multiple entries share the same semester number.",
                "path": "semesters",
            }
        )

    for sem in payload.semesters:
        seen_subject_codes: set[str] = set()
        if not sem.subjects:
            report.validation_issues.append(
                {
                    "severity": "warning",
                    "code": "EMPTY_SEMESTER",
                    "message": f"{sem.label} contains no extracted subjects.",
                    "path": f"sem.{sem.semester_number}",
                }
            )
        for subj in sem.subjects:
            total_subjects += 1
            code_norm = subj.code.strip().lower()
            if code_norm in seen_subject_codes:
                report.duplicate_warnings.append(
                    {
                        "kind": "duplicate_subject_code",
                        "semester_number": sem.semester_number,
                        "code": subj.code,
                        "title": subj.title,
                    }
                )
            seen_subject_codes.add(code_norm)

            if subj.confidence < low_confidence_threshold:
                report.low_confidence_items.append(
                    {
                        "kind": "subject",
                        "label": f"{subj.code} {subj.title}",
                        "confidence": subj.confidence,
                    }
                )

            if not subj.units:
                report.validation_issues.append(
                    {
                        "severity": "warning",
                        "code": "SUBJECT_WITHOUT_UNITS",
                        "message": f"{subj.code} ({subj.title}) has no extracted units.",
                        "path": f"sem.{sem.semester_number}.{subj.code}",
                    }
                )

            unit_nums = sorted(u.unit_number for u in subj.units)
            if unit_nums and unit_nums != list(range(1, max(unit_nums) + 1)):
                report.validation_issues.append(
                    {
                        "severity": "warning",
                        "code": "UNIT_NUMBERING_GAP",
                        "message": (
                            f"{subj.code} has non-contiguous unit numbers: {unit_nums}. "
                            "Verify against original PDF."
                        ),
                        "path": f"sem.{sem.semester_number}.{subj.code}.units",
                    }
                )

            seen_topics: list[tuple[int, str, str]] = []
            for unit in subj.units:
                total_units += 1
                if unit.confidence < low_confidence_threshold:
                    report.low_confidence_items.append(
                        {
                            "kind": "unit",
                            "label": f"{subj.code} Unit {unit.unit_number}: {unit.title}",
                            "confidence": unit.confidence,
                        }
                    )
                for topic in unit.topics:
                    total_topics += 1
                    norm = normalize_label(topic.title)
                    for prev_unit, prev_title, prev_norm in seen_topics:
                        if norm == prev_norm or _token_jaccard(topic.title, prev_title) >= 0.85:
                            report.duplicate_warnings.append(
                                {
                                    "kind": "duplicate_or_similar_topic",
                                    "subject_code": subj.code,
                                    "topic_a": prev_title,
                                    "unit_a": prev_unit,
                                    "topic_b": topic.title,
                                    "unit_b": unit.unit_number,
                                }
                            )
                            break
                    seen_topics.append((unit.unit_number, topic.title, norm))

                    if topic.confidence < low_confidence_threshold:
                        report.low_confidence_items.append(
                            {
                                "kind": "topic",
                                "label": f"{subj.code} U{unit.unit_number}: {topic.title}",
                                "confidence": topic.confidence,
                            }
                        )
                    total_subtopics += len(topic.subtopics)

            for tb in subj.textbooks:
                if tb.confidence < low_confidence_threshold:
                    report.low_confidence_items.append(
                        {
                            "kind": "textbook",
                            "label": tb.extracted_title or tb.raw_citation_text[:80],
                            "confidence": tb.confidence,
                        }
                    )

    report.summary = {
        "semesters": len(payload.semesters),
        "subjects": total_subjects,
        "units": total_units,
        "topics": total_topics,
        "subtopics": total_subtopics,
        "warnings": len(report.validation_issues) + len(report.duplicate_warnings),
        "low_confidence": len(report.low_confidence_items),
    }
    return report
