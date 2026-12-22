"""Language-aware text primitives for English and Chinese."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass

CJK = re.compile(r"[\u4e00-\u9fff]")
_ABBREVIATIONS = re.compile(
    r"(?:\b(?:Dr|Mr|Mrs|Ms|Prof|Inc|Ltd|Co|vs|etc|approx|Sr|Jr|St|No|B\.Sc|M\.Sc|Ph\.D)"
    r"|\b(?:e\.g|i\.e)|\b[A-Z])\.$"
)
# A citation such as [[tidewatch.1]] belongs to the sentence it follows.
_STOP = re.compile(r"(?:[.!?]+(?=\s|$|\[\[)|[。！？]+)(?:\s*\[\[[^\]\n]*\]\])*")
_WORD = re.compile(r"[A-Za-z][A-Za-z'’\-]*|\d+|[\u4e00-\u9fff]+")

STOPWORDS = frozenset(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "been",
        "being",
        "使用",
        "熟练",
        "熟悉",
        "具备",
        "经验",
        "but",
        "by",
        "can",
        "could",
        "did",
        "do",
        "does",
        "for",
        "from",
        "had",
        "has",
        "have",
        "having",
        "he",
        "her",
        "his",
        "i",
        "if",
        "in",
        "into",
        "is",
        "it",
        "its",
        "me",
        "more",
        "most",
        "my",
        "of",
        "on",
        "or",
        "our",
        "she",
        "so",
        "some",
        "such",
        "than",
        "that",
        "the",
        "their",
        "them",
        "then",
        "there",
        "these",
        "they",
        "this",
        "those",
        "to",
        "too",
        "was",
        "we",
        "were",
        "what",
        "when",
        "where",
        "which",
        "while",
        "who",
        "will",
        "with",
        "would",
        "you",
        "your",
        "also",
        "very",
        "just",
        "both",
        "each",
        "other",
        "about",
        "over",
        "under",
        "after",
        "before",
        "during",
        "through",
        "across",
        "role",
        "team",
        "work",
        "working",
        "experience",
        "using",
        "used",
        "use",
        "strong",
        "ability",
        "good",
        "excellent",
        "years",
        "year",
        "plus",
        "including",
        "knowledge",
        "solid",
        "proven",
        "hands-on",
        "familiarity",
        "understanding",
        "required",
        "preferred",
        "skills",
        "的",
        "了",
        "和",
        "与",
        "及",
        "或",
        "在",
        "是",
        "有",
        "为",
        "等",
        "并",
        "对",
        "以",
        "从",
        "将",
        "于",
        "中",
        "能",
        "能够",
        "具有",
        "具备",
        "熟悉",
        "了解",
        "掌握",
        "相关",
        "经验",
        "优先",
        "负责",
        "进行",
        "工作",
        "良好",
        "以上",
        "能力",
    ]
)
_IRREGULAR = {
    "built": "build",
    "led": "lead",
    "wrote": "write",
    "written": "write",
    "ran": "run",
    "taught": "teach",
    "grew": "grow",
    "grown": "grow",
    "made": "make",
    "kept": "keep",
    "held": "hold",
    "brought": "bring",
    "chose": "choose",
    "found": "find",
    "data": "data",
    "analyses": "analysis",
    "analysis": "analysis",
}


@dataclass(frozen=True)
class Span:
    start: int
    end: int
    text: str


def is_chinese(text: str) -> bool:
    """True when Chinese characters carry most of the text."""
    cjk = len(CJK.findall(text))
    latin = len(re.findall(r"[A-Za-z]+", text))
    return cjk > latin


def sentences(text: str) -> list[Span]:
    """Split into sentences, keeping offsets into the original string."""
    spans: list[Span] = []
    for line in re.finditer(r"[^\n]+", text):
        begin = line.start()
        body = line.group(0)
        start = 0
        for stop in _STOP.finditer(body):
            piece = body[start : stop.end()]
            if stop.group(0) == "." and _ABBREVIATIONS.search(piece):
                continue
            spans.extend(_trimmed(piece, begin + start))
            start = stop.end()
        spans.extend(_trimmed(body[start:], begin + start))
    return spans


def _trimmed(piece: str, offset: int) -> Iterator[Span]:
    stripped = piece.strip()
    if stripped:
        start = offset + piece.index(stripped)
        yield Span(start, start + len(stripped), stripped)


def paragraphs(text: str) -> list[str]:
    return [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]


def stem(word: str) -> str:
    """A small, predictable stemmer: enough to join 'reduced' with 'reducing'."""
    word = word.lower().replace("’", "'").removesuffix("'s")
    if word in _IRREGULAR:
        return _IRREGULAR[word]
    for suffix, replacement in (("ies", "y"), ("ing", ""), ("ed", ""), ("es", ""), ("s", "")):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3 and not word.endswith("ss"):
            word = word[: -len(suffix)] + replacement
            break
    if len(word) > 3 and word[-1] == word[-2] and word[-1] not in "ls":
        word = word[:-1]
    return word.removesuffix("e") if len(word) > 3 else word


def tokens(text: str) -> set[str]:
    """Content tokens: stemmed English words and Chinese character pairs."""
    found: set[str] = set()
    for match in _WORD.finditer(text):
        word = match.group(0)
        if CJK.match(word):
            pairs = {word[i : i + 2] for i in range(len(word) - 1)} or {word}
            found |= {pair for pair in pairs if pair not in STOPWORDS}
        elif not word.isdigit() and word.lower() not in STOPWORDS and len(word) > 1:
            found.add(stem(word))
    return found


def overlap(claim: str, evidence: str) -> float:
    """Share of the claim's content tokens that also occur in the evidence."""
    wanted = tokens(claim)
    return len(wanted & tokens(evidence)) / len(wanted) if wanted else 0.0


