"""Consumption intent is separate from the source and its permission scope."""

from __future__ import annotations

import pytest

from timem.intent import ContextIntent


def score(ctx, text, *, labels=(), turns=0, roles=0, raw=True, quote=False, title=""):
    return ctx.score(
        text,
        title=title,
        context_types=frozenset(labels),
        raw=raw,
        quote=quote,
        turns=turns,
        roles=roles,
    )


@pytest.mark.parametrize(
    "query,topic,kind,use",
    [
        ("接着上次的云桥方案继续做", "云桥方案", "session", "continue"),
        ("继续上次关于沉香木的讨论", "沉香木", "session", "continue"),
        (
            "Resume our previous discussion about winter trails.",
            "winter trails",
            "session",
            "continue",
        ),
        ("Continue working on Estuary R-12", "Estuary R-12", "session", "continue"),
        ("回顾石岸项目进展", "回顾石岸项目进展", "project", "review"),
        ("当时为什么选择木板？", "当时为什么选择木板？", "decision", "review"),
        (
            "Why did we decide to use glass?",
            "Why did we decide to use glass?",
            "decision",
            "review",
        ),
        ("我之前调研过哪些种子？", "我之前调研过哪些种子？", "knowledge", "research"),
        ("我和小江的关系如何？", "我和小江的关系如何？", "person", "auto"),
        ("上周发生了什么？", "上周发生了什么？", "event", "review"),
        ("What are my preferences?", "What are my preferences?", "preference", "auto"),
        ("核实上次的录音原件", "核实上次的录音原件", "original", "verify"),
    ],
)
def test_infer_only_strong_request_cues(query, topic, kind, use):
    assert ContextIntent.parse(query) == ContextIntent(topic, kind, use)


@pytest.mark.parametrize(
    "query",
    [
        "R-72",
        "盘点照片",
        "What was the original budget?",
        "Resume",
        "继续教育",
        "云桥的展会在哪里？",
    ],
)
def test_unqualified_search_keeps_the_original_query_and_order(query):
    ctx = ContextIntent.parse(query)
    assert ctx == ContextIntent(query, "auto", "auto")
    assert score(ctx, "已完成全部工作。下一步测量。", turns=4, roles=2) == 0


def test_explicit_axes_override_inference_separately():
    term = "接着上次的云桥方案继续做"
    assert ContextIntent.parse(term, "decision").intent == "continue"
    assert ContextIntent.parse(term, intent="research").context_type == "session"
    assert ContextIntent.parse(term, "decision", "review") == ContextIntent(
        "云桥方案", "decision", "review"
    )
    with pytest.raises(ValueError):
        ContextIntent.parse(term, "unknown")
    with pytest.raises(ValueError):
        ContextIntent.parse(term, intent="future")


def test_same_source_can_supply_several_types_and_verification_requires_raw_originals():
    labels = ("session", "decision", "project")
    for kind in labels:
        assert score(ContextIntent.parse("north", kind), "North", labels=labels) > 0
    assert score(ContextIntent.parse("north", "person"), "North", labels=labels) == -1
    ctx = ContextIntent.parse("north", "original", "verify")
    assert score(ctx, "North", labels=labels, raw=False, quote=True) == -1
    assert score(ctx, "North", labels=labels, raw=True) > 0
    assert score(ContextIntent.parse("north", "session"), "North") == -1


@pytest.mark.parametrize(
    "term,progress,echo,substantive_question",
    [
        (
            "云桥",
            "云桥的勘查已完成，下一步安排打样。",
            "还记得云桥吗？",
            "云桥确认使用竹片，下一步要不要先测弯曲强度？",
        ),
        (
            "orchard",
            "Orchard survey completed. Next step: measure the soil.",
            "Do you remember orchard?",
            "We chose a smaller orchard. Should we test it next?",
        ),
    ],
)
def test_continue_finds_work_even_if_the_last_message_is_a_question(
    term, progress, echo, substantive_question
):
    ctx = ContextIntent.parse(term, "session", "continue")
    noise = score(ctx, echo, turns=8, roles=2, title=term)
    assert score(ctx, progress, turns=2, roles=2) > noise
    assert score(ctx, substantive_question, turns=2, roles=2) > noise
    assert score(ctx, echo + "\n" + progress, turns=2, roles=2) > noise
    assert score(ctx, progress, turns=2, roles=2) > score(ctx, progress, turns=1, roles=1)


