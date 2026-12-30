"""Locate verbatim question and keyword evidence. See docs/integrations.md."""

from __future__ import annotations

import re
from heapq import heapify, heapreplace


def _cue(word, *, identifier=False):
    # Keep a code such as Z17 distinct from Z178, including in adjacent CJK text.
    escaped = re.escape(word)
    if identifier or (word.isascii() and any(ch.isdigit() for ch in word)):
        escaped = r"(?<![a-z0-9_])" + escaped + r"(?![a-z0-9_])"
    return re.compile(escaped, re.IGNORECASE)


_QUESTION = re.compile(
    r"[?？]|怎么|什么|哪里|哪儿|哪[个些位天次家种]|多少|如何|谁|是否|几[点月号天次个]|为何|吗[。！]?$"
)
_PARTS = re.compile(
    r"请问|帮我|我想知道|到底|什么|哪儿|哪[里个些位天次家种]|多少|怎么|如何|是否|为何|几[点月号天次个]|[的了在去吗呢呀谁]"
)
_HAN = re.compile(r"[\u3400-\u9fff]{2,}")
_ID = re.compile(r"[a-zA-Z0-9]+(?:[-_][a-zA-Z0-9]+)*")


_QUANTITY = re.compile(
    r"(?<![A-Za-z0-9_-])\d+(?![A-Za-z0-9_-])|[零〇一二三四五六七八九十百千万亿两]{1,16}(?=[余多个名本张人辆席位元件台套次万亿斤千米克吨小时天块％%])"
)
_UNKNOWN = re.compile(
    r"(?:尚未|还没|未|没有)(?:统计|核算|结算|公布|报价|确定|计算|清点)|未知|不详|待定|待核实|不确定|不知道|暂无|无记录"
)
_CURRENCY = re.compile(r"[元块￥¥$€]|人民币|美元|欧元")


class QuestionTerms:
    """A bounded lexical fallback for Chinese questions. Never synthesize answer text."""

    def __init__(self, term):
        self.quantity = "多少" in term and not re.search(r"(?:号|码|代码)(?:是|为)?多少", term)
        self.money = bool(re.search("多少(?:元|钱|块)", term))
        tokens = tuple(dict.fromkeys(_ID.findall(term)))
        self.codes = [_cue(w) for w in tokens if any(c.isdigit() for c in w)]
        self.names = [
            _cue(w, identifier=True)
            for w in tokens
            if len(w) > 1 and not any(c.isdigit() for c in w)
        ]
        words = _HAN.findall(_PARTS.sub(" ", term))
        pairs = dict.fromkeys(w[i : i + 2] for w in words for i in range(len(w) - 1))
        self.terms = tuple(pairs)[:32]
        # Temporal scope belongs to the request. A request for the original
        # proposal is different from a request to compare it with an amendment.
        self.history = bool(
            re.search(
                r"最早|起初|最初|当初|原先|原来|原定|原版|一开始|此前|早期|历史|旧版|草稿|初稿|"
                r"草案|曾经|之前|先.{0,25}(?:又|后来|再)|从.{1,30}(?:到|改|变)|前后|变更过程",
                term,
            )
        )
        self.current = not self.history and bool(
            re.search(
                r"当前|现在|目前|如今|现行|最新|最后|最终|正式|生效|定稿|改[成为到在]|调整后|以哪.{0,3}为准",
                term,
            )
        )
        self.comparison = bool(
            re.search(r"分别|各自|对比|比较|与.+有何|和.+各|两(?:处|地|边|个|项)", term)
        )
        self.cross_scope = self.comparison and bool(
            re.search(r"和|与|跟|及|、|两地|两边|两处", term)
        )
        self.multiple = self.comparison or bool(
            re.search(
                r"以及|另外|同时|[，,].{0,12}(?:又|还|再)|从.{1,30}(?:到|改|变)|前后|"
                r"(?:哪|几|何|谁|多少|什么|为何|怎么).+[，,、；？].*(?:哪|几|何|谁|多少|什么|为何|怎么)",
                term,
            )
        )

    def support(self, title, excerpt):
        # A punctuation break inside a phrase should not make a weaker
        # namesake look as if it alone supports a discriminating bigram.
        joined = re.sub(r"[，、：,: \t]", "", excerpt)
        return frozenset(p for p in self.terms if p in title or p in joined)

    def context(self, supports, leading):
        """Find a repeated multi-character qualifier, not a single shared bigram."""
        repeated = {}
        for i, left in enumerate(self.terms[:-1]):
            right = self.terms[i + 1]
            if left[-1] != right[0] or left not in leading or right not in leading:
                continue
            pair = frozenset((left, right))
            docs = tuple(j for j, terms in enumerate(supports) if pair <= terms)
            if len(docs) >= 2:
                repeated.setdefault(docs, set()).update(pair)
        if not repeated:
            return set()
        # Keep the qualifying prefix as well when a broader topic is shared
        # by similar names (two locations offering the same course, for example).
        common = max(repeated.items(), key=lambda item: (len(item[0]), len(item[1])))[1]
        first = next(iter(repeated.values()))
        return common | first if self.terms[0] in first else common

    def admissible(self, text: str) -> bool:
        # Require a quantity or explicit uncertainty after disambiguation.
        # A count is not a price. Never substitute another topic's amount.
        if not self.quantity or self.multiple or _UNKNOWN.search(text):
            return True
        return bool(_QUANTITY.search(text) and (not self.money or _CURRENCY.search(text)))

    def locate(self, text, title=""):
        positions = []
        for code in self.codes:
            match = code.search(text)
            if match is None:
                return None
            positions.append(match.span())
        matched_name = False
        for name in self.names:
            if match := name.search(text):
                positions.append(match.span())
            elif not name.search(title):
                if self.cross_scope:
                    continue
                return None
            matched_name = True
        if self.names and not matched_name:
            return None
        hits = [(i, i + 2) for pair in self.terms if (i := text.find(pair)) >= 0]
        if not hits and not positions:
            return None
        # A heading can disambiguate a real body hit. It cannot supply the
        # only match, satisfy a missing identifier or move a quote's offsets.
        extra = min(2, sum(p in title and p not in text for p in self.terms)) if title else 0
        minimum = min(len(self.terms), 1 if self.codes or self.names or extra else 2) + len(
            positions
        )
        if len(hits) + len(positions) < minimum:
            return None
        # Rank the strongest contiguous evidence first. Keep a partial match
        # below every exact phrase and return a literal range in the original.
        spans = sorted(positions + hits)
        first = 0
        best = None
        for last, (_, right) in enumerate(spans):
            while first < last and right - spans[first][0] > 180:
                first += 1
            count = last - first + 1
            start = spans[first][0]
            if count < minimum or any(a < start or b > right for a, b in positions):
                continue
            if best is None or count > best[0]:
                best = count, start, right
        if best is None:
            return None
        score, start, end = best
        return (
            (score + 0.8 * extra) / (1 + len(self.terms) + len(self.codes) + len(self.names)),
            start,
            end,
        )


