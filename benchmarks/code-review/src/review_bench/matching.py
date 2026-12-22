"""Correspondance déterministe entre les trouvailles d'un relecteur et les défauts plantés.

Règles : PROTOCOL.md § 5.1, vecteurs dans spec/v1/conformance.json. Une trouvaille correspond à
un défaut si elle est dans le même fichier qu'un de ses emplacements, à `tolerance` lignes près,
sur son axe ou un axe qu'il accepte. L'appariement est un pour un : le plus grand nombre
d'abord, puis la meilleure qualité d'ensemble.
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
    category: str | None = None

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


@dataclass(frozen=True)
class Neutral:
    """Trouvaille défendable, ni vraie ni fausse. Sans `axes`, la zone vaut pour tous."""

    zone: Zone
    axes: tuple[str, ...] = ()

    def covers(self, finding: Finding, tolerance: int) -> bool:
        distance = finding.zone.distance(self.zone)
        near = distance is not None and distance <= tolerance
        return near and (not self.axes or finding.axis in self.axes)


Fit = tuple[int, int, int]  # distance, catégorie différente, écart de taille : petit = bon


def _fits(finding: Finding, defects: Sequence[Defect], tolerance: int) -> dict[int, Fit]:
    """Les défauts compatibles, et la qualité de chaque correspondance.

    Une trouvaille d'une ligne va au défaut d'une ligne, pas à la fonction qui l'englobe : d'où
    l'écart de taille.
    """
    size = finding.zone.end - finding.zone.start
    result = {}
    for index, defect in enumerate(defects):
        if not defect.accepts(finding.axis):
            continue
        other = defect.category is None or defect.category != finding.category
        fits = [
            (distance, int(other), abs(location.end - location.start - size))
            for location in defect.locations
            if (distance := finding.zone.distance(location)) is not None and distance <= tolerance
        ]
        if fits:
            result[index] = min(fits)
    return result


def _assign(fits: Sequence[dict[int, Fit]]) -> tuple[int | None, ...]:
    """Le défaut de chaque trouvaille : le plus d'appariements, puis les meilleurs.

    À égalité, la première trouvaille et le premier défaut du manifeste. Une PR a peu de défauts :
    on parcourt tous les ensembles de défauts déjà pris.
    """
    last = 1 << 30  # « aucun » passe après tout défaut
    best = {0: ((0, 0, 0, 0), ())}
    for options in fits:
        step = {}
        for taken, (cost, chosen) in best.items():
            moves = [(taken, cost, (*chosen, last))]
            for defect, fit in options.items():
                if not taken >> defect & 1:
                    total = (cost[0] - 1, *(a + b for a, b in zip(cost[1:], fit, strict=True)))
                    moves.append((taken | 1 << defect, total, (*chosen, defect)))
            for mask, total, picks in moves:
                if mask not in step or (total, picks) < step[mask]:
                    step[mask] = (total, picks)
        best = step
    return tuple(None if pick == last else pick for pick in min(best.values())[1])


def match(
    findings: Sequence[Finding],
    defects: Sequence[Defect],
    *,
    neutral: Sequence[Neutral] = (),
    tolerance: int = DEFAULT_TOLERANCE,
) -> MatchResult:
    fits = [_fits(finding, defects, tolerance) for finding in findings]
    assigned = _assign(fits)
    outcomes = []
    for finding, options, defect in zip(findings, fits, assigned, strict=True):
        if defect is not None:
            outcomes.append(Outcome("tp", defects[defect].id))
        elif options:
            outcomes.append(Outcome("duplicate"))
        elif any(zone.covers(finding, tolerance) for zone in neutral):
            outcomes.append(Outcome("neutral"))
        else:
            outcomes.append(Outcome("fp"))
    missed = tuple(d.id for index, d in enumerate(defects) if index not in assigned)
    return MatchResult(tuple(outcomes), missed)
