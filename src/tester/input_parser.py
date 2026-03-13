from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass
class TestScenario:
    title: str
    description: str
    preconditions: list[str]
    operations: list[str]
    expected_results: list[str]
    raw_text: str


_SECTION_PATTERNS = {
    "preconditions": re.compile(
        r"^##\s*(前提条件|Preconditions?|Prerequisites?)\s*$", re.IGNORECASE
    ),
    "operations": re.compile(
        r"^##\s*(操作|Operations?|Steps?|手順)\s*$", re.IGNORECASE
    ),
    "expected_results": re.compile(
        r"^##\s*(期待(動作|結果)|Expected\s*(Results?|Behavior))\s*$", re.IGNORECASE
    ),
}


def _extract_list_items(lines: list[str]) -> list[str]:
    items = []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        # numbered list: "1. foo" or bullet: "- foo" or "* foo"
        m = re.match(r"^(?:\d+\.|[-*])\s+(.+)$", line)
        if m:
            items.append(m.group(1))
        elif line.startswith("#"):
            break
        else:
            items.append(line)
    return items


def parse(text: str) -> TestScenario:
    lines = text.splitlines()

    title = ""
    description_lines: list[str] = []
    sections: dict[str, list[str]] = {
        "preconditions": [],
        "operations": [],
        "expected_results": [],
    }

    current_section: str | None = None

    for line in lines:
        # H1 → title
        m = re.match(r"^#\s+(.+)$", line)
        if m and not title:
            title = m.group(1).strip()
            current_section = None
            continue

        # H2 → section detection
        matched_section = None
        for key, pattern in _SECTION_PATTERNS.items():
            if pattern.match(line.strip()):
                matched_section = key
                break

        if matched_section:
            current_section = matched_section
            continue

        # H2 that doesn't match known sections → reset current section
        if re.match(r"^##\s+", line):
            current_section = None
            continue

        if current_section:
            sections[current_section].append(line)
        elif title:
            # Between H1 and first H2 → description
            description_lines.append(line)

    return TestScenario(
        title=title,
        description="\n".join(description_lines).strip(),
        preconditions=_extract_list_items(sections["preconditions"]),
        operations=_extract_list_items(sections["operations"]),
        expected_results=_extract_list_items(sections["expected_results"]),
        raw_text=text,
    )
