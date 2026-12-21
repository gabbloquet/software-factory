"""Correspondance déterministe entre les trouvailles d'un relecteur et les défauts plantés.

Règles : PROTOCOL.md § 5.1, vecteurs dans spec/v1/conformance.json. Une trouvaille correspond à
un défaut si elle est dans le même fichier qu'un de ses emplacements, à `tolerance` lignes près,
sur son axe ou un axe qu'il accepte. L'appariement est un pour un et en prend le plus possible :
une trouvaille peut céder son défaut à une autre si elle en a un second compatible.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

DEFAULT_TOLERANCE = 3


@dataclass(frozen=True)
class Zone:
    file: str
    start: int
    end: int

    def __post_init__(self) -> None:
        if self.start > self.end:  # une plage donnée à l'envers reste la même plage
            low, high = self.end, self.start
            object.__setattr__(self, "start", low)
            object.__setattr__(self, "end", high)

    def distance(self, other: "Zone") -> int | None:
        """Lignes d'écart entre deux plages (0 si elles se recouvrent), None si autre fichier."""
        if self.file != other.file:
            return None
        return max(0, self.start - other.end, other.start - self.end)


@dataclass(frozen=True)
class Defect:
    id: str
    locations: tuple[Zone, ...]
    axis: str
    also_axes: tuple[str, ...] = ()

    def accepts(self, axis: str) -> bool:
        return axis == self.axis or axis in self.also_axes


@dataclass(frozen=True)
class Finding:
    zone: Zone
    axis: str
    category: str | None = None


Kind = Literal["tp", "duplicate", "neutral", "fp"]


@dataclass(frozen=True)
class Outcome:
    kind: Kind
    defect_id: str | None = None


@dataclass(frozen=True)
class MatchResult:
    findings: tuple[Outcome, ...]  # une issue par trouvaille, dans l'ordre de la sortie
    missed: tuple[str, ...]  # défauts non trouvés, dans l'ordre du manifeste


def _candidates(finding: Finding, defects: Sequence[Defect], tolerance: int) -> list[int]:
    """Les défauts compatibles, du plus proche au plus lointain, puis dans l'ordre du manifeste."""
    scored = []
    for index, defect in enumerate(defects):
        if not defect.accepts(finding.axis):
            continue
        distances = [
            d for location in defect.locations if (d := finding.zone.distance(location)) is not None
        ]
        if distances and min(distances) <= tolerance:
            scored.append((min(distances), index))
    return [index for _, index in sorted(scored)]


def match(
    findings: Sequence[Finding],
    defects: Sequence[Defect],
    *,
    neutral: Sequence[Zone] = (),
    tolerance: int = DEFAULT_TOLERANCE,
) -> MatchResult:
    candidates = [_candidates(finding, defects, tolerance) for finding in findings]
    owner: dict[int, int] = {}  # défaut -> trouvaille

    def assign(finding: int, seen: set[int]) -> bool:
        for defect in candidates[finding]:
            if defect in seen:
                continue
            seen.add(defect)
            if defect not in owner or assign(owner[defect], seen):
                owner[defect] = finding
                return True
        return False

    for finding in range(len(findings)):
        assign(finding, set())

    matched = {finding: defect for defect, finding in owner.items()}
    outcomes = []
    for index, finding in enumerate(findings):
        if index in matched:
            outcomes.append(Outcome("tp", defects[matched[index]].id))
        elif candidates[index]:
            outcomes.append(Outcome("duplicate"))
        elif any(
            (d := finding.zone.distance(zone)) is not None and d <= tolerance for zone in neutral
        ):
            outcomes.append(Outcome("neutral"))
        else:
            outcomes.append(Outcome("fp"))
    missed = tuple(defect.id for index, defect in enumerate(defects) if index not in owner)
    return MatchResult(tuple(outcomes), missed)
