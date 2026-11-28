"""vw_measure_position: formatting of the measured distances (server side, pure)."""

from __future__ import annotations

# Fields that carry patch or identity data: writing a distance there would destroy it.
FORBIDDEN_FIELDS = ("Position", "Symbol Name", "UniverseAddress", "Universe", "DMX Address",
                    "Channel", "Unit Number")


def format_distance(distance: float, decimals: int = 2, decimal_comma: bool = False) -> str:
    """Fixed decimals, no unit, "-" for negatives, never "-0.00" (a value that
    rounds to zero is written without sign), a comma instead of the point when
    the document formats decimals that way."""
    value = round(float(distance), decimals)
    if value == 0:
        value = 0.0  # also normalises negative zero
    text = f"{value:.{decimals}f}"
    return text.replace(".", ",") if decimal_comma else text
