"""Read paired, literal printing fields from OCR of the bottom strip of one card."""
import re

from . import ocr, printing_footer


_LANGUAGE = "|".join(ocr.LANGUAGES)
_LANGUAGE_END = re.compile(rf"(?P<language>{_LANGUAGE})(?![A-Z0-9])")
_MARKS = " •·.★☆*+~#%°,:-"
_CODE = re.compile(r"(?<![A-Z0-9])[A-Z0-9]{2,6}$")
_SPLIT_CODE = re.compile(r"(?<![A-Z0-9])([A-Z0-9]{1,3})\s+([A-Z0-9]{1,3})$")
_FRACTION = re.compile(rf"([0-9]{{1,4}}[a-z]?)\s*/\s*(?:[0-9]{{3,4}}|[0-9]{{2}}(?=\s*[{ocr.RARITIES}]\b))"
                       rf"\s*(?:[{ocr.RARITIES}])?", re.I)
_FRACTION_PREFIX = re.compile(rf"(?:{ocr._FRACTION_ROW.pattern})(?=\s+[A-Z0-9])", re.I)
_NUMBER = re.compile(rf"^(?:[{ocr.RARITIES}]\s*(\d{{3,4}}[a-z]?)|(\d{{1,4}}[a-z]?)\s+[{ocr.RARITIES}]|(\d{{3,4}}[a-z]?))$", re.I)


_SEPARATOR_GLYPHS = frozenset("AXE4*+S5")


def _standalone_merged_prefix(line, start):
    prefix = line[:start].strip()
    return not prefix or bool(_numbers(prefix))


def recover_separator_merged_code(word, codes, registry=None):
    """Recover a 3-letter set code when OCR merged a trailing separator as a 4th char."""
    if not codes or len(word) != 4:
        return None
    upper = word.upper()
    if upper[3] not in _SEPARATOR_GLYPHS:
        return None
    code_set = {c.upper() for c in codes}
    if upper in code_set or ocr.known_set_code(upper.lower(), registry):
        return None
    prefix = upper[:3]
    if prefix in code_set:
        return prefix.lower()
    if ocr.known_set_code(prefix.lower(), registry):
        return None
    matches = [c for c in code_set if len(c) == 3 and c.lower() in ocr._set_variants(prefix)[1:]]
    return matches[0].lower() if len(matches) == 1 else None


def normalize_footer_line(raw, codes, registry=None):
    """Normalize a known set/language line or recover a 4-char separator-merged set token."""
    code_set = {c.upper() for c in codes} if codes else set()
    upper = next(ocr._footer_lines([ocr._clean(raw).upper()]), "")
    if code_set:
        for language in _LANGUAGE_END.finditer(upper):
            before = upper[:language.start()].rstrip(_MARKS)
            if split := _SPLIT_CODE.search(before):
                if (_standalone_merged_prefix(upper, split.start())
                        and not any(ch in _MARKS.strip() for ch in upper[split.end():language.start()])
                        and not upper[language.end():].strip(_MARKS)):
                    if recovered := recover_separator_merged_code(split[0].replace(" ", ""), code_set, registry):
                        return upper[:split.start()] + recovered.upper() + " " + upper[language.start():]
    _, tail = ocr._collector_prefix(upper)
    offset = len(upper) - len(tail)
    match = ocr._SET_LINE.match(tail)
    if match and match[2] in ocr.LANGUAGES:
        if match[1] in code_set:
            return upper
        if (not any(ch in _MARKS.strip() for ch in tail[match.end(1):match.start(2)])
                and not tail[match.end(2):].strip(_MARKS)):
            if recovered := recover_separator_merged_code(match[1], code_set, registry):
                return upper[:offset + match.start(1)] + recovered.upper() + " " + upper[offset + match.start(2):]
        return raw
    return raw


def _has_footer_sep_or_standalone(line, start, end, lang_start, lang_end, code):
    sep = line[end:lang_start]
    has_glyph_sep = any(ch in _MARKS and ch not in " ." for ch in sep)
    standalone = _standalone_merged_prefix(line, start) and not line[lang_end:].strip(_MARKS)
    return has_glyph_sep or (standalone and (bool(sep) or len(code) >= 4 or any(ch.isdigit() for ch in code)))


