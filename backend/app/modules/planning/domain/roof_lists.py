"""Rodzaje dachu zapisane pod nagłówkiem o dachu (``descriptive/7``).

Słownik leksykonu czyta rodzaj dachu tylko tuż po słowie „dach” (``dachy płaskie``). Tu czytany jest zapis
``geometria dachu: a) płaski, b) dwuspadowy …``, ``forma dachu: - płaski`` albo ``geometria dachów: płaskie``
oraz dalsze przymiotniki pozycji takiej listy (``dachy płaskie, jednospadowe``). Tak samo czytane są dalsze
przymiotniki po czasowniku dopuszczającym (``dopuszcza się dachy płaskie, jednospadowe``), także bez nagłówka.

Reguła jest celowo wąska — brak wartości jest lepszy niż cudza:

- nagłówek mówi o dachu albo jego kształcie (nie o kolorze, pokryciu, lukarnach, elewacji);
- pozycja zaczyna się od rodzaju dachu (ewentualnie po adresacie ``dla …:`` i słowie „dach”), a po
  przymiotnikach nie stoi inny rzeczownik;
- lista kończy się na pierwszej pozycji innej treści, przy innym rodzaju znacznika albo przy przerwanej
  kolejności liter i numerów;
- pozycja z przeczeniem (zakaz, wyłączenie, wyjątek) — własnym, nagłówka albo pozycji nadrzędnej — nie daje nic.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final, Literal

from app.modules.planning.domain.quantity_engine import split_clauses
from app.modules.planning.domain.quantity_lexicon import ROOF_TYPES, roof_type_for


@dataclass(frozen=True)
class ListedRoof:
    """Rodzaj dachu z pozycji pod nagłówkiem.

    ``value_start``/``value_end`` — cały ciąg przymiotników pozycji (do przypisania stref), ``quote_start`` —
    początek dosłownego cytatu (nagłówek albo pozycja), żeby było widać adresata wartości.
    """

    canonical: str
    start: int
    end: int
    value_start: int
    value_end: int
    quote_start: int


# Stopka i nagłówek strony między nagłówkiem a pozycjami (zamieniane na spacje, więc pozycje znaków zostają).
_PAGE_NOISE: Final[re.Pattern[str]] = re.compile(
    r"^[ \t]*(?:Dziennik Urzędowy[^\n]*|[–—-][ \t]*\d+[ \t]*[–—-]|Strona[ \t]+\d+[^\n]*|Poz\.[ \t]*\d+"
    r"|Id:[ \t]*[\w-]+[^\n]*|\d{1,3})[ \t]*$",
    re.MULTILINE,
)
_MENTION: Final[re.Pattern[str]] = re.compile(
    r"\b(?:dach(?:y|u|ów|om|ami|em|ach)?\b|połaci\w*\s+dachow\w+)", re.IGNORECASE
)
_LEAD_DELIMITER: Final[re.Pattern[str]] = re.compile(r"[;:.,)•᠆–—§]|(?<!\S)[-\xad](?=\s)")
# Słowa, które mogą stać przed „dach” w nagłówku o kształcie dachu; każde inne („kolor”, „pokrycie”) go wyklucza.
_HEAD_WORDS: Final[re.Pattern[str]] = re.compile(
    r"\s*(?:(?:dla|na|w)\s+(?:teren\w*|budynk\w*)\s+[\w./ -]{0,40}?\s+)?"
    r"(?:(?:geometri\w*|form\w*|ukształtowan\w*|kształt\w*|układ\w*|rodzaj\w*|typ\w*|zasad\w*|w|zakresie|ustala"
    r"|określa|się|nakaz\w*|należy|obowiązuj\w*|następując\w*|i|oraz|połaci\w*)(?:\s+|$))*",
    re.IGNORECASE,
)
_HEAD_TAIL: Final[re.Pattern[str]] = re.compile(
    r"(?P<trail>(?:\s+[^\s:;.–—]+){0,8}?)\s*(?::|(?<=\s)[–—-](?=\s))"
)
_FOREIGN_SUBJECT: Final[re.Pattern[str]] = re.compile(
    r"kolor|pokry|materiał|lukarn|elewac|okien|okna|świetlik|facjat|zieleń", re.IGNORECASE
)
_NEGATION: Final[re.Pattern[str]] = re.compile(
    r"zakaz|zabrani|wyklucz|wyłącz|wyjąt|niedopuszcz|niedozwol|nie\s+(?:dopuszcza|może|mogą|dotyczy|stosuje|należy)"
    r"|inn\w+\s+niż",
    re.IGNORECASE,
)
_MARKER: Final[re.Pattern[str]] = re.compile(
    r"(?:(?P<letter>[a-z])\)|(?P<number>\d{1,2})(?:\)|\.(?!\d))|(?P<dash>[-–—•᠆\xad]))[ \t\n]*"
)

_STEMS: Final[str] = "|".join(re.escape(stem) for stem, _ in ROOF_TYPES)
_ADJECTIVE: Final[str] = rf"(?:{_STEMS})(?:ymi|imi|ych|ich|iego|ego|iemu|emu|iej|ej|ym|im|ie|y|i|e|a|ą)\b"
# Skrócony człon: ``dwu- lub wielospadowe``, ``jedno -, dwu- lub wielospadowe``.
_ELIDED: Final[str] = r"(?:dwu|jedno|wielo)[ \t]*[-‐]"
_MEMBER: Final[re.Pattern[str]] = re.compile(rf"(?:(?P<full>{_ADJECTIVE})|(?P<elided>{_ELIDED}))", re.IGNORECASE)
_JOIN: Final[re.Pattern[str]] = re.compile(r"\s*(?:,\s*)?(?:(?P<or>i\s*/\s*lub|\blub\b|\balbo\b)|\boraz\b|\bi\b|/|,)?\s*", re.IGNORECASE)
# Adresat pozycji przed rodzajem dachu oraz nazwa ogólnej grupy (``spadzistych: dwuspadowych``).
_ADDRESSEE: Final[re.Pattern[str]] = re.compile(
    r"(?:(?:(?:dla|w\s+przypadku|na|w|budynk\w*|garaż\w*|obiekt\w*)\b(?:[^:;.–—]|\.(?=\S)){0,100}?"
    r"|\d*[A-ZĄĆĘŁŃÓŚŹŻ][\w./-]{0,12}|spadzist\w*|strom\w*)\s*(?::|(?<=\s)[–—-](?=\s)))\s*"
)
_ROOF_NOUN: Final[re.Pattern[str]] = re.compile(r"dach(?:y|ów|em|u)?\b\s*", re.IGNORECASE)
# Co może stać po przymiotnikach: koniec, znak interpunkcyjny, określenie kąta lub układu, następna pozycja.
_AFTER_VALUE: Final[re.Pattern[str]] = re.compile(
    r"[ \t]*(?:$|[,;.(]|\n\s*(?:$|[-–—•᠆\xad§]|[a-z]\)|\d+[).])"
    r"|\s*(?:o\s+(?:\w+\s+)?(?:kąt|kąc|nachyleni|pochyleni|spad|symetr)|dla\b|przy\b|kryt\w*"
    r"|w\s+(?:przypadku|układzie|formie)|z\s+(?:dopuszczeniem|zastrzeżeniem|kalenic)|dach))",
    re.IGNORECASE,
)
_ITEM_STARTS: Final[dict[str, str]] = {
    "letter": r"[a-z]\)",
    "number": r"\d{1,2}[).]",
    "dash": r"[-–—•᠆\xad]",
}
# Czasownik dopuszczający tuż przed „dach”: dalsze przymiotniki należą do tego samego dopuszczenia.
_PERMITTED_NOUN: Final[re.Pattern[str]] = re.compile(
    r"(?<!nie )(?<!nie\n)\b(?:dopuszcza(?:ją)?|nakazuje|ustala|obowiązuj(?:e|ą)|zezwala)(?:\s+się)?"
    r"(?:\s+(?:również|także))?(?:\s+(?:stosowani\w+|realizacj\w+))?\s*:?\s*(?=dach)",
    re.IGNORECASE,
)
_GAP_MAX: Final[int] = 300
_QUOTE_MAX: Final[int] = 220


def _members(text: str, position: int) -> tuple[list[tuple[str, int, int]], int] | None:
    """Ciąg przymiotników od ``position``: ``([(rodzaj, początek, koniec)], koniec)``."""
    found: list[tuple[str, int, int, bool]] = []  # rodzaj, początek, koniec, połączony „lub” z następnym
    end = position
    cursor = position
    while (match := _MEMBER.match(text, cursor)) is not None:
        word = match.group(0)
        if match["elided"]:
            kind = roof_type_for(re.split(r"[\s‐-]", word)[0] + "spadow")
        else:
            kind = roof_type_for(word)
        join = _JOIN.match(text, match.end())
        assert join is not None  # wzorzec dopuszcza pusty łącznik
        alternative = bool(join["or"]) or (bool(match["elided"]) and not join.group(0).strip())
        found.append((kind, match.start(), match.end(), alternative))
        end, cursor = match.end(), join.end()
        if cursor == match.end():
            break
    # Skrócony człon bez dopełnienia (``dwu -`` i koniec) nie jest rodzajem dachu.
    if not found or text[found[-1][2] - 1] in "-‐":
        return None
    groups: list[tuple[str, int, int]] = []
    index = 0
    while index < len(found):
        kind, start, stop, alternative = found[index]
        if alternative and index + 1 < len(found):
            following = found[index + 1]
            pair = {kind, following[0]}
            joined = "dwuspadowy_lub_wielospadowy" if pair == {"dwuspadowy", "wielospadowy"} else f"{kind}_lub_{following[0]}"
            # ``płaskie lub dwu- wielospadowe``: najpierw para skrócona, „płaski” zostaje osobno.
            elided_next = following[3] and text[following[2] - 1] in "-‐"
            if not elided_next:
                groups.append((joined, start, following[2]))
                index += 2
                continue
        groups.append((kind, start, stop))
        index += 1
    return groups, end


def _headings(text: str) -> list[tuple[int, int]]:
    """Nagłówki o kształcie dachu: ``(początek, koniec razem z dwukropkiem albo myślnikiem)``."""
    headings: list[tuple[int, int]] = []
    for mention in _MENTION.finditer(text):
        tail = _HEAD_TAIL.match(text, mention.end())
        if tail is None or _FOREIGN_SUBJECT.search(tail["trail"]):
            continue
        window_start = max(0, mention.start() - 120)
        delimiters = list(_LEAD_DELIMITER.finditer(text, window_start, mention.start()))
        start = delimiters[-1].end() if delimiters else window_start
        if _HEAD_WORDS.fullmatch(text[start : mention.start()]) is None:
            continue
        start += len(text[start : mention.start()]) - len(text[start : mention.start()].lstrip())
        headings.append((start, tail.end()))
    return headings


def _negated_context(text: str, heading_start: int, heading_end: int) -> bool:
    """Przeczenie w zdaniu nagłówka albo w pozycji nadrzędnej (``zakazuje się: … dachów: a) płaskich``)."""
    before = text[max(0, heading_start - 200) : heading_start]
    sentence = re.split(r";|\.(?=\s)", before)[-1]
    if _NEGATION.search(sentence + text[heading_start:heading_end]):
        return True
    clauses = split_clauses(text)
    clause = next((c for c in reversed(clauses) if c.marker_start <= heading_start), clauses[0])
    parent = clause.parent
    while parent is not None:
        ancestor = clauses[parent]
        head = text[ancestor.start : ancestor.end].rstrip()
        if head.endswith(":") and _NEGATION.search(head):
            return True
        parent = ancestor.parent
    return False


def _next_item(text: str, position: int, kind: str, expected: str | None) -> re.Match[str] | None:
    """Znacznik następnej pozycji tej samej listy, o ile przed nim lista się nie skończyła."""
    wanted = re.escape(expected) + r"[).]" if expected is not None else _ITEM_STARTS["dash"] + r"(?=\s)"
    found = re.compile(rf"(?:\n\s*|[;,.]\s+)(?={wanted})").search(text, position, position + _GAP_MAX)
    if found is None:
        return None
    gap = text[position : found.start()]
    # Inny poziom listy albo nowy paragraf przed znacznikiem kończy listę.
    other = [pattern for name, pattern in _ITEM_STARTS.items() if name != kind and name != "dash"]
    boundary = rf"§|(?:\n\s*|[;,.]\s+)(?:{'|'.join(other)})\s"
    if kind == "number":
        boundary = r"§|\n\s*\d+\.\s"
    if re.search(boundary, gap):
        return None
    return _MARKER.match(text, found.end())


def _item(text: str, position: int) -> tuple[list[tuple[str, int, int]] | None, int, bool]:
    """Pozycja od ``position``: ``(rodzaje dachu, koniec, czy lista może iść dalej)``."""
    addressee = _ADDRESSEE.match(text, position)
    if addressee is not None and not _FOREIGN_SUBJECT.search(addressee.group(0)):
        position = addressee.end()
    noun = _ROOF_NOUN.match(text, position)
    if noun is not None:
        position = noun.end()
    read = _members(text, position)
    if read is None:
        # ``dachy łukowe``: rodzaj spoza słownika, ale nadal pozycja tej listy.
        return None, position, noun is not None
    groups, end = read
    if _AFTER_VALUE.match(text, end) is None:
        return None, end, False
    return groups, end, True


def find_listed_roofs(text: str) -> list[ListedRoof]:
    """Rodzaje dachu z wartości i pozycji stojących pod nagłówkami o dachu."""
    text = _PAGE_NOISE.sub(lambda match: " " * len(match.group(0)), text)
    found: dict[tuple[int, int], ListedRoof] = {}
    for heading_start, heading_end in _headings(text):
        if _negated_context(text, heading_start, heading_end):
            continue
        position = heading_end + len(text[heading_end:]) - len(text[heading_end:].lstrip())
        marker = _MARKER.match(text, position)
        kind: str | None = None
        expected: str | None = None
        if marker is not None:
            kind = marker.lastgroup
            if kind == "letter" and marker["letter"] != "a":
                continue
            if kind == "number" and marker["number"] != "1":
                continue
        item_start = position
        while True:
            content = marker.end() if marker is not None else position
            groups, end, goes_on = _item(text, content)
            following: re.Match[str] | None = None
            if marker is not None and goes_on:
                if kind == "letter":
                    expected = chr(ord(marker["letter"]) + 1)
                elif kind == "number":
                    expected = str(int(marker["number"]) + 1)
                following = _next_item(text, end, kind or "", expected)
            limit = following.start() if following is not None else end + _GAP_MAX
            stop = re.compile(r";|\.\s|\n\s*(?:[-–—•᠆\xad§]|[a-z]\)|\d+[).])").search(text, end, limit)
            item_text = text[item_start : stop.start() if stop is not None else min(limit, len(text))]
            if groups and not _NEGATION.search(item_text):
                value_start, value_end = groups[0][1], groups[-1][2]
                quote_start = heading_start if value_end - heading_start <= _QUOTE_MAX else item_start
                for canonical, start, stop_at in groups:
                    found.setdefault(
                        (start, stop_at),
                        ListedRoof(canonical, start, stop_at, value_start, value_end, quote_start),
                    )
            if marker is None and goes_on and groups:
                # Wartość w wierszu nagłówka: ``płaskie; jedno-, dwu- lub wielospadowe``.
                follow = re.compile(r"(?:[^;.\n§]|\.(?=\S)){0,120}?;\s*").match(text, end)
                if follow is not None and _MEMBER.match(text, follow.end()) is not None:
                    position = item_start = follow.end()
                    continue
            if following is None:
                break
            marker, item_start = following, following.start()
    for roof in _permitted_runs(text):
        found.setdefault((roof.start, roof.end), roof)
    return sorted(found.values(), key=lambda roof: roof.start)


def _permitted_runs(text: str) -> list[ListedRoof]:
    """Przymiotniki po ``dopuszcza się dachy …``; każde przeczenie przy takim zapisie pomija cały ciąg."""
    roofs: list[ListedRoof] = []
    for verb in _PERMITTED_NOUN.finditer(text):
        noun = _ROOF_NOUN.match(text, verb.end())
        read = _members(text, noun.end()) if noun is not None else None
        if noun is None or read is None:
            continue
        groups, end = read
        if (
            _AFTER_VALUE.match(text, end) is None
            or _PREDICATE.match(text, end) is not None
            or _negated_context(text, verb.start(), noun.start())
            or roof_polarity(text, noun.start(), groups[0][2]) != "allowed"
        ):
            continue
        value_start, value_end = groups[0][1], groups[-1][2]
        quote_start = verb.start() if value_end - verb.start() <= _QUOTE_MAX else noun.start()
        roofs.extend(
            ListedRoof(canonical, start, stop, value_start, value_end, quote_start)
            for canonical, start, stop in groups
        )
    return roofs


# --- przeczenie przy zapisie „dach + przymiotnik” ---------------------------------------
# Zakaz sięga tylko własnego członu zdania (przecinek, średnik, kropka i znacznik listy go kończą) albo pozycji pod
# nagłówkiem z dwukropkiem. W razie wątpliwości rodzaj dachu jest pomijany: zakazany nie może wyjść jako dozwolony.

RoofPolarity = Literal["allowed", "exception", "excluded"]

_EXCEPTION: Final[str] = r"(?:z|za)\s+(?:wyłączeniem|wyjątkiem)|wyłączając|inn\w+\s+(?:\w+\s+)?niż"
_PROHIBITING: Final[str] = (
    r"zakaz\w*|zabrani\w*|wyklucz\w*|eliminuje\w*|niedopuszcz\w*|niedozwol\w*"
    r"|nie\s+(?:dopuszcza|zezwala|stosuje|przewiduje|może|mogą|należy)\w*"
)
_PROHIBITING_RE: Final[re.Pattern[str]] = re.compile(_PROHIBITING, re.IGNORECASE)
_EXCEPTION_RE: Final[re.Pattern[str]] = re.compile(_EXCEPTION, re.IGNORECASE)
_PERMITTING: Final[re.Pattern[str]] = re.compile(
    r"(?<!nie )\b(?:dopuszcza\w*|dopuszczeni\w*|nakaz\w*|ustala\w*|obowiązuj\w*|zezwala\w*)", re.IGNORECASE
)
# Czego dotyczy zakaz, gdy nie samego dachu: ``zakaz lokalizacji reklam na budynkach z dachami płaskimi``.
_OTHER_OBJECT: Final[re.Pattern[str]] = re.compile(
    r"reklam|urządze|anten|maszt|lukarn|okien|okna|świetlik|blach|pokry[ćc]|materiał|kolor|instalacj|paneli|kolektor"
    r"|ogrodze|klimatyzat|dachówk|attyk|nośnik|szyld",
    re.IGNORECASE,
)
# Przyimek tuż przed dachem: dach jest miejscem, nie przedmiotem zakazu (``na dachach płaskich``).
_PLACE: Final[re.Pattern[str]] = re.compile(r"\b(?:na|nad|przy|dla|od|w(?=\s+dach(?:ach|u)\b))\s*$", re.IGNORECASE)
_BREAK: Final[re.Pattern[str]] = re.compile(
    r"[,;]|(?<!\bust)(?<!\bpkt)(?<!\blit)(?<!\bnr)(?<!\btj)(?<!\bnp)\.(?=\s)|§|\n\s*(?=[-–—•᠆\xad]|[a-z]\)|\d+[).])"
)
# Człon między przecinkami, przez który zakaz przechodzi do dalszego dopełniacza.
_SKIPPABLE: Final[re.Pattern[str]] = re.compile(
    r"\s*(?:(?:i|oraz|lub|albo|a\s+także)?\s*|\w+(?:ych|ich)\s*|(?:z\s+zastrzeżeniem|w\s+szczególności|w\s+tym)\b.*)",
    re.IGNORECASE | re.DOTALL,
)
_JOINED_OBJECT: Final[re.Pattern[str]] = re.compile(r"\b(?:i|oraz|lub|albo)\s*$", re.IGNORECASE)
_LIFTED: Final[re.Pattern[str]] = re.compile(r"\bnie\s+(?:dotyczy|obejmuje)\b", re.IGNORECASE)
_NOT_INTRODUCED: Final[re.Pattern[str]] = re.compile(r"\bnie\s+(?:ustala|wprowadza|obowiązuje)\w*(?:\s+się)?\s*$", re.IGNORECASE)
_OBLIQUE_NOUN: Final[re.Pattern[str]] = re.compile(r"dach(?:ów|u|em|ami|om)\b", re.IGNORECASE)
# Przy rzeczowniku w mianowniku albo bierniku (``dachy płaskie``) zakaz musi stać bezpośrednio przed nim.
_DIRECT_BRIDGE: Final[re.Pattern[str]] = re.compile(
    r"(?:\s|[:–—-]|się|stosowa\w+|realiz\w+|lokaliz\w+|budowy|wprowadza\w+|w\s+(?:formie|postaci))*", re.IGNORECASE
)
_PREDICATE: Final[re.Pattern[str]] = re.compile(
    r"\s*(?:(?:są|jest|zostają|pozostają)\s+)?(?:zakazan\w+|zabronion\w+|niedopuszcz\w+|niedozwolon\w+|wykluczon\w+"
    r"|wyklucza\s+się|nie\s+(?:są\s+|jest\s+)?(?:dopuszcz\w+|dozwolon\w+))",
    re.IGNORECASE,
)
_LATER_EXCEPTION: Final[re.Pattern[str]] = re.compile(
    r"[^;.§]{0,80}?\b(?:(?:z|za)\s+(?:wyłączeniem|wyjątkiem)|nie\s+dotyczy)\b(?![^;.§]{0,40}\bdach)", re.IGNORECASE
)


def _governed(before: str, noun: str) -> RoofPolarity:
    """Czy tekst przed rzeczownikiem „dach” (w obrębie zdania) go zakazuje albo wyłącza."""
    breaks = list(_BREAK.finditer(before))
    low = breaks[-1].end() if breaks else 0
    oblique = _OBLIQUE_NOUN.match(noun) is not None
    index = len(breaks) - 1
    # Przecinek nie przerywa wyliczenia dopełniaczy (``zakaz dachów A, dachów B``).
    high = len(before)
    while oblique and index >= 0 and breaks[index].group(0) == ",":
        segment = before[low:high]
        if _PROHIBITING_RE.search(segment) or not _SKIPPABLE.fullmatch(segment):
            break
        high = breaks[index].start()
        low = breaks[index - 1].end() if index > 0 else 0
        index -= 1
    clause = before[low:]
    if _PLACE.search(clause):
        return "allowed"
    exception = None
    for exception in _EXCEPTION_RE.finditer(clause):
        pass
    if exception is not None and not clause[exception.end() :].strip():
        # Wyjątek od zakazu („zakaz … innych niż dachy płaskie”) to zezwolenie; bez zakazu — wyłączenie.
        outer = _PROHIBITING_RE.search(before[: low + exception.start()].rsplit(";", 1)[-1])
        return "exception" if outer is not None else "excluded"
    negation = None
    for negation in _PROHIBITING_RE.finditer(clause):
        pass
    if negation is None or _NOT_INTRODUCED.search(clause[: negation.start()]):
        return "allowed"
    bridge = clause[negation.end() :]
    if _PERMITTING.search(bridge) or _LIFTED.search(bridge):
        return "allowed"
    # ``zakaz stosowania blachy i dachów płaskich``: dach jest drugim przedmiotem tego samego zakazu.
    if _OTHER_OBJECT.search(bridge) and not (oblique and _JOINED_OBJECT.search(bridge)):
        return "allowed"
    accusative = negation.group(0).lower().startswith(("wyklucz", "eliminuje"))
    if oblique or accusative or _DIRECT_BRIDGE.fullmatch(bridge):
        return "excluded"
    return "allowed"


def roof_polarity(text: str, start: int, end: int) -> RoofPolarity:
    """Czy zapis „dach + przymiotnik” w ``[start, end)`` dopuszcza ten rodzaj dachu.

    ``exception`` — zakaz z wyjątkiem (rodzaj dachu bywa dozwolony, do weryfikacji); ``excluded`` — zakazany.
    """
    before = text[max(0, start - 300) : start]
    noun = text[start:end]
    verdict = _governed(before, noun)
    if verdict == "allowed":
        if _PREDICATE.match(text, end):
            verdict = "excluded"
        else:
            clauses = split_clauses(text)
            clause = next((c for c in reversed(clauses) if c.marker_start <= start), clauses[0])
            own = text[clause.start : start]
            heads = []
            parent = clause.parent
            while parent is not None:
                heads.append(clauses[parent])
                parent = clauses[parent].parent
            if not heads and clauses[0].rank == -1 and clause.rank >= 0:
                heads.append(clauses[0])
            for ancestor in heads:
                head = text[ancestor.start : ancestor.end].rstrip()
                if head.endswith(":") and _governed(f"{head} {own.lstrip()}".replace("\n", " "), noun) != "allowed":
                    verdict = "excluded"
                    break
    if verdict == "excluded" and _LATER_EXCEPTION.match(text, end):
        return "exception"
    return verdict


# --- przeczenie przy kącie dachu ----------------------------------------------------------
# ``zakaz dachów płaskich o kącie do 12°`` nie dopuszcza kąta 12°. Zakaz z kąta nie tworzy przeciwnej granicy
# (``poniżej 30°`` nie daje minimum) — wartość po prostu nie powstaje.

# ``nie może / nie mogą / nie należy`` z porównaniem to zwykła granica (``nie może przekraczać 45°``), nie zakaz.
_ANGLE_LIMIT: Final[re.Pattern[str]] = re.compile(r"przekr\w+|przewyższ\w+|większ\w+|mniejsz\w+|wyższ\w+|niższ\w+", re.IGNORECASE)
_SOFT_NEGATION: Final[re.Pattern[str]] = re.compile(r"nie\s+(?:może|mogą|należy)", re.IGNORECASE)
_ANGLE_PERMITTING: Final[re.Pattern[str]] = re.compile(r"(?<!nie )\b(?:należy|wymaga\w*|dopuszczaln\w*)", re.IGNORECASE)
_ROOF_WORD: Final[re.Pattern[str]] = re.compile(r"\b(?:dach|połac)\w*", re.IGNORECASE)
_ANGLE_BREAK: Final[re.Pattern[str]] = re.compile(
    r";|§|(?<!\bmin)(?<!\bmax)(?<!\bmaks)(?<!\bok)(?<!\bust)(?<!\bpkt)(?<!\blit)(?<!\bnr)(?<!\btj)(?<!\bnp)\.(?=\s)"
    r"|\n\s*(?=[-–—•᠆\xad]\s|[a-z]\)|\d+[).])"
    # Przecinek nie przerywa dopowiedzenia o kącie (``, o kącie do 12°``) ani wyliczenia dachów w dopełniaczu.
    rf"|,(?!\d)(?!\s*(?:(?:o|których)\s+(?:\w+\s+){{0,2}}?(?:kąt|kąc|nachyleni|pochyleni|spad)"
    rf"|(?:(?:i|oraz|lub|albo)\s+)?(?:dachów\b|(?:{_STEMS})\w*(?:ych|ich)\b)))",
    re.IGNORECASE,
)
_ANGLE_PREDICATE: Final[re.Pattern[str]] = re.compile(r"\s*\)?" + _PREDICATE.pattern, re.IGNORECASE)


def _angle_governed(before: str) -> RoofPolarity:
    """Czy tekst przed wartością kąta (w obrębie zdania) zakazuje dachu o tym kącie."""
    breaks = list(_ANGLE_BREAK.finditer(before))
    clause = before[breaks[-1].end() :] if breaks else before
    negation = None
    for negation in _PROHIBITING_RE.finditer(clause):
        pass
    if negation is None or _NOT_INTRODUCED.search(clause[: negation.start()]):
        return "allowed"
    bridge = clause[negation.end() :]
    if _PERMITTING.search(bridge) or _ANGLE_PERMITTING.search(bridge) or _LIFTED.search(bridge):
        return "allowed"
    if _SOFT_NEGATION.match(negation.group(0)) and _ANGLE_LIMIT.search(bridge):
        return "allowed"
    roof = None
    for roof in _ROOF_WORD.finditer(bridge):
        pass
    # ``zakaz lukarn w dachach o kącie …``: dach jest miejscem, nie przedmiotem zakazu.
    if roof is not None and _PLACE.search(bridge[: roof.start()]):
        return "allowed"
    subject = bridge[: roof.start()] if roof is not None else bridge
    if _OTHER_OBJECT.search(subject) and not (roof is not None and _JOINED_OBJECT.search(subject)):
        return "allowed"
    return "exception" if _EXCEPTION_RE.search(clause) else "excluded"


def roof_angle_polarity(text: str, start: int, end: int) -> RoofPolarity:
    """Czy zapis kąta dachu w ``[start, end)`` opisuje dach dopuszczony.

    ``exception`` — zakaz z wyjątkiem (wartość do weryfikacji); ``excluded`` — kąt dachu zakazanego.
    """
    verdict = _angle_governed(text[max(0, start - 300) : start])
    if verdict == "allowed":
        if _ANGLE_PREDICATE.match(text, end):
            # ``reklamy na dachach o kącie do 12° są zakazane`` — orzeczenie nie dotyczy dachu.
            before = text[max(0, start - 300) : start]
            breaks = list(_ANGLE_BREAK.finditer(before))
            own = before[breaks[-1].end() :] if breaks else before
            roof = _ROOF_WORD.search(own)
            if not _OTHER_OBJECT.search(own) and not (roof is not None and _PLACE.search(own[: roof.start()])):
                verdict = "excluded"
        else:
            clauses = split_clauses(text)
            clause = next((c for c in reversed(clauses) if c.marker_start <= start), clauses[0])
            own = text[clause.start : start]
            heads = []
            parent = clause.parent
            while parent is not None:
                heads.append(clauses[parent])
                parent = clauses[parent].parent
            if not heads and clauses[0].rank == -1 and clause.rank >= 0:
                heads.append(clauses[0])
            for ancestor in heads:
                head = text[ancestor.start : ancestor.end].rstrip()
                if not head.endswith(":"):
                    continue
                verdict = _angle_governed(f"{head} {own.lstrip()}".replace("\n", " "))
                if verdict != "allowed":
                    break
    if verdict == "excluded" and _LATER_EXCEPTION.match(text, end):
        return "exception"
    return verdict