_ENGLISH_QUESTION = re.compile(
    r"^\s*(?:who|whose|where|when|which|what|why|how)\b|[?？]\s*$", re.I
)
_FUNCTION_WORDS = frozenset(
    """
    a an the and as at by for from in into of on or to with about
    am are be been being can could did do does had has have is may might
    must shall should was were will would i it he she we you they us me
    my our their this that those these there please tell find show remind
    who whose where when which what why how much many
""".split()
)


class EnglishQuestion:
    """Use whole English words and exact codes in a single, visible body passage."""

    def __init__(self, term):
        words = dict.fromkeys(w.lower() for w in _ID.findall(term))
        self.codes = frozenset(w for w in words if any(c.isdigit() for c in w))
        self.terms = tuple(
            w for w in words if len(w) > 1 and w not in _FUNCTION_WORDS and w not in self.codes
        )[:24]
        self.names = {
            w.lower() for w in _ID.findall(term) if w[0].isupper() and w.lower() in self.terms
        }
        tokens = "|".join(map(re.escape, (*self.terms, *sorted(self.codes))))
        self.pattern = (
            re.compile(r"(?<![a-z0-9_-])(?:" + tokens + r")(?![a-z0-9_-])", re.I)
            if tokens
            else None
        )
        self.history = bool(
            words.keys()
            & {"original", "originally", "previous", "initial", "earliest", "draft"}
        )
        self.current = not self.history and bool(
            words.keys() & {"current", "latest", "final", "now"}
        )
        self.comparison = bool(words.keys() & {"compare", "versus", "both", "differences"})
        self.cross_scope = self.comparison
        self.multiple = self.comparison or "and" in words

    def support(self, title, excerpt):
        if not self.pattern:
            return frozenset()
        return frozenset(
            m[0].lower() for part in (title, excerpt) for m in self.pattern.finditer(part)
        )

    def context(self, supports, leading):
        # Retain a repeated proper name as a qualifier across complementary excerpts.
        names = self.names & leading
        return names if names and sum(names <= hit for hit in supports) >= 2 else set()

    def locate(self, text, title=""):
        if not self.pattern:
            return None
        headings = self.support(title, "") - self.codes
        matches = {}
        best = None
        for match in self.pattern.finditer(text):
            # Update the latest occurrence of each term. A distant mention
            # must not mask a second occurrence next to the actual evidence.
            end = match.end()
            matches[match[0].lower()] = match.start()
            nearby = {key: pos for key, pos in matches.items() if end - pos <= 180}
            if not self.codes <= nearby.keys():
                continue
            body = nearby.keys() - self.codes
            extra = min(2, len(headings - body))
            if len(body) < min(len(self.terms), 1 if self.codes or extra else 2):
                continue
            start = min(nearby.values())
            score = (len(nearby) + 0.8 * extra) / (1 + len(self.terms) + len(self.codes))
            if best is None or (score, start - end) > (best[0], best[1] - best[2]):
                best = score, start, end
        return best


