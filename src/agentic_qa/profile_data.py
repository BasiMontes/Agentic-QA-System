"""Rules for per-person profile data (FRESCO-1405).

The workflow must never invent the allergens or the diet of a person: the
generated test reads them at runtime from the profile API. These helpers make
that rule checkable in the plan and in the proposed specs, instead of leaving it
to the prompt alone.
"""

from __future__ import annotations

import re

ALLERGEN_VALUES = frozenset(
    {
        "altramuces",
        "apio",
        "cacahuete",
        "cacahuetes",
        "frutos secos",
        "gluten",
        "huevo",
        "huevos",
        "lactosa",
        "marisco",
        "moluscos",
        "mostaza",
        "pescado",
        "sesamo",
        "sésamo",
        "soja",
        "sulfitos",
    }
)

_HARDCODED_ARRAY = re.compile(
    r"(?:const|let|var)\s+"
    r"(?:declaredAllergens|declared_alergenos|allergens|alergenos)\b"
    r"[^=]*=\s*\[([^\]]*)\]",
    re.IGNORECASE,
)

_STRING_LITERAL = re.compile(r"['\"]([^'\"]+)['\"]")


def hardcoded_allergens(content: str) -> list[str]:
    """Return the allergen literals assigned to a profile-like array.

    A runtime read such as `const declaredAllergens = profile.alergenos` has no
    array literal and is accepted.
    """
    found: list[str] = []
    for match in _HARDCODED_ARRAY.finditer(content):
        for literal in _STRING_LITERAL.findall(match.group(1)):
            value = literal.strip()
            if value.lower() in ALLERGEN_VALUES:
                found.append(value)
    return found


def allergens_in_value(value: str) -> list[str]:
    """Return the allergens mentioned by a plan data value, if any."""
    normalized = re.sub(r"[^a-záéíóúüñ ]", " ", value.lower())
    return sorted(
        allergen for allergen in ALLERGEN_VALUES if allergen in normalized
    )