def _code_at_language(line, codes, registry):
    """A language can be joined to its code or separated by a printed treatment mark."""
    code_set = {c.upper() for c in codes} if codes else set()
    for language in _LANGUAGE_END.finditer(line):
        before = line[:language.start()].rstrip(_MARKS)
        for pattern in (_CODE, _SPLIT_CODE):
            match = pattern.search(before)
            if match:
                code = match[0].replace(" ", "")
                in_candidates = code in code_set
                sep_or_standalone = _has_footer_sep_or_standalone(
                    line, match.start(), match.end(), language.start(), language.end(), code,
                )
                if in_candidates or (code.lower() in registry and sep_or_standalone):
                    yield match.start(), code.lower(), ocr.LANGUAGES[language["language"]]
                elif (_standalone_merged_prefix(line, match.start())
                        and not any(ch in _MARKS.strip() for ch in line[match.end():language.start()])
                        and not line[language.end():].strip(_MARKS)):
                    if recovered := recover_separator_merged_code(code, code_set, registry):
                        yield match.start(), recovered, ocr.LANGUAGES[language["language"]]


def _literal_number(token):
    return re.sub(r"^0+(?=\d)", "", token.lower())


def _numbers(line):
    if fraction := _FRACTION.fullmatch(line.strip(" \t.,")):
        return {_literal_number(fraction[1])}
    match = _NUMBER.fullmatch(line.strip(" \t.,"))
    if match:
        rarity_num = match[1] or match[2]
        if rarity_num is not None:
            return {_literal_number(rarity_num)}
        bare = match[3]
        if bare is not None and not ocr._PRINT_YEAR.fullmatch(bare):
            return {_literal_number(bare)}
    return set()


def clipped_totals(lines):
    """Set sizes that a partial fraction cannot corroborate as collector numbers."""
    # OCR sometimes joins the fraction row and the set/language row. Keep the
    # fraction even if the numerator is damaged and only the slash survives.
    rows = []
    for line in ocr._footer_lines(lines):
        if not ocr._FRACTION_ROW.fullmatch(line) and (prefix := _FRACTION_PREFIX.match(line)):
            line = prefix[0]
        rows.append(line)
    return {total for total, matching in ocr.fraction_rows(rows).items()
            if not any((whole := _FRACTION.fullmatch(row.rstrip(".,"))) and _literal_number(whole[1]) == total
                       for row in matching)}


def _observations(lines, codes, registry, *, max_gap=2):
    rows = list(ocr._footer_lines(ocr._clean(line).upper() for line in lines))
    fields, numbers, marked_numbers = [], [], set()
    for index, line in enumerate(rows):
        labels = list(_code_at_language(line, codes, registry))
        if labels:
            fields.extend((index, code, language) for _, code, language in labels)
            # Only the text before the printed set can be the number in a joined row.
            line = line[:min(start for start, _, _ in labels)]
        values = _numbers(line)
        numbers.extend((index, number) for number in values)
        if not line.strip().isdecimal():
            marked_numbers.update(values)
    pairs = {(code, language, number) for i, code, language in fields for j, number in numbers
             if abs(i - j) <= max_gap}
    # A lone numeral on another crop could be the year or power. It only
    # disputes a pair when it has a rarity, a fraction or a nearby set line.
    marked_numbers.update(pair[2] for pair in pairs)
    return pairs, {(code, lang) for _, code, lang in fields}, marked_numbers, clipped_totals(rows)


def parse_views(views, paper, registry, *, native=None):
    """An individual strip must establish the pair. Other strips can dispute it."""
    codes = printing_footer._codes(paper.values(), registry)
    pairs, labels, numbers, totals = set(), set(), set(), set()
    for lines in views:
        observed, languages, numerals, denominators = _observations(lines, codes, registry)
        pairs.update(observed)
        labels.update(languages)
        numbers.update(numerals)
        totals.update(denominators)
    if native:
        # The caller verified adjacent collector rows in the original OCR of
        # this exposure. A partial rival in a localized strip must still veto it.
        label = native["set"], native["language"]
        labels.add(label)
        numbers.add(native["number"])
        pairs.add((*label, native["number"]))
    if not pairs:
        return {}
    if len(labels) > 1 or len(numbers) > 1 or numbers & totals:
        return {"conflict": True}
    (code, language, number), = pairs
    return {"set": code, "number": number, "language": language}


def parse(lines, paper, registry):
    return parse_views([lines], paper, registry)