_TOPIC_PART = re.compile(r"[\u3400-\u9fff]+|[a-zA-Z0-9]+(?:[-_][a-zA-Z0-9]+)*")
MAX_TOPIC_SPAN = 180


def _mixed_words(term: str) -> tuple[str, ...]:
    # Leave punctuation, URLs and literal identifiers to their existing paths.
    if not re.search(r"[\u3400-\u9fff]", term) or not re.search("[a-zA-Z]", term):
        return ()
    words = tuple(_TOPIC_PART.findall(term))
    return words if "".join(words) == "".join(term.split()) else ()


def _topic_cue(word: str) -> re.Pattern[str]:
    if not word.isascii():
        return _cue(word)
    # A script boundary is sufficient. A longer identifier or path is not.
    return re.compile(
        r"(?<![a-z0-9_/\\])(?<![a-z0-9][.-])"
        + re.escape(word)
        + r"(?![a-z0-9_/\\]|[.-][a-z0-9])",
        re.IGNORECASE | re.ASCII,
    )


def _topic_span(text, cues, matches):
    """Advance only the earliest cue until all are close enough to cite together."""
    positions = [(match.start(), i) for i, match in enumerate(matches)]
    heapify(positions)
    end = max(match.end() for match in matches)
    while end - positions[0][0] > MAX_TOPIC_SPAN:
        start, i = positions[0]
        match = cues[i].search(text, start + 1)
        if not match:
            return None
        heapreplace(positions, (match.start(), i))
        end = max(end, match.end())
    return 2, positions[0][0], end


class PassageQuery:
    """Locate the actual scalars to quote. Never rewrite indexed text or identifiers."""

    def __init__(self, term):
        self.term = term
        self.words = tuple(dict.fromkeys(term.split()))
        self.cues = tuple(map(_cue, self.words))
        self.phrase = _cue(term)
        self.question = None
        if _HAN.search(term):
            if _QUESTION.search(term):
                self.question = QuestionTerms(term)
        elif _ENGLISH_QUESTION.search(term) and _ID.search(term):
            self.question = EnglishQuestion(term)
        mixed = _mixed_words(term) if not self.question else ()
        self.mixed = bool(mixed)
        self.component = None
        if mixed:
            self.words = tuple(dict.fromkeys(mixed))
            self.cues = tuple(map(_topic_cue, self.words))
            pieces = [_topic_cue(mixed[0]).pattern]
            path = [re.escape(mixed[0])]
            for left, right in zip(mixed, mixed[1:]):
                pieces.append(r"[ \t]+" if left.isascii() == right.isascii() else r"[ \t]*")
                path.extend((pieces[-1], re.escape(right)))
                pieces.append(_topic_cue(right).pattern)
            self.phrase = re.compile("".join(pieces), re.I | re.ASCII)
            self.component = re.compile(r"[/\\]" + "".join(path) + r"[/\\]", re.I | re.ASCII)
        self.near = None
        if re.fullmatch(r"[\u3400-\u9fff]{2,8}", term):
            # Preserve every character, in order and within one statement. A lexical
            # gap needs two characters on either side. Shorter words allow spacing only.
            patterns = [r"[ \t·]{0,2}".join(term)]
            patterns.extend(
                term[:i] + r"[\u3400-\u9fff0-9a-zA-Z \t·、，]{1,8}" + term[i:]
                for i in range(2, len(term) - 1)
            )
            self.near = re.compile("|".join(patterns))

    def locate(self, text, title=""):
        """Return match strength and the original half-open span, or None."""
        if self.question:
            if exact := self.phrase.search(text):
                return 3, *exact.span()
            return self.question.locate(text, title)
        if self.near:
            start = text.find(self.term)
            if start >= 0:
                return 3, start, start + len(self.term)
            if self.term[0] in text and self.term[-1] in text and (m := self.near.search(text)):
                return 1, m.start(), m.end()
            return None
        if not self.cues:
            return None
        if len(self.cues) == 1:
            match = self.cues[0].search(text)
            return (3, *match.span()) if match else None
        matches = []
        for cue in self.cues:
            if not (match := cue.search(text)):
                return None
            matches.append(match)
        if match := self.phrase.search(text):
            return 3, *match.span()
        if self.mixed:
            return _topic_span(text, self.cues, matches)
        return 2, min(m.start() for m in matches), max(m.end() for m in matches)


def excerpt_of(excerpt, term, span=None):
    if term and len(excerpt) > 240:
        span = span or PassageQuery(term).locate(excerpt)
        # Keep a literal identifier in view even deep in an older, long quotation.
        if span:
            _, first, last = span
            size = min(last - first, 256)
            width = max(240, size)
            start = max(0, min(first - (width - size) // 2, len(excerpt) - width))
            excerpt = excerpt[start : start + width]
        else:
            excerpt = excerpt[:240]
    return excerpt
