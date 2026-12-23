"""Reads a short planning request such as "Close CSK in August".

The parser is a fixed vocabulary, not a language model: it runs offline, always gives the same
answer, and says what is missing instead of guessing.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .network import MEAN_PERIOD, Network
from .scenario import Response

_MONTHS = (
    "january",
    "february",
    "march",
    "april",
    "may",
    "june",
    "july",
    "august",
    "september",
    "october",
    "november",
    "december",
)
_CLOSE = r"\b(clos\w*|shut\w*|deactivat\w*|outage|offline|unavailable|without|disrupt\w*)\b"
_SPELLINGS = {
    "CNK": ("cro north", "north kozhikode", "west hill"),
    "CSK": ("cro south", "south kozhikode", "beypore"),
    "TKD": ("tso kozhikode", "tso", "vellayil"),
    "KYD": ("koyilandy", "quilandy", "karuvannur"),
    "VDK": ("vadakara", "vatakara", "villiappally"),
    "TSY": ("thamarassery", "thamarasseri", "vavadu"),
}


@dataclass(frozen=True)
class PlanningRequest:
    closed: tuple[str, ...] = ()
    period: str | None = None
    response: Response | None = None
    problem: str | None = None
    """What the reader still needs to supply. ``None`` means the request is complete."""


def parse_request(text: str, network: Network) -> PlanningRequest:
    clean = " ".join(text.lower().split())
    example = 'Try "Close CSK in August".'
    if not clean:
        return PlanningRequest(problem=f"Enter a request first. {example}")

    depots = tuple(code for code in network.depot_codes if _mentions(clean, code, network))
    period = _period(clean, network.periods)
    wants_closure = re.search(_CLOSE, clean) is not None
    if not wants_closure and period is None:
        return PlanningRequest(
            problem=f"This box handles depot closures and planning months only. {example}"
        )
    if wants_closure and not depots:
        codes = ", ".join(network.depot_codes)
        return PlanningRequest(problem=f"Which depot should close? Use one of {codes}. {example}")
    if wants_closure and len(depots) == network.n_depots:
        return PlanningRequest(problem="At least one depot must stay open.")

    response = None
    if re.search(r"\b(optimal|optimi[sz]e\w*|re-?optimi[sz]e\w*|exact)\b", clean):
        response = Response.REOPTIMISE
    elif re.search(r"\b(re-?cluster\w*|penalty)\b", clean):
        response = Response.RECLUSTER
    return PlanningRequest(depots if wants_closure else (), period, response)


def _mentions(text: str, code: str, network: Network) -> bool:
    names = {code.lower(), *_SPELLINGS.get(code, ())}
    names.add(network.depots[network.depot_codes.index(code)].name.lower())
    return any(re.search(rf"\b{re.escape(name)}\b", text) for name in names)


def _period(text: str, periods: tuple[str, ...]) -> str | None:
    if re.search(r"\b(average|mean|typical)\b", text):
        return MEAN_PERIOD
    found = [
        number
        for number, name in enumerate(_MONTHS, start=1)
        if re.search(rf"\b({name}|{name[:3]}|{name[:4]})\b", text)
    ]
    # "may" is also a verb, so another month in the same sentence takes precedence.
    if len(found) > 1 and 5 in found:
        found.remove(5)
    if len(found) != 1:
        return None
    matches = [period for period in periods if int(period[5:]) == found[0]]
    return matches[-1] if matches else None
