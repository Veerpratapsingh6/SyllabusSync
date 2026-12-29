"""CSV formula-injection protection for catalog imports and data exports."""

_DANGEROUS_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def sanitize_csv_cell(value: str | None) -> str:
    """Neutralize spreadsheet formula-injection characters before storing/exporting CSV cells."""
    if value is None:
        return ""
    cleaned = value.replace("\x00", "").strip()
    if cleaned and cleaned[0] in _DANGEROUS_PREFIXES:
        return f"'{cleaned}"
    return cleaned


def strip_csv_formula_prefix(value: str | None) -> str:
    """Strip unsafe leading formula characters from untrusted imported CSV text fields."""
    if value is None:
        return ""
    cleaned = value.replace("\x00", "").strip()
    while cleaned and cleaned[0] in _DANGEROUS_PREFIXES:
        cleaned = cleaned[1:].strip()
    return cleaned
