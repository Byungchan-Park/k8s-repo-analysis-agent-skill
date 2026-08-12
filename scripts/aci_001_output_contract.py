"""Deterministic normalization boundary for free-form YAML responses."""

import re

import yaml


_OUTER_YAML_FENCE = re.compile(
    r"\A(?:\ufeff)?[ \t\r\n]*```(?:yaml|yml)[ \t]*\r?\n"
    r"(?P<payload>.*?)(?:(?P<linebreak>\r?\n)|(?<=\n))[ \t]*```[ \t\r\n]*\Z",
    re.IGNORECASE | re.DOTALL,
)


def _yaml_document(text: str) -> bool:
    try:
        return len(list(yaml.safe_load_all(text))) == 1
    except yaml.YAMLError:
        return False


def normalize_freeform_yaml(text: str) -> tuple[str | None, str, str | None]:
    """Validate raw YAML or remove exactly one complete outer YAML fence."""
    if _yaml_document(text):
        return text, "RAW_VALID_YAML", None

    match = _OUTER_YAML_FENCE.fullmatch(text)
    if match is None:
        return None, "REJECTED", "payload contains content outside one complete outer YAML fence"

    payload = match.group("payload") + (match.group("linebreak") or "")
    if not _yaml_document(payload):
        return None, "REJECTED", "fenced payload is not valid YAML"
    return payload, "SINGLE_OUTER_YAML_FENCE", None
