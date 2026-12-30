"""Interpret work requests and prioritize evidence inside a caller-authorized scope.

Types describe the information being requested. Intent describes its use. Neither
is a permission, a source filter, or a substitute for matching the actual topic.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

CONTEXT_TYPES = frozenset(
    {"session", "project", "decision", "person", "event", "knowledge", "preference", "original"}
)
INTENTS = frozenset({"continue", "review", "research", "verify"})
_STRUCTURAL = frozenset({"session", "original"})

# Only peel recognizable task wrappers. In particular, "original" in a question
# about an earlier value is temporal and does not request an original document.
_RESUME = re.compile(
    r"^(?:(?:请|帮我|我想|我们|麻烦)\s*)*(?:"
    r"(?:接着|继续|续上|恢复|延续)(?:上次|之前|上回|刚才|此前|先前)"
    r"(?:关于|(?:讨论|聊|说)(?:到|过)?的|的)?(?:(?:讨论|会话|对话|工作)(?:[:：]|做?[。！？]?$))?"
    r"|(?:继续|接着)(?:做|推进|讨论|聊))\s*"
    r"|^(?:(?:please|let['’]s|can we|could we)\s+)?(?:"
    r"(?:pick up where we left off|where did we leave off)\s+(?:with|on|about)\s+"
    r"|(?:resume|continue|pick up(?=\s+(?:(?:our|the|my)\s+)?"
    r"(?:previous|last|earlier|discussion|conversation|work|session)\b))\s+"
    r"(?:(?:our|the|my)\s+)?(?:(?:last|previous|earlier)\s+)?"
    r"(?:(?:conversation|discussion|work|working|chat|session)(?:\s+(?:about|on|for)\s+|[.?!]?$))?)",
    re.I,
)
_RESUME_END = re.compile(
    r"(?:的(?:讨论|会话|对话|工作))?(?:[,，\s]{0,3}(?:继续|接着)(?:做|聊|讨论|推进)?)?$"
)
_REQUESTS = {
    "original": r"原件|原始(?:文件|录音|照片|附件|记录)|\boriginal (?:file|photo|recording|document)s?\b",
    "decision": r"为什么(?:要|会|当时)?(?:选|决定|采用|定|放弃)|决策(?:依据|过程|理由)|"
    r"\b(?:why (?:did|do) we (?:choose|decide|pick|adopt)|decision rationale)\b",
    "preference": r"我的(?:偏好|习惯)|我(?:一般|通常|更)?喜欢|\bmy (?:preferences?|habits?)\b",
    "person": r"我和.{1,24}的关系|(?:互动|交往)历史|\bmy relationship with\b",
    "event": r"发生了什么|当时的事件|\bwhat happened\b",
    "knowledge": r"(?:研究|调研)(?:过|了|结果|结论|资料)|\b(?:research findings|did we research|did I research)\b",
    "project": r"项目(?:现在|最近|的)?(?:进展|进度|情况|怎么样|背景)|\bproject (?:status|progress|overview)\b",
    "session": r"上次(?:聊|说|讨论)到哪|上次的(?:会话|对话)|\b(?:last conversation|where did we leave off)\b",
}
_USES = {
    "verify": r"核实|核对原文|查证|验证原文|\b(?:verify|fact[- ]check|cross[- ]check)\b",
    "research": r"调研(?:过|了|结果|结论|资料)|研究(?:过|了|结果|结论)|\b(?:research findings|did (?:we|I) research)\b",
    "review": r"回顾|复盘|当时为什么|发生了什么|\b(?:recap|what happened|why did we)\b",
    "continue": r"上次(?:聊|说|讨论)到哪|接着做|继续上次|\bwhere did we leave off\b",
}


def _infer(request: str, patterns: dict[str, str]) -> str:
    return next(
        (name for name, cue in patterns.items() if re.search(cue, request, re.I)), "auto"
    )


# Split the two scripts once per passage. Most windows use one script only;
# avoid repeated Unicode case folding and scanning with both sets of patterns.
_LATIN = re.compile("[a-zA-Z]")
_Cue = tuple[re.Pattern[str], re.Pattern[str]]


def _cue(chinese: str, english: str) -> _Cue:
    return re.compile(chinese), re.compile(rf"\b(?:{english})\b", re.ASCII)


class _Text:
    def __init__(self, text: str):
        self.chinese = "" if text.isascii() else text
        self.english = text.lower() if not self.chinese or _LATIN.search(text) else ""

    def has(self, cue: _Cue) -> bool:
        return bool(
            (self.chinese and cue[0].search(self.chinese))
            or (self.english and cue[1].search(self.english))
        )


# Binary features reward independent kinds of support, never repeated wording.
_GOAL = _cue(
    r"目标|旨在|计划是|为了",
    r"goal|aim|objective|plan is",
)
_PROGRESS = _cue(
    r"已(?:经)?(?:完成|实现|确认|验证|解决|交付|通过)|进度|进展|卡在|尚未|剩余|已到",
    r"completed|finished|implemented|shipped|resolved|blocked|remaining|progress",
)
_NEXT = _cue(
    r"下一步|接下来|待办|还需|待处理|未完成|待确认|后续要",
    r"next (?:steps?|action|task)|todo|to[- ]do|follow[- ]up|still need|pending",
)
_CHOICE = _cue(
    r"决定|决策|选用|选择|采用|确认使用|放弃|定为|敲定",
    r"decided|decision|selected|chose|chosen|adopted|rejected|agreed",
)
_REASON = _cue(
    r"因为|原因|理由|考虑到|权衡|备选|优缺点|而非",
    r"because|instead of|rationale|alternative|trade[- ]off|due to|reason",
)
_STUDY = _cue(
    r"调研|研究|实验|评估|测试结果|调查",
    r"research|study|survey|experiment|findings|evaluation",
)
_FINDINGS = _cue(
    r"对比|比较|结论|发现|数据表明|结果显示",
    r"compared|comparison|conclusion|found|results?|findings",
)
_RECALL = _cue(
    r"(?:检索|搜索|查询)(?:测试|联调)|(?:复述|转述)(?:原话|原问题|问题)|"
    r"(?:已完成|已执行)(?:检索|查询|搜索)|(?:检查|评估)(?:返回|搜索|查询|检索)的?(?:结果|排名|会话)|"
    r"(?:之前|此前|上次|先前|历史).{0,8}(?:交流|聊天|会话|对话|讨论|记录).{0,8}(?:找|查|搜|检索|回溯)|"
    r"(?:上次|上回|之前|此前|先前)(?:关于|有关|的)[^。！？\n]{1,48}(?:对话|讨论|会话|聊天)|"
    r"(?:调取|搜索?|查找|查了|回顾|翻看).{0,12}(?:历史|聊天记录)|"
    r"(?:还|你|是否)记得|记不记得|(?:找|查|搜|翻).{0,48}(?:(?:上次|之前|原来)的|的原|的聊天)(?:对话|讨论|会话|记录)",
    r"(?:search|retrieval|lookup) test|repeat the original question|completed (?:the )?(?:query|search|lookup)|"
    r"(?:previous|last) (?:conversation|discussion|chat|thread) (?:about|on)|"
    r"do you (?:still )?remember|can you recall|find (?:our|the) (?:last|previous) .{0,48}(?:chat|discussion|thread)",
)
_CONTEXT = {
    "project": (
        _GOAL,
        _PROGRESS,
        _cue(
            r"范围|目标用户|负责人|风险",
            r"scope|owner|stakeholder|risk",
        ),
        _cue(
            r"里程碑|验收|交付|排期|项目背景",
            r"milestone|deadline|deliverable|roadmap",
        ),
    ),
    "decision": (
        _CHOICE,
        _REASON,
    ),
    "knowledge": (
        _STUDY,
        _FINDINGS,
    ),
    "person": (
        _cue(
            r"同事|同学|朋友|合作伙伴|负责|认识于",
            r"colleague|friend|partner|responsible for",
        ),
    ),
    "event": (
        _cue(
            r"参加|会议|举行|地点|发生|出席",
            r"attended|meeting|took place|held|happened",
        ),
    ),
    "preference": (
        _cue(
            r"喜欢|习惯|偏好|倾向于|我通常",
            r"prefer|prefers|usually|always|habit",
        ),
    ),
}
_FOCUS = {
    "continue": (
        _NEXT,
        _PROGRESS,
        _CHOICE,
        _GOAL,
        _FINDINGS,
    ),
    "review": (
        _PROGRESS,
        _CHOICE,
        _REASON,
        _FINDINGS,
    ),
    "research": (
        _STUDY,
        _FINDINGS,
        _REASON,
    ),
    "verify": (
        _cue(
            r"原文|原话|原件|原始|出处|来源",
            r"source|verbatim|original|quoted",
        ),
    ),
}


@dataclass(frozen=True)
class ContextIntent:
    """A query-local, deterministic policy. The unqualified policy is neutral."""

    query: str
    context_type: str = "auto"
    intent: str = "auto"

    def __post_init__(self) -> None:
        if not isinstance(self.context_type, str) or (
            self.context_type != "auto" and self.context_type not in CONTEXT_TYPES
        ):
            raise ValueError("unknown context type")
        if not isinstance(self.intent, str) or (
            self.intent != "auto" and self.intent not in INTENTS
        ):
            raise ValueError("unknown use intent")

    @classmethod
    def parse(
        cls, query: str, context_type: str = "auto", intent: str = "auto"
    ) -> ContextIntent:
        """Infer each unspecified axis independently. Keep ordinary questions intact."""
        request = query.strip()
        if prefix := _RESUME.match(request):
            topic = _RESUME_END.sub("", request[prefix.end() :].strip(" ，。！？,.!?")).strip()
            if topic and any(c.isalnum() for c in topic):
                query = topic
            kind, use = "session", "continue"
        else:
            kind, use = _infer(request, _REQUESTS), _infer(request, _USES)
        return cls(
            query,
            kind if context_type == "auto" else context_type,
            use if intent == "auto" else intent,
        )

    def focus(self, text: str) -> int:
        """Rate the usefulness of a nearby passage, without changing its text."""
        if self.context_type == "auto" and self.intent == "auto":
            return 0
        return self._focus(text)[0]

    def looks_back(self, text: str) -> bool:
        """A reference to prior work is weaker than its source in a continuation."""
        return (
            self.intent == "continue"
            and _Text(text).has(_RECALL)
            and not _Text(self.query).has(_RECALL)
        )

    def _focus(self, text: str) -> tuple[int, bool]:
        evidence = _Text(text)
        lookup = self.looks_back(text)
        if lookup:
            if not re.search(r"[\n.!?。！？;；]", text.rstrip(" \n.!?。！？;；")):
                return 0, True
            # A request to remember the next step is not evidence of a next
            # step. Its answer, including one in the same turn, still counts.
            evidence = _Text(
                "\n".join(
                    part
                    for part in re.split(r"[\n.!?。！？;；]", text)
                    if not _Text(part).has(_RECALL)
                )
            )
        kind = _CONTEXT.get(self.context_type, ())
        use = _FOCUS.get(self.intent, ())
        # Compare type evidence first. Generic review cues cannot turn a
        # status report into a better decision record than an actual choice.
        priority = sum(map(evidence.has, kind)) * (len(use) + 1) + sum(map(evidence.has, use))
        return priority, lookup

    def accepts(self, *, context_types: frozenset[str], raw: bool, has_turns: bool) -> bool:
        """Check source compatibility without reading or scoring the passage text."""
        kind = self.context_type
        if kind == "original":
            return raw
        if kind == "session":
            return has_turns or kind in context_types
        return (
            kind not in _CONTEXT or kind in context_types or not (context_types - _STRUCTURAL)
        )

    def score(
        self,
        text: str,
        *,
        title: str,
        context_types: frozenset[str],
        raw: bool,
        quote: bool,
        turns: int,
        roles: int,
    ) -> int:
        """Return -1 for incompatible evidence, otherwise a relative priority.

        A session or original can also support a semantic type. When the producer
        supplies semantic tags, respect them instead of overriding them with text.
        Count distinct native turns, not the number of matching text windows.
        """
        kind, use = self.context_type, self.intent
        if kind == "auto" and use == "auto":
            return 0
        if not self.accepts(context_types=context_types, raw=raw, has_turns=bool(turns)):
            return -1

        typed = kind in context_types or kind in _STRUCTURAL
        value = int(typed)
        if kind == "session":
            value += int(raw)
        if use == "verify":
            value += 2 if raw else int(quote)
        cues, lookup = self._focus(text)
        if use == "continue":
            # A lookup can contain useful work in its reply. Suppress a bare
            # request to remember, never all questions or a whole sender role.
            if not cues and lookup:
                return 0
            value += int(turns > 1) + int(roles > 1)
            if kind == "session":
                # A single prompt may list every desired section of a report.
                # Give a real exchange the weight of one additional work cue.
                if roles > 1 and not lookup:
                    cues += 1
                else:
                    cues = min(cues, 1)
        if not cues and title and kind in _CONTEXT:
            value += int(any(map(_Text(title).has, _CONTEXT[kind])))
        return value + 3 * cues
