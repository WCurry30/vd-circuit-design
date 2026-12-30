import re
def _normalize_circuit_type(requirement: str, raw_type: str) -> str:
    """Map method-visible functional intent to the registered expert taxonomy."""

    lowered = requirement.lower()
    if "low-pass filter" in lowered or "low pass filter" in lowered:
        return "filter"
    if "constant-current led" in lowered or "constant current led" in lowered:
        return "led_constant_current"
    if "zener" in lowered:
        return "zener_regulator"
    if "common-emitter" in lowered or "common emitter" in lowered:
        return "bjt_amplifier"
    aliases = {
        "filter": "filter",
        "bjt_amplifier": "bjt_amplifier",
        "opamp_amplifier": "opamp_amplifier",
        "zener_regulator": "zener_regulator",
        "led_constant_current": "led_constant_current",
    }
    if raw_type in aliases:
        return aliases[raw_type]
    if raw_type == "amplifier":
        return "bjt_amplifier" if "transistor" in lowered or "npn" in lowered else "opamp_amplifier"
    # The 40-task artifact-coverage profile contains timing, control, sensor,
    # and driver families outside the five quantitative expert routes. Keep
    # them runnable through a declared generic route; the 10-task functional
    # profile never uses this fallback.
    return "generic_circuit"