def test_context_and_intent_change_the_order_without_source_names():
    examples = {
        "project": "Aster 项目当前进度，里程碑验收已完成，仍有风险。",
        "decision": "Aster 选择玻璃而放弃木材，因为透光更好。",
        "knowledge": "Aster 调研结论，比较了三种材料和实验数据。",
        "preference": "我通常更喜欢 Aster 的简洁格式。",
        "person": "Aster 是我们的同事，负责外部联络。",
        "event": "Aster 展览于周一举行，地点是大厅。",
    }
    for kind, text in examples.items():
        ctx = ContextIntent.parse("Aster", kind)
        assert score(ctx, text) > score(ctx, "Aster")
    study = ContextIntent.parse("Aster", intent="research")
    assert score(study, examples["knowledge"]) > score(study, examples["project"])
    verify = ContextIntent.parse("Aster", intent="verify")
    assert score(verify, "Aster") > score(verify, "Aster", raw=False, quote=True)
    assert score(verify, "Aster", raw=False, quote=True) > score(verify, "Aster", raw=False)


def test_context_controls_which_findings_to_prioritize_for_same_query():
    evidence = {
        ("session", "continue"): "潮池样本已完成采集和编号，下一步要补充每条记录的海拔。",
        ("decision", "review"): "潮池样本决定使用深色玻璃，因为长期光照会影响颜色。",
        ("knowledge", "research"): "潮池样本调研结果显示，比较三处水域后潮位差异不显著。",
        ("project", "review"): "潮池样本项目进展符合预期，里程碑验收通过，已交付。",
    }
    for target, topic in evidence.items():
        ctx = ContextIntent.parse("潮池样本", *target)
        scores = {
            kind: score(ctx, text, labels=("session",), turns=2, roles=2)
            for kind, text in evidence.items()
        }
        assert scores[target] > max(v for k, v in scores.items() if k != target)
        assert ctx.focus(topic) > 0


@pytest.mark.parametrize(
    "echo,answer",
    [
        ("还记得上次的目标、进度和下一步吗？", "我们已完成测量。"),
        ("Do you remember the goal and next steps?", "We finished the survey."),
    ],
)
def test_asking_to_remember_an_action_is_not_itself_an_action(echo, answer):
    ctx = ContextIntent.parse("field", "session", "continue")
    assert ctx.focus(echo) == 0
    assert ctx.focus(echo + "\n" + answer) == ctx.focus(answer) > 0
    assert score(ctx, echo, turns=4, roles=2) < score(ctx, answer, turns=1, roles=1)


def test_untrusted_input_cannot_disable_a_constraint():
    for bad in (1, None, [], {}):
        with pytest.raises(ValueError):
            ContextIntent.parse("field", context_type=bad)
        with pytest.raises(ValueError):
            ContextIntent.parse("field", intent=bad)


@pytest.mark.parametrize(
    "request_text,topic",
    [
        ("我们接着上次聊到的云桥方案继续推进", "云桥方案"),
        ("继续上次的讨论：云桥方案", "云桥方案"),
        ("接着上次云桥项目的讨论，继续做", "云桥项目"),
        ("继续做青森计划", "青森计划"),
        ("接着上次的讨论做", "接着上次的讨论做"),
        ("Can we continue our previous discussion about Sunhill?", "Sunhill"),
        ("Let's pick up where we left off with Sunhill.", "Sunhill"),
        ("Where did we leave off with Orchard?", "Orchard"),
        ("Pick up the previous session on Lake R-37.", "Lake R-37"),
    ],
)
def test_resume_wrappers_keep_the_subject_and_preserve_topicless_requests(request_text, topic):
    assert ContextIntent.parse(request_text) == ContextIntent(topic, "session", "continue")


def test_pickup_locations_are_not_session_requests():
    assert ContextIntent.parse("Pick up location") == ContextIntent("Pick up location")


def test_mixed_scripts_preserve_distinct_signals_and_case():
    task = ContextIntent.parse("field", "session", "continue")
    assert task.focus("阶段已完成，NEXT STEP: Measure the meadow") == 2
    assert task.focus("重测 NEXT STEP 和 next step") == 1
