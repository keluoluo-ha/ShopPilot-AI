"""Discover SOP metadata, then read the selected procedure and resources."""

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1] / "skills"


@dataclass(frozen=True)
class Skill:
    name: str
    description: str
    triggers: tuple[str, ...]
    agents: tuple[str, ...]
    reference_when: str


@lru_cache(maxsize=1)
def catalog() -> dict[str, Skill]:
    result = {}
    for file in sorted(ROOT.glob("tk-*/SKILL.md")):
        with file.open(encoding="utf-8") as stream:
            if stream.readline().strip() != "---":
                raise ValueError(f"Missing metadata: {file}")
            lines = []
            for line in stream:
                if line.strip() == "---":
                    break
                lines.append(line)
        data = yaml.safe_load("".join(lines))
        if data["name"] != file.parent.name:
            raise ValueError(f"Unexpected skill name: {file}")
        meta = data["metadata"]
        result[data["name"]] = Skill(
            data["name"], data["description"], tuple(meta["triggers"].split()),
            tuple(meta["agents"].split()), meta["reference_when"],
        )
    return result


def select_skills(query: str) -> list[Skill]:
    text = query.casefold()
    def position(skill: Skill) -> int:
        return min((text.index(word) for word in (*skill.triggers, skill.name) if word in text),
                   default=len(text))
    return sorted((s for s in catalog().values() if position(s) < len(text)), key=position)


def resource_paths(name: str, query: str) -> list[str]:
    skill = catalog()[name]
    paths = ["SKILL.md", "templates/report.md"]
    if skill.reference_when in query:
        paths.append("references/check.md")
    return paths


def instructions(name: str, query: str) -> str:
    parts = []
    for path in resource_paths(name, query):
        content = (ROOT / name / path).read_text(encoding="utf-8")
        parts.append(content.split("---", 2)[2] if path == "SKILL.md" else content)
    return "\n".join(parts)
