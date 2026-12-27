"""Bounded lexical probes for ARC-001. A match is only a retrieval candidate.

Keep the ARC result verbatim. In particular, a table separator here is a way
to find a grid to inspect. It cannot establish what either column measures.
"""

import re

_DASHES = "-‐‑‒–—−"
_DASH = re.escape(_DASHES)
_GAP = r"[^\S\r\n]{0,12}"
_FRACTION = r"([0-9]{1,3})\s{0,12}[/⁄]\s{0,12}([0-9]{1,3})"
_THREAD = re.compile(
    rf"(?:#{_GAP})?([0-9]{{1,3}}){_GAP}[{_DASH}]{_GAP}([0-9]{{1,4}})"
)
_FRACTIONAL = re.compile(
    rf"(?:¼|{_FRACTION})(?:{_GAP}[{_DASH}]{_GAP}([0-9]{{1,4}}))?"
)
# ARC indexes the first three as internal connectors. The remaining
# spellings probe separate fields and two kinds of signed second token.
_JOINERS = ("-", "–", "−", " | ", " -", " −")
_BOUNDARY = rf"(?<![\w#./⁄±+×{_DASH}])"
_END = rf'(?![\w/⁄%″"×+{_DASH}]|[.,][0-9])'
_METRIC = re.compile(rf"{_GAP}\(?(?:mm|cm|µm|m)\b")


def _selector(query):
    if type(query) is not str or not 1 <= len(query) <= 256:
        raise ValueError("invalid_archive_query")
    # ARC requests require printable text. A split fraction in an indexed
    # passage is probed with spaces and checked against the original below.
    if not query.isprintable() or not query.strip():
        raise ValueError("invalid_archive_query")
    text = query.strip()
    if match := _THREAD.fullmatch(text):
        size, count = match.groups()
        return [size, "#" + size], count, rf"(?:#{_GAP})?{size}"
    if match := _FRACTIONAL.fullmatch(text):
        top, bottom, count = match.groups()
        if top is None:
            top, bottom = "1", "4"
        forms = [f"{top}/{bottom}", f"{top} / {bottom}"]
        pattern = rf"{top}\s{{0,12}}[/⁄]\s{{0,12}}{bottom}"
        if forms[0] == "1/4":
            forms.insert(1, "¼")
            pattern = rf"(?:¼|{pattern})"
        return forms, count, pattern
    return [], None, re.escape(text)


def aliases(query: str) -> list[str]:
    """Original first, then exact digit-preserving probes. At most 1 + 3 × 6."""
    forms, count, _ = _selector(query)
    alternatives = [left + joiner + count for joiner in _JOINERS for left in forms] if count else forms
    return list(dict.fromkeys([query, *alternatives]))


def plan(query: str) -> list[dict]:
    """Host supplies all limits, filters and authority independently."""
    return [{"query": spelling} for spelling in aliases(query)]


def matches(query: str, text: str) -> bool:
    """Require a whole designation or literal text in the original passage."""
    forms, count, pattern = _selector(query)
    if type(text) is not str or len(text) > 262144:
        raise ValueError("invalid_archive_text")
    if count:
        pattern += rf"{_GAP}[|{_DASH}]{_GAP}{count}"
    if not forms:
        # ARC uses term OR for words. Keep literal free-text matches only.
        return bool(re.search(_BOUNDARY + pattern + _END, text, re.IGNORECASE))
    for hit in re.finditer(_BOUNDARY + pattern + _END, text):
        # Do not salvage the tail of a mixed number, split fraction, metric
        # marking or signed value. A pipe or newline ends the preceding field.
        start = hit.start()
        while start and text[start - 1].isspace() and text[start - 1] not in "\r\n":
            start -= 1
        if start and (text[start - 1].isnumeric() or text[start - 1] in "#/⁄±+×" + _DASHES):
            continue
        if re.search(r"\b[Mm]$", text[max(0, start - 2):start]) or _METRIC.match(text, hit.end()):
            continue
        return True
    return False