# --------------------------------------------------------------------------- numbers

_TIME = {
    "ms": 0.001,
    "millisecond": 0.001,
    "毫秒": 0.001,
    "s": 1,
    "sec": 1,
    "second": 1,
    "秒": 1,
    "min": 60,
    "minute": 60,
    "分钟": 60,
    "h": 3600,
    "hr": 3600,
    "hour": 3600,
    "小时": 3600,
    "day": 86400,
    "天": 86400,
    "week": 604800,
    "周": 604800,
    "month": 2629800,
    "个月": 2629800,
    "year": 31557600,
    "年": 31557600,
}
_SCALE = {
    "k": 1e3,
    "K": 1e3,
    "thousand": 1e3,
    "千": 1e3,
    "万": 1e4,
    "M": 1e6,
    "million": 1e6,
    "亿": 1e8,
    "B": 1e9,
    "bn": 1e9,
    "billion": 1e9,
}
_TENS = "twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety"
_SMALL = (
    "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen"
    " seventeen eighteen nineteen"
)
_WORDS = {word: value for value, word in enumerate(_SMALL.split(), start=1)}
_WORDS |= {word: 20 + 10 * i for i, word in enumerate(_TENS.split("|"))}
_WORDS["a"] = 1
_HANZI = {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_HANZI_SCALE = {"十": 10, "百": 100, "千": 1000}


def _english(words: str) -> float:
    """'twenty-four' is 24, 'two dozen' is 24, 'three hundred' is 300."""
    first, _, second = re.sub(r"[\s\-]+", " ", words).partition(" ")
    if second in {"dozen", "hundred"}:
        return _WORDS.get(first, 0) * (12 if second == "dozen" else 100)
    return _WORDS[first] + _WORDS.get(second, 0)


def _chinese(numeral: str) -> float:
    """'二十四' is 24, '一百二十' is 120. Loose digits such as '三四' are approximations: no value."""
    total, digit = 0, 0
    for char in numeral:
        if char in _HANZI:
            if digit:
                return 0
            digit = _HANZI[char]
        else:
            total += (digit or 1) * _HANZI_SCALE[char]
            digit = 0
    return total + digit


_FACTORS = {
    "doubled": 2,
    "doubling": 2,
    "tripled": 3,
    "tripling": 3,
    "quadrupled": 4,
    "翻倍": 2,
    "翻番": 2,
}
_UNIT = (
    r"%|％|percentage points?\b|percent\b|per cent\b|pp\b|个百分点|x\b|×|倍|times\b|fold\b|-fold\b|"
    r"milliseconds?\b|ms\b|seconds?\b|secs?\b|s\b|minutes?\b|mins?\b|hours?\b|hrs?\b|h\b|days?\b|"
    r"weeks?\b|months?\b|years?\b|毫秒|秒|分钟|个?小时|天|周|个月|年"
)
_NUMBER = re.compile(
    r"(?<![A-Za-z0-9_.])(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"(?:\s*(?P<scale>thousand\b|million\b|billion\b|bn\b|[kKMB]\b|[千万亿]))?"
    rf"(?:[\s\-]*(?P<unit>{_UNIT}))?",
)
_ONES = "one|two|three|four|five|six|seven|eight|nine"
_WORD_NUMBER = re.compile(
    rf"\b(?P<en>(?:{_TENS})(?:[\s\-](?:{_ONES}))?|(?:a|two|three|four|five|several)\s+dozen|"
    r"two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|"
    r"seventeen|eighteen|nineteen|(?:a|one|two|three|four|five|six|seven|eight|nine)\s+hundred)\b"
    r"(?:\s+(?P<scale>thousand|million|billion)\b)?"
    rf"(?:[\s\-]+(?P<unit>{_UNIT}))?"
    r"|(?P<zh>[一二两三四五六七八九十百千]*[两三四五六七八九十百千][一二三四五六七八九十百千]*)"
    r"(?P<zunit>个月|个?小时|分钟|年|天|周|秒|倍)?(?P<counted>[多余]?[个名位项套种次家条人张台例件座所支])?",
    re.I,
)
_MONTH = re.compile(r"(?<!\d)(?:19|20)\d{2}-(?:0[1-9]|1[0-2])(?!\d)")
_FACTOR = re.compile("|".join(sorted(_FACTORS, key=len, reverse=True)), re.I)
_HALF = re.compile(r"\bhalv(?:ed|ing)\b|\b(?:by|in) half\b|减半|(?:减少|降低|缩短|下降)了?一半", re.I)
_FRACTION = re.compile(r"(?P<whole>[二两三四五六七八九十百]+|\d+)分之(?P<part>[一二两三四五六七八九十]+|\d+)")
_ABOUT = re.compile(
    r"(?:about|around|roughly|approximately|almost|nearly|close to|some|"
    r"大约|约|近|将近|接近|差不多)\s*[$€£¥]?\s*$",
    re.I,
)
_BOUND = re.compile(
    r"(?:more than|over|above|at least|exceeding|upwards of|超过|多于|逾|至少)\s*[$€£¥]?\s*$", re.I
)


@dataclass(frozen=True)
class Number:
    value: float
    dim: str  # "", "%", "x", "time", "year" or "month"
    text: str
    start: int
    end: int
    context: frozenset[str]
    bounded: bool
    about: bool = False

    def near(self, other: Number) -> bool:
        """Like `same`, but 'nearly 100' may stand for 97."""
        close = abs(self.value - other.value) <= 0.12 * abs(other.value)
        return self.same(other) or (self.about and self.dim == other.dim and close)

    def same(self, other: Number) -> bool:
        if self.dim != other.dim:
            return False
        return abs(self.value - other.value) <= 1e-6 * max(abs(self.value), abs(other.value), 1e-9)


def _dimension(raw: str) -> tuple[str, float]:
    unit = raw.strip(" -").lower()
    if unit in {"%", "％", "percent", "per cent", "pp", "个百分点"} or unit.startswith("percentage point"):
        return "%", 1
    if unit in {"x", "×", "倍", "times", "fold"}:
        return "x", 1
    if unit == "个小时":
        unit = "小时"
    for candidate in (unit, unit.removesuffix("s")):
        if candidate in _TIME:
            return "time", _TIME[candidate]
    return "", 1


def _context(text: str, end: int) -> frozenset[str]:
    following = text[end : end + 40]
    if CJK.match(following.lstrip()[:1] or " "):
        head = re.match(r"\s*[个名位项套种次家条]?([\u4e00-\u9fff]{1,4})", following)
        return frozenset(head.group(1)) if head else frozenset()
    words = re.findall(r"[A-Za-z][A-Za-z\-]+", re.split(r"[.,;:()]", following)[0])[:3]
    return frozenset(stem(w) for w in words if w.lower() not in STOPWORDS)


def numbers(text: str) -> list[Number]:
    """Every quantity in the text, normalised so that '9 minutes' equals '540 s'."""
    found: list[Number] = []

    def add(value: float, dim: str, start: int, end: int) -> None:
        found.append(
            Number(
                value,
                dim,
                text[start:end].strip(),
                start,
                end,
                _context(text, end),
                bool(_BOUND.search(text[:start])),
                bool(_ABOUT.search(text[:start])),
            )
        )

    months = list(_MONTH.finditer(text))
    for match in months:
        year, month = map(int, match.group(0).split("-"))
        add(year * 12 + month, "month", match.start(), match.end())
    taken = [*months, *_FRACTION.finditer(text)]
    for match in _NUMBER.finditer(text):
        if any(m.start() <= match.start() < m.end() for m in taken):
            continue
        raw = match.group("num").replace(",", "")
        value = float(raw)
        unit = match.group("unit") or ""
        scale = match.group("scale")
        is_year = "." not in raw and "," not in match.group("num") and 1950 <= value <= 2099
        if is_year and not scale and unit in {"", "年"}:
            add(value, "year", match.start(), match.end())
            continue
        dim, factor = _dimension(unit)
        add(value * (_SCALE[scale] if scale else 1) * factor, dim, match.start(), match.end())
    for match in _WORD_NUMBER.finditer(text):
        unit = match.group("unit") or match.group("zunit") or ""
        if match.group("zh"):
            # 一, 十分 or 四川 are not quantities: a Chinese numeral needs a unit or a counted noun.
            if not (unit or match.group("counted")) or not (amount := _chinese(match.group("zh"))):
                continue
        else:
            amount = _english(match.group("en").lower()) * _SCALE.get((match.group("scale") or "").lower(), 1)
        dim, factor = _dimension(unit)
        end = (
            match.end("zunit")
            if match.group("zunit")
            else match.end("zh")
            if match.group("zh")
            else match.end()
        )
        if amount:
            add(amount * factor, dim, match.start(), end)
    for match in _HALF.finditer(text):
        add(50, "%", match.start(), match.end())
    for match in _FRACTION.finditer(text):
        whole, part = (
            float(raw) if raw.isdigit() else _chinese(raw)
            for raw in (match.group("whole"), match.group("part"))
        )
        if whole:
            add(100 * part / whole, "%", match.start(), match.end())
    for match in _FACTOR.finditer(text):
        add(_FACTORS[match.group(0).lower()], "x", match.start(), match.end())
    return sorted(found, key=lambda n: n.start)


_FROM_TO = re.compile(
    r"\bfrom\b(?P<a>[^.;]{1,40}?)\bto\b(?P<b>[^.;,]{1,40})|(?:从|由)(?P<c>[^。；，]{1,20}?)(?:到|至)了?(?P<d>[^。；，]{1,20})",
    re.I,
)


def ranges(text: str) -> list[tuple[Number, Number]]:
    """'from A to B' pairs, so that a reversed before/after can be detected."""
    pairs = []
    for match in _FROM_TO.finditer(text):
        left = numbers(match.group("a") or match.group("c") or "")
        right = numbers(match.group("b") or match.group("d") or "")
        if left and right:
            pairs.append((left[0], right[0]))
    return pairs


def derived(text: str) -> list[Number]:
    """Numbers a reader can work out: 'from 54% to 67%' is 13 points, and 4 + 1 people are a team of 5."""
    found: list[Number] = []

    def add(value: float, dim: str) -> None:
        found.append(Number(value, dim, "", 0, 0, frozenset(), False))

    for before, after in ranges(text):
        if before.dim != after.dim or not before.value or not after.value:
            continue
        gap = abs(before.value - after.value)
        if before.dim == "%":
            add(gap, "%")
        add(round(100 * gap / before.value), "%")
        add(round(max(before.value, after.value) / min(before.value, after.value), 1), "x")
    counts = [n.value for n in numbers(text) if n.dim == ""]
    if len(counts) == 2:
        add(sum(counts), "")
    return found
