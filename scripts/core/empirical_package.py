"""Empirical package contract + write-gate (portable, not paper-specific).

Distilled from the local 实证分析 architecture layer: a DID/empirical paper
is a *package* of slots, not a single TWFE table plus a restriction sentence.

This module does **not** copy journal phrasebooks or project-specific locks.
It encodes only reusable contracts:

1. Gold slots (structure facts → stepwise → tighter compare → robust matrix
   → T→M mechanism table → sample flow).
2. ``variable_jobs``: every control has a job attached to *this* Y, plus a
   non-sticker ``basis``.
3. Mechanism channels must be disjoint from the control battery.
4. Write-gate conjunction: significant main column ∧ jobs ∧ live mechanism
   ∧ genre-appropriate fourth piece (clean event/placebo figures for policy
   DID; tighter compare for cross-section) ∧ retellable story page (core).
5. Mechanism methods count by *inference family*, not token count. M is not Y.
   Core needs ≥2 named channels. H1 is the finding — "H1 被拒绝" / "H1 is
   rejected" fails. Core packages record an ``inference`` block (staggered
   estimator in the baseline table, few-cluster SE, pre-trend sensitivity).

Writing-only tracks without a package file soft-skip. A present package that
fails the conjunction blocks the writing pre-gate.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, Iterable, Mapping

__all__ = [
    "GOLD_SLOTS",
    "CORE_OVERLAY_SLOTS",
    "THINKING_QUESTIONS",
    "MECHANISM_METHOD_FAMILIES",
    "method_families",
    "PackageFinding",
    "EmpiricalPackageReport",
    "empty_package",
    "validate_package",
    "audit_manuscript",
    "write_gate",
    "find_package_path",
    "load_package",
    "check_empirical_package",
    "package_from_pipeline_ctx",
    "thinking_questions",
]

GOLD_SLOTS: tuple[str, ...] = (
    "desc",
    "facts_before_reg",
    "baseline_stepwise",
    "tighter_compare",
    "robust_matrix",
    "mechanism",
    "sample_flow",
)
# Optional: empty is allowed (WRITE_GATE §48.3: stylized facts before baseline
# are not required). measure_dict is not in GOLD_SLOTS; listed here so a
# dropped reason is not demanded if a caller puts it in slots.
OPTIONAL_GOLD_SLOTS: tuple[str, ...] = ("measure_dict", "facts_before_reg")

CORE_OVERLAY_SLOTS: tuple[str, ...] = (
    "parallel_trends",
    "placebo",
    "exclusive",
    "psm",
    "hetero",
)

MODES = frozenset({"gold", "core", "forum", "cross_section"})
UNITS = frozenset({"county", "city", "firm", "household", "right", "other"})

THINKING_QUESTIONS: tuple[str, ...] = (
    "处理改的是哪一端（政府 / 企业 / 农户 / 市场）？缺该端微观时换哪个观察点才能印出独立于控制的 M？",
    "本题 Y 的构念一句是什么？控制的职务必须接到这句，而不是接到近邻论文的 Y。",
    "每个控制挡的是名单选择，还是本题 Y 的事前环境？写不出职务就删。",
    "刊上同名控制用的是哪个公式？名字一样、分母不同，是两件东西。",
    "该变量是事前环境，还是最终结果（通常是 Y 或 M，不是控制）？",
    "表行能否写成中文构念？禁止把 Phone / ICT / Is 印成表行。",
    "basis 是否接到本题（打开过的定义 + 本题路径）？只写「借鉴×× / 年鉴有 / 减少遗漏偏误」是贴纸。",
    "机制渠道与控制电池是否同构念？同一活动换分母不能既控制又机制。",
    "机制是处理→点名 M 的表，还是道歉段 / 节标题 / 把主 Y 切片？政策 DID 不得 dropped 机制。",
    "第四件随体裁：政策 DID 要事件图处理后 CI 不跨 0；截面要更紧比较站住。过一扇门不能交。",
    "故事页先于表：一句问题、一句张力、一句无数字答案、能复述的讲稿；搜完只改答案不改问题。",
    "H1 必须是主发现。符号/显著性对不上就重定问题或停线，禁止写「H1 被拒绝」。",
    "机制渠道不得是本题 Y；两条渠道须是可区分路径，不是同一构念换名。",
    "两种机制测法必须来自不同推断家族（两步法 / 中介区间 / 调节 / 时序），同族两个词只算一种。",
    "交错名单的异质稳健估计量是基准表的一列，不是诊断；处理簇 <50 用野靴带或随机化推断。",
)

# Token → inference family. Two tokens in one family count as one method.
MECHANISM_METHOD_FAMILIES: dict[str, frozenset[str]] = {
    "twostep": frozenset({"jiangting", "two_step", "twostep", "did_on_m", "t_to_m"}),
    "stepwise_indirect": frozenset(
        {
            "sobel",
            "bootstrap",
            "m_in_y",
            "stepwise",
            "four_step",
            "sobel_share",
            "sobelshare",
            "sobel占比",
            "sobel份额",
            "bootstrap_share",
            "bootstrapshare",
            "bootstrap占比",
            "bootstrap份额",
        }
    ),
    "moderation": frozenset(
        {"did_x_base_m", "did_x_baseline", "treat_x_baseline", "moderation"}
    ),
    "system": frozenset({"sur", "sem"}),
    "causal_med": frozenset({"causal_mediation", "imai"}),
    "timing": frozenset({"timing", "m_event_study"}),
    "micro": frozenset({"micro", "household"}),
    "exclusion": frozenset({"exclusion", "blocked_channel"}),
}

_POLICY_TYPES = frozenset({"project_system", "advocacy", "mixed", "not_policy"})
_STAGGERED_EST = frozenset(
    {
        "callaway_santanna",
        "sun_abraham",
        "stacked",
        "imputation_bjs",
        "dcdh",
        "gardner_2s",
    }
)
_FEW_CLUSTER = frozenset(
    {"wild_cluster_bootstrap", "randomization_inference", "both", "none"}
)
_PRETREND = frozenset({"honest_did", "pretrend_power", "event_joint_test", "none"})
# Longest first so "增长率" is not stripped as "率".
_MEASURE_AFFIXES = (
    "增长率",
    "对数",
    "份额",
    "占比",
    "增速",
    "比重",
    "存量",
    "规模",
    "余额",
    "深度",
    "水平",
    "人均",
    "率",
)
_NUM_IN_PROSE = re.compile(r"\d+\.\d+|%")
# Claim form only. "H1被拒绝的可能性" / "the possibility that H1 is rejected" stay out.
_H1_REJECTED = re.compile(
    r"(?:假说\s*)?H\s*1\s*(?:被拒绝|未得到验证)(?!的可能性)"
    r"|(?:hypothesis\s*)?H\s*1\s+(?:is|was|has been)\s+"
    r"(?:rejected|not supported|not validated)(?!\s+possibility)",
    re.I,
)
_WORK_LANGUAGE = (
    "前站",
    "吸收层",
    "框架的推论",
    "absorption layer",
    "front station",
    "framework corollary",
)

_STICKER_EXACT = re.compile(
    r"^(借鉴\S+|年鉴有|减少遗漏偏误|用份额|显著|参考已有研究|参考已有文献)$"
)
_CODE_ROW = re.compile(
    r"^(Phone|ICT|Is|Sav|Hos|Welfare|lnLoan|pred_loan|Budget)$",
    re.I,
)
_MEMO_PHRASES = (
    "不应解释为",
    "本文不是",
    "过闸",
    "杀线",
    "主张纪律",
    "升为主结果",
    "按种子文",
    "按八格交出",
    "把对象推进到",
    "should not be interpreted as",
    "this paper does not estimate",
    "this paper does not attempt",
    "correct reading is",
)
_DOI_IN_BIB = re.compile(r"(?i)\bdoi\s*[:=]|https?://doi\.org/")
_HYP_DIAGNOSTIC = re.compile(
    r"H\s*[1-4].{0,40}(平行趋势|倾向得分|PSM|泊松|PPML|匹配|样本单元"
    r"|parallel trends|propensity score|matching|poisson)",
    re.I,
)
_STILL_HOLDS = re.compile(r"依然成立|still holds|remains robust|remains significant", re.I)
_FAMILY_MARKERS: dict[str, tuple[str, ...]] = {
    "twostep": ("两步法", "江艇", "jiangting", "two-step", "two step", "did on m", "t→m"),
    "stepwise_indirect": (
        "sobel",
        "bootstrap",
        "中介",
        "间接效应",
        "four-step",
        "four step",
    ),
    "moderation": ("调节", "moderation", "基期渠道", "did ×", "treat ×"),
    "system": ("sur", "sem", "联立"),
    "causal_med": ("causal mediation", "imai", "因果中介"),
    "timing": ("时序", "timing", "event study of m", "m 的事件"),
    "micro": ("换观察点", "household", "户级"),
    "exclusion": ("排除反证", "blocked channel", "exclusion"),
}


@dataclass
class PackageFinding:
    severity: str  # error | warning
    code: str
    message: str


@dataclass
class EmpiricalPackageReport:
    passed: bool
    summary_message: str
    skipped: bool = False
    findings: list[PackageFinding] = field(default_factory=list)
    details: dict[str, Any] = field(default_factory=dict)

    def to_gate_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "summary_message": self.summary_message,
            "skipped": self.skipped,
            "details": {
                **self.details,
                "findings": [asdict(f) for f in self.findings],
            },
        }


def thinking_questions() -> tuple[str, ...]:
    return THINKING_QUESTIONS


def method_families(methods: Iterable[str]) -> list[str]:
    """Map method tokens to inference families; unknowns stay distinct."""
    alias: dict[str, str] = {}
    for name, aliases in MECHANISM_METHOD_FAMILIES.items():
        alias[_norm(name)] = name
        for raw_alias in aliases:
            alias[_norm(raw_alias)] = name
    out: list[str] = []
    seen: set[str] = set()
    for raw in methods:
        token = _norm(str(raw))
        if not token:
            continue
        family = alias.get(token, f"other:{token}")
        if family not in seen:
            seen.add(family)
            out.append(family)
    return out


def empty_package(*, mode: str = "gold", unit: str = "firm") -> dict[str, Any]:
    """Scaffold a package. Questions first; do not copy example channel names."""
    if mode not in MODES:
        raise ValueError(f"mode must be one of {sorted(MODES)}")
    if unit not in UNITS:
        raise ValueError(f"unit must be one of {sorted(UNITS)}")
    slots = {name: "" for name in GOLD_SLOTS}
    if mode == "core":
        for name in CORE_OVERLAY_SLOTS:
            slots[name] = ""
    return {
        "mode": mode,
        "unit": unit,
        "y_construct": "",
        "x_construct": "",
        "battery": [],
        "variable_jobs": [],
        "slots": slots,
        "dropped": [],
        "main_col": "",
        "main_p": None,
        "mechanism_channels": [],
        "mechanism_methods": [],
        "mechanism_lock": [],
        "mechanism_theory": "",
        "figure_gate": {},
        "null_effect": False,
        "framework": "",
        "policy_type": "",
        "policy_type_basis": "",
        "story": {},
        "inference": {},
        "economic_significance": {},
        "staggered_estimators": {},
        "figures": [],
        "multi_testing": {},
    }


def _norm(text: str) -> str:
    return re.sub(r"[\s_\-]+", "", (text or "").lower())


def _same_construct(a: str, b: str) -> bool:
    na, nb = _norm(a), _norm(b)
    if not na or not nb:
        return False
    if na == nb:
        return True
    for shorter, longer in ((na, nb), (nb, na)):
        if longer.startswith(shorter):
            rem = longer[len(shorter) :]
            if rem in _MEASURE_AFFIXES:
                return True
        if longer.endswith(shorter):
            rem = longer[: len(longer) - len(shorter)]
            if rem in _MEASURE_AFFIXES:
                return True
    strip = r"(增长率|对数|份额|占比|增速|比重|存量|规模|余额|深度|水平|人均|率)$"
    sa, sb = re.sub(strip, "", na), re.sub(strip, "", nb)
    min_len = 2 if re.search(r"[\u4e00-\u9fff]", sa) else 4
    return bool(sa and sb and len(sa) >= min_len and sa == sb)


def _dropped_slots(pkg: Mapping[str, Any]) -> dict[str, str]:
    out: dict[str, str] = {}
    for item in pkg.get("dropped") or []:
        if isinstance(item, Mapping) and item.get("slot"):
            out[str(item["slot"])] = str(item.get("reason") or "").strip()
    return out


def _slot_filled(slots: Mapping[str, Any], name: str) -> bool:
    raw = slots.get(name)
    if raw is None or raw == "":
        return False
    if isinstance(raw, Mapping):
        return bool(raw.get("table") or raw.get("path") or raw.get("status") == "ran")
    return bool(str(raw).strip())


def _is_sticker_basis(basis: str, y_construct: str) -> bool:
    s = (basis or "").strip()
    if len(s) < 8:
        return True
    if _STICKER_EXACT.match(s):
        return True
    if s.startswith("借鉴") and (not y_construct or y_construct not in s) and "本题" not in s:
        return True
    if s in {"年鉴有", "减少遗漏偏误"}:
        return True
    return False


def _job_connects(job: str, y_construct: str, x_construct: str) -> bool:
    text = (job or "").strip()
    if len(text) < 4:
        return False
    anchors = [y_construct, x_construct, "选择", "申报", "名单", "处理", "Y"]
    if any(a and a in text for a in anchors):
        return True
    stem = re.sub(r"(对数|率|比重|存量|规模)$", "", y_construct or "")
    return bool(stem and len(stem) >= 2 and stem in text)


def validate_package(pkg: Mapping[str, Any]) -> list[PackageFinding]:
    findings: list[PackageFinding] = []
    mode = str(pkg.get("mode") or "")
    if mode not in MODES:
        findings.append(PackageFinding("error", "mode", f"mode 必须是 {sorted(MODES)} 之一"))
        return findings

    unit = str(pkg.get("unit") or "")
    if unit not in UNITS:
        findings.append(PackageFinding("error", "unit", f"unit 必须是 {sorted(UNITS)} 之一"))

    y_construct = str(pkg.get("y_construct") or "").strip()
    x_construct = str(pkg.get("x_construct") or "").strip()
    if not y_construct:
        findings.append(PackageFinding("error", "y_construct", "必须写本题 Y 构念（中文一句）"))
    if not x_construct:
        findings.append(PackageFinding("error", "x_construct", "必须写本题处理构念（中文一句）"))

    battery = [str(x).strip() for x in (pkg.get("battery") or []) if str(x).strip()]
    if len(battery) < 3 and mode != "forum":
        findings.append(
            PackageFinding("error", "battery", "非论坛稿控制电池至少 3 件，且每件要有职务")
        )

    jobs = [j for j in (pkg.get("variable_jobs") or []) if isinstance(j, Mapping)]
    job_by_name = {_norm(str(j.get("name") or "")): j for j in jobs}
    for name in battery:
        job = job_by_name.get(_norm(name))
        if job is None:
            findings.append(
                PackageFinding("error", "variable_jobs", f"电池项 {name!r} 没有 variable_jobs")
            )
            continue
        table_row = str(job.get("table_row") or "").strip()
        if not table_row or _CODE_ROW.match(table_row):
            findings.append(
                PackageFinding(
                    "error",
                    "table_row",
                    f"{name!r} 的 table_row 须是中文构念，不能是 {table_row or '空'}",
                )
            )
        job_text = str(job.get("job") or "")
        if not _job_connects(job_text, y_construct, x_construct):
            findings.append(
                PackageFinding(
                    "error",
                    "job",
                    f"{name!r} 的 job 必须接到本题 Y / 处理 / 选择，不能只写「减少遗漏偏误」",
                )
            )
        basis = str(job.get("basis") or "")
        if _is_sticker_basis(basis, y_construct):
            findings.append(
                PackageFinding(
                    "error",
                    "basis",
                    f"{name!r} 的 basis 是贴纸（借鉴/年鉴有/遗漏偏误），须接到本题路径",
                )
            )

    slots = pkg.get("slots") if isinstance(pkg.get("slots"), Mapping) else {}
    dropped = _dropped_slots(pkg)
    required = list(GOLD_SLOTS)
    if mode == "core":
        required.extend(CORE_OVERLAY_SLOTS)
    for name in required:
        if _slot_filled(slots, name):
            continue
        reason = dropped.get(name, "")
        if name == "mechanism" and mode == "core":
            findings.append(
                PackageFinding(
                    "error",
                    "mechanism_required",
                    "政策 DID（core）必须有处理→独立 M 的机制表，不得 dropped",
                )
            )
            continue
        if name == "psm" and reason:
            continue  # 吕铁式：排他金融政策可 drop PSM
        if name in OPTIONAL_GOLD_SLOTS:
            continue
        if reason:
            if len(reason) < 6:
                findings.append(
                    PackageFinding("error", "dropped", f"slots.{name} 的 dropped 理由过短")
                )
            continue
        findings.append(
            PackageFinding("error", "slot", f"slots.{name} 未填且未写 dropped 理由")
        )

    channels = [str(c).strip() for c in (pkg.get("mechanism_channels") or []) if str(c).strip()]
    lock_raw = [str(x).strip() for x in (pkg.get("mechanism_lock") or []) if str(x).strip()]
    lock = {_norm(x) for x in lock_raw}
    battery_norm = {_norm(x) for x in battery}
    overlap = [
        _norm(c)
        for c in channels
        if _norm(c) in battery_norm
        or _norm(c) in lock
        or any(_same_construct(c, b) for b in battery)
        or any(_same_construct(c, lk) for lk in lock_raw)
    ]
    if overlap:
        findings.append(
            PackageFinding(
                "error",
                "mechanism_overlap",
                f"机制渠道与控制/lock 同构念：{overlap}。同一构念不能既进电池又进 M",
            )
        )
    if mode == "core" and y_construct and any(_same_construct(c, y_construct) for c in channels):
        findings.append(
            PackageFinding(
                "error",
                "mechanism_is_y",
                "机制渠道不得是本题 Y（贷款题禁再印贷款对数/存量/深度）",
            )
        )
    distinct_channels: list[str] = []
    for channel in channels:
        if any(_same_construct(channel, kept) for kept in distinct_channels):
            continue
        distinct_channels.append(channel)
    if mode == "core" and len(distinct_channels) < 2:
        findings.append(
            PackageFinding(
                "error",
                "mechanism_channels",
                "政策 DID 须点名至少两条可区分路径的独立 M，不是一条渠道换名",
            )
        )
    theory = str(pkg.get("mechanism_theory") or "").strip()
    if mode == "core" and (not theory or "借鉴" in theory and "→" not in theory):
        findings.append(
            PackageFinding(
                "error",
                "mechanism_theory",
                "须一句处理→M→本题 Y 的理论链，且与假说同号；不能只写借鉴",
            )
        )
    methods = [str(m).strip() for m in (pkg.get("mechanism_methods") or []) if str(m).strip()]
    families = method_families(methods)
    if mode == "core" and channels and len(families) < 2:
        findings.append(
            PackageFinding(
                "error",
                "mechanism_methods",
                "活渠道须两种不同推断家族的测法（两步法 / 中介区间 / 调节 / 时序），"
                "sobel+bootstrap 只算一种",
            )
        )

    if mode == "core":
        findings.extend(_validate_core_story_and_type(pkg))
        findings.extend(_validate_inference(pkg))

    findings.extend(_validate_econ_extensions(pkg, mode=mode, distinct_channels=distinct_channels))

    if not str(pkg.get("main_col") or "").strip():
        findings.append(PackageFinding("error", "main_col", "必须点名主栏（哪一列是交卷列）"))

    return findings


def _answer_covered(answer: str, body: str) -> bool:
    a = re.sub(r"\s+", "", answer or "")
    b = re.sub(r"\s+", "", body or "")
    if len(a) < 8:
        return bool(a) and a in b
    chunks = [a[i : i + 6] for i in range(0, len(a) - 5)]
    hits = sum(1 for c in chunks if c in b)
    return hits >= max(1, len(chunks) // 2)


def _is_h1_rejected_claim(body: str) -> bool:
    for match in _H1_REJECTED.finditer(body or ""):
        window = body[max(0, match.start() - 24) : match.end() + 16].lower()
        if "可能性" in window or "possibility" in window:
            continue
        return True
    return False


def _validate_core_story_and_type(pkg: Mapping[str, Any]) -> list[PackageFinding]:
    findings: list[PackageFinding] = []
    policy = str(pkg.get("policy_type") or "").strip()
    if policy not in _POLICY_TYPES:
        findings.append(
            PackageFinding(
                "error",
                "policy_type",
                "政策 DID 须定型 policy_type：project_system / advocacy / mixed / not_policy",
            )
        )
    elif policy != "not_policy" and len(str(pkg.get("policy_type_basis") or "").strip()) < 8:
        findings.append(
            PackageFinding(
                "error",
                "policy_type_basis",
                "须写哪个部门/有无专项资金，用来决定 M 家族，不能只填类型名",
            )
        )
    framework = str(pkg.get("framework") or "").strip()
    if len(framework) < 12:
        findings.append(
            PackageFinding(
                "error",
                "framework",
                "须一句总框架（基于……理论 / 在……框架下），机制与异质都答这句派生的问题",
            )
        )

    story = pkg.get("story") if isinstance(pkg.get("story"), Mapping) else {}
    if not story:
        findings.append(
            PackageFinding(
                "error",
                "story",
                "政策 DID 须有 story 块（问题 / 张力 / 无数字答案 / 讲稿 / ≥4 拍），故事页先于表",
            )
        )
        return findings
    question = str(story.get("question") or "").strip()
    if len(question) < 10 or not re.search(r"[？?]|能否|是否|如何", question):
        findings.append(
            PackageFinding("error", "story_question", "story.question 须是一句带问号或能否/是否/如何的问题")
        )
    tension = str(story.get("tension") or "").strip()
    if len(tension) < 16:
        findings.append(PackageFinding("error", "story_tension", "story.tension 须写清答案为什么不显然"))
    answer = str(story.get("answer") or "").strip()
    if len(answer) < 16:
        findings.append(PackageFinding("error", "story_answer", "story.answer 须一句无数字答案"))
    elif _NUM_IN_PROSE.search(answer):
        findings.append(PackageFinding("error", "story_answer", "story.answer 不许带小数或百分号"))
    pitch = str(story.get("pitch") or "").strip()
    if not (150 <= len(pitch) <= 400):
        findings.append(
            PackageFinding("error", "story_pitch", "story.pitch 须 150–400 字、能复述全文，且不含数字")
        )
    elif _NUM_IN_PROSE.search(pitch):
        findings.append(PackageFinding("error", "story_pitch", "story.pitch 一个数字都不许有"))
    beats = [b for b in (story.get("beats") or []) if isinstance(b, Mapping)]
    if len(beats) < 4:
        findings.append(
            PackageFinding("error", "story_beats", "story.beats 至少 4 拍（基准 / 识别 / 机制 / 异质）")
        )
    numbers = story.get("story_numbers") or []
    if isinstance(numbers, list) and len(numbers) > 3:
        findings.append(PackageFinding("error", "story_numbers", "摘要/结论最多 3 个故事数字"))
    if pkg.get("h1_rejected") is True:
        findings.append(
            PackageFinding("error", "h1_rejected", "H1 必须是主发现；对不上就重定问题，不能标 h1_rejected")
        )
    return findings


def _validate_inference(pkg: Mapping[str, Any]) -> list[PackageFinding]:
    """Staggered estimator in the baseline table; few clusters; pre-trend sensitivity."""
    findings: list[PackageFinding] = []
    inf = pkg.get("inference") if isinstance(pkg.get("inference"), Mapping) else {}
    if not inf:
        findings.append(
            PackageFinding(
                "error",
                "inference",
                "政策 DID 须有 inference 块（staggered / treated_clusters / few_cluster / pretrend_sensitivity）",
            )
        )
        return findings
    staggered = inf.get("staggered")
    if not isinstance(staggered, bool):
        findings.append(
            PackageFinding("error", "inference_staggered", "inference.staggered 须是 true 或 false")
        )
        staggered = False
    estimator = str(inf.get("staggered_estimator") or "").strip()
    if staggered:
        if estimator not in _STAGGERED_EST:
            findings.append(
                PackageFinding(
                    "error",
                    "staggered_estimator",
                    "交错设计须点名异质稳健估计量（callaway_santanna / sun_abraham / stacked / "
                    "imputation_bjs / dcdh / gardner_2s），且是基准表的一列",
                )
            )
        if inf.get("in_baseline_table") is not True:
            findings.append(
                PackageFinding(
                    "error",
                    "staggered_in_baseline",
                    "异质稳健估计量须作为基准表的一列（共主栏），不能只当诊断",
                )
            )
    raw_clusters = inf.get("treated_clusters")
    clusters = _safe_nonneg_int(raw_clusters) if raw_clusters not in (None, "") else None
    if clusters is None:
        findings.append(
            PackageFinding("error", "treated_clusters", "inference.treated_clusters 须是非负整数")
        )
        clusters = 0
    few = str(inf.get("few_cluster") or "").strip()
    if few not in _FEW_CLUSTER:
        findings.append(
            PackageFinding(
                "error",
                "few_cluster",
                "inference.few_cluster 须是 wild_cluster_bootstrap / randomization_inference / both / none",
            )
        )
    elif clusters < 50 and few == "none":
        findings.append(
            PackageFinding(
                "error",
                "few_cluster",
                "处理簇 <50 不许只报普通聚类：用野靴带或随机化推断",
            )
        )
    pre = str(inf.get("pretrend_sensitivity") or "").strip()
    if pre not in _PRETREND:
        findings.append(
            PackageFinding(
                "error",
                "pretrend_sensitivity",
                "inference.pretrend_sensitivity 须是 honest_did / pretrend_power / event_joint_test / none",
            )
        )
    elif pre == "none":
        findings.append(
            PackageFinding(
                "warning",
                "pretrend_sensitivity",
                "事前趋势敏感未报：至少给 Honest-DID、事前功效或事件联合检验之一",
            )
        )
    return findings


_MHT_METHODS = frozenset({"romano_wolf", "bh_fdr", "by_fdr", "bonferroni", "holm"})
_STAGGERED_RESULT_KEYS = (
    "sun_abraham",
    "bjs_imputation",
    "stacked_did",
    "cs",
    "bjs",
    "gardner",
)
_STAGGERED_KEY_TO_INF = {
    "sun_abraham": "sun_abraham",
    "bjs_imputation": "imputation_bjs",
    "stacked_did": "stacked",
    "cs": "callaway_santanna",
    "bjs": "imputation_bjs",
    "gardner": "gardner_2s",
}


def _safe_finite_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    return num if math.isfinite(num) else None


def _validate_econ_extensions(
    pkg: Mapping[str, Any],
    *,
    mode: str,
    distinct_channels: list[str],
) -> list[PackageFinding]:
    """Validate economic_significance, staggered_estimators, figures, and multi_testing.

    All four blocks are optional for legacy packages (soft-skip / advisory warning)
    and fail-closed on malformed or non-finite values when provided.
    """
    findings: list[PackageFinding] = []

    # 1. Economic significance (SD impact, % of pre-treatment/sample mean, MDE)
    econ = pkg.get("economic_significance")
    if isinstance(econ, Mapping) and econ:
        metric_keys = ("sd_impact", "pct_of_pre_mean", "pct_of_sample_mean", "mde_80")
        has_any = False
        for key in metric_keys:
            if key not in econ or econ[key] is None:
                continue
            has_any = True
            if _safe_finite_float(econ[key]) is None:
                findings.append(
                    PackageFinding(
                        "error",
                        "economic_significance",
                        f"economic_significance.{key} 必须是有限数值，不能是 {econ[key]!r}",
                    )
                )
        if not has_any:
            findings.append(
                PackageFinding(
                    "warning",
                    "economic_significance",
                    "economic_significance 块缺少 sd_impact / pct_of_pre_mean / mde_80 等经济显著性指标",
                )
            )
    elif econ is not None and not isinstance(econ, Mapping):
        findings.append(
            PackageFinding("error", "economic_significance", "economic_significance 必须是对象")
        )
    elif mode == "core":
        findings.append(
            PackageFinding(
                "warning",
                "economic_significance_missing",
                "未记录 economic_significance（建议补充标准差效应、均值占比与 80% 功效 MDE）",
            )
        )

    # 2. Staggered estimators (Sun-Abraham / BJS / Stacked / CS / Gardner)
    stag = pkg.get("staggered_estimators")
    if isinstance(stag, Mapping) and stag:
        main_coef = _safe_finite_float(pkg.get("main_coef"))
        for est_name, entry in stag.items():
            if not isinstance(entry, Mapping):
                findings.append(
                    PackageFinding(
                        "error",
                        "staggered_estimators",
                        f"staggered_estimators.{est_name} 必须是含 coef/se/pval 的对象",
                    )
                )
                continue
            coef = _safe_finite_float(entry.get("coef"))
            se = _safe_finite_float(entry.get("se"))
            pval = _safe_finite_float(entry.get("pval"))
            if coef is None or se is None or se < 0:
                findings.append(
                    PackageFinding(
                        "error",
                        "staggered_estimators",
                        f"staggered_estimators.{est_name} 的 coef/se 须为有限数值且 se>=0",
                    )
                )
            if pval is None or pval < 0.0 or pval > 1.0:
                findings.append(
                    PackageFinding(
                        "error",
                        "staggered_estimators",
                        f"staggered_estimators.{est_name}.pval 须在 [0, 1] 内且为有限数值",
                    )
                )
            if (
                coef is not None
                and main_coef is not None
                and abs(main_coef) > 1e-12
                and abs(coef) > 1e-12
                and (coef * main_coef < 0)
            ):
                findings.append(
                    PackageFinding(
                        "warning",
                        "staggered_sign_flip",
                        f"异质稳健估计量 {est_name} 系数 ({coef:.4f}) 与主栏 ({main_coef:.4f}) 异号，请核查交错权重偏误",
                    )
                )
    elif stag is not None and not isinstance(stag, Mapping):
        findings.append(
            PackageFinding("error", "staggered_estimators", "staggered_estimators 必须是对象")
        )

    # 3. Publication figures manifest (optional; soft-skip when absent/empty)
    figs = pkg.get("figures")
    if isinstance(figs, list) and figs:
        for idx, item in enumerate(figs):
            if not isinstance(item, Mapping):
                findings.append(
                    PackageFinding("error", "figures", f"figures[{idx}] 必须是对象")
                )
                continue
            if not str(item.get("path") or item.get("name") or "").strip():
                findings.append(
                    PackageFinding("error", "figures", f"figures[{idx}] 缺少 path 或 name")
                )
            val_errs = _safe_nonneg_int(item.get("validator_errors"))
            if val_errs is None:
                findings.append(
                    PackageFinding(
                        "error",
                        "figures",
                        f"figures[{idx}].validator_errors 须是非负整数",
                    )
                )
            elif val_errs > 0:
                findings.append(
                    PackageFinding(
                        "error",
                        "figures_invalid",
                        f"图表 {item.get('name') or item.get('path')} 未通过排版验证（{val_errs} 项错误）",
                    )
                )
    elif figs is not None and not isinstance(figs, (list, Mapping)):
        findings.append(PackageFinding("error", "figures", "figures 必须是列表或清单对象"))

    # 4. Multiple-hypothesis testing (BH-FDR / Romano-Wolf FWER)
    mht = pkg.get("multi_testing")
    if isinstance(mht, Mapping) and mht:
        method = str(mht.get("method") or "").strip().lower()
        if method not in _MHT_METHODS:
            findings.append(
                PackageFinding(
                    "error",
                    "multi_testing",
                    f"multi_testing.method 必须是 {sorted(_MHT_METHODS)} 之一",
                )
            )
        adj = mht.get("adjusted_pvals")
        if isinstance(adj, Mapping):
            for ch, p_raw in adj.items():
                p_val = _safe_finite_float(p_raw)
                if p_val is None or p_val < 0.0 or p_val > 1.0:
                    findings.append(
                        PackageFinding(
                            "error",
                            "multi_testing",
                            f"multi_testing.adjusted_pvals[{ch!r}] 须在 [0, 1] 内且为有限数值",
                        )
                    )
        elif adj is not None:
            findings.append(
                PackageFinding("error", "multi_testing", "multi_testing.adjusted_pvals 必须是对象")
            )
    elif mht is not None and not isinstance(mht, Mapping):
        findings.append(PackageFinding("error", "multi_testing", "multi_testing 必须是对象"))
    elif mode == "core" and len(distinct_channels) >= 2:
        findings.append(
            PackageFinding(
                "warning",
                "multi_testing_unadjusted",
                "多渠道机制/异质性检验建议补充 BH-FDR 或 Romano-Wolf 多重假设检验校正（multi_testing）",
            )
        )

    return findings


def _safe_nonneg_int(val: Any) -> int | None:
    if val is None or val == "":
        return 0
    if isinstance(val, bool):
        return None
    if isinstance(val, float) and (not math.isfinite(val) or not val.is_integer()):
        return None
    try:
        n = int(val)
    except (TypeError, ValueError, OverflowError):
        return None
    return n if n >= 0 else None


def _has_llm_annotated_variable(pkg: Mapping[str, Any]) -> bool:
    """Return True if any construct/variable in pkg is tagged source_type='llm_annotated'."""
    for key in ("source_type", "x_source_type", "y_source_type"):
        if str(pkg.get(key) or "").strip().lower() == "llm_annotated":
            return True
    for container_key in ("variables", "variable_jobs", "construct_metadata", "annotations"):
        container = pkg.get(container_key)
        if isinstance(container, Mapping):
            for val in container.values():
                if isinstance(val, Mapping) and str(val.get("source_type") or "").strip().lower() == "llm_annotated":
                    return True
        elif isinstance(container, list):
            for item in container:
                if isinstance(item, Mapping) and str(item.get("source_type") or "").strip().lower() == "llm_annotated":
                    return True
    return False


def _has_valid_dsl_ppi_audit(pkg: Mapping[str, Any]) -> bool:
    """Return True if pkg carries a valid DSL/PPI++ debiasing audit block."""
    audit = pkg.get("dsl_ppi_audit")
    if not isinstance(audit, Mapping):
        return False
    n_audit = _safe_nonneg_int(audit.get("n_audit"))
    if n_audit is None or n_audit <= 0:
        return False
    debiased = audit.get("debiased")
    if isinstance(debiased, Mapping):
        coef = debiased.get("coef")
        se = debiased.get("se")
        try:
            if coef is not None and se is not None and math.isfinite(float(coef)) and math.isfinite(float(se)):
                return True
        except (TypeError, ValueError):
            return False
    return False


def _audit_policy_grounding(pkg: Mapping[str, Any]) -> list[PackageFinding]:
    """Audit optional policy_grounding metadata for miscoded adoption years or confounder overlaps."""
    pg = pkg.get("policy_grounding")
    if not isinstance(pg, Mapping):
        return []
    out: list[PackageFinding] = []
    policy_query = str(pg.get("policy_id") or pg.get("policy_name") or "").strip()

    # 1. Adoption year validation
    invalid_years = pg.get("invalid_years")
    if pg.get("adoption_valid") is False or (isinstance(invalid_years, list) and len(invalid_years) > 0):
        out.append(
            PackageFinding(
                "error",
                "policy_adoption_year_miscoded",
                f"政策落地年份编码有误（policy={policy_query or 'unknown'}, invalid_years={invalid_years}）",
            )
        )
    elif policy_query and isinstance(pg.get("declared_years"), list) and pg["declared_years"]:
        from scripts.core.policy_grounder import PolicyGrounder

        res = PolicyGrounder().validate_adoption_years(policy_query, pg["declared_years"])
        if not res.valid:
            out.append(
                PackageFinding(
                    "error",
                    "policy_adoption_year_miscoded",
                    res.reason,
                )
            )

    # 2. Unresolved confounder-policy overlap
    unresolved = pg.get("unresolved_confounders")
    if isinstance(unresolved, list) and unresolved:
        out.append(
            PackageFinding(
                "error",
                "policy_confounder_overlap",
                f"存在未排除的同期混淆政策重叠：{unresolved}（须在稳健性中做排他检验或控制同期政策交互项）",
            )
        )
    else:
        controlled = {
            str(x).strip().lower()
            for x in (pg.get("controlled_confounders") or [])
            if str(x).strip()
        }
        overlaps = pg.get("confounder_overlaps")
        if overlaps is None and policy_query and isinstance(pg.get("sample_window"), (list, tuple)) and len(pg["sample_window"]) == 2:
            from scripts.core.policy_grounder import PolicyGrounder

            s_start, s_end = int(pg["sample_window"][0]), int(pg["sample_window"][1])
            detected = PolicyGrounder().detect_confounder_overlaps(policy_query, s_start, s_end)
            overlaps = [
                {"confounder_id": c.confounder_id, "severity": c.severity}
                for c in detected
                if c.severity == "high"
            ]
        if isinstance(overlaps, list) and overlaps:
            missing_ctrl: list[str] = []
            for ov in overlaps:
                cid = (
                    str(ov.get("confounder_id") or ov.get("id") or "").strip()
                    if isinstance(ov, Mapping)
                    else str(ov).strip()
                )
                if cid and cid.lower() not in controlled:
                    missing_ctrl.append(cid)
            if missing_ctrl:
                out.append(
                    PackageFinding(
                        "warning",
                        "policy_confounder_overlap",
                        f"样本期内存在同期混淆政策 {missing_ctrl} 尚未纳入排他性稳健性检验",
                    )
                )
    return out


def write_gate(pkg: Mapping[str, Any]) -> list[PackageFinding]:
    """Five-way conjunction. Passing one door is not enough."""
    findings = validate_package(pkg)
    mode = str(pkg.get("mode") or "")
    null_effect = bool(pkg.get("null_effect"))
    main_p = pkg.get("main_p")
    if main_p is None:
        findings.append(PackageFinding("error", "main_p", "交主结果必须记录 main_p"))
    elif isinstance(main_p, bool):
        findings.append(PackageFinding("error", "main_p", "main_p 无法转为浮点数"))
    else:
        try:
            pval = float(main_p)
        except (TypeError, ValueError):
            findings.append(PackageFinding("error", "main_p", "main_p 无法转为浮点数"))
        else:
            if not math.isfinite(pval) or pval < 0.0 or pval > 1.0:
                findings.append(
                    PackageFinding(
                        "error",
                        "main_p",
                        f"main_p={pval} 必须在 [0, 1] 区间内且为有限数值",
                    )
                )
            elif pval > 0.10 and not null_effect:
                findings.append(
                    PackageFinding(
                        "error",
                        "main_insignificant",
                        f"主栏 p={pval} > 0.10：不显著不能写成「研究发现」，继续规格搜索",
                    )
                )

    fig = pkg.get("figure_gate") if isinstance(pkg.get("figure_gate"), Mapping) else {}
    dropped = _dropped_slots(pkg)
    if mode == "core" and not null_effect:
        post_n = _safe_nonneg_int(fig.get("event_post_n"))
        cross0 = _safe_nonneg_int(fig.get("event_post_cross0_n"))
        outside = fig.get("placebo_true_outside_mass")
        event0_job = str(fig.get("event0_job") or "").strip()
        if post_n is None or cross0 is None:
            findings.append(
                PackageFinding(
                    "error",
                    "figure_gate",
                    "figure_gate.event_post_n 与 event_post_cross0_n 须是非负整数",
                )
            )
        elif post_n <= 0:
            findings.append(
                PackageFinding(
                    "error",
                    "figure_gate",
                    "事件图没有处理后期数（event_post_n=0）：时间轴用年份而非 0/1 post 重跑",
                )
            )
        elif cross0 > 0:
            findings.append(
                PackageFinding(
                    "error",
                    "figure_gate",
                    f"事件图处理后有 {cross0}/{post_n} 个 CI 跨 0；TWFE 显著但图不干净不能交",
                )
            )
        if outside is not True:
            findings.append(
                PackageFinding(
                    "error",
                    "placebo_figure",
                    "安慰剂真实系数须在灰堆/核密度主体之外（placebo_true_outside_mass=true）",
                )
            )
        if not event0_job:
            findings.append(
                PackageFinding(
                    "error",
                    "event0_job",
                    "0 点须有职务句（公布年还是落地年，为何最高/最低）",
                )
            )
    elif mode == "cross_section":
        slots = pkg.get("slots") if isinstance(pkg.get("slots"), Mapping) else {}
        if not _slot_filled(slots, "tighter_compare") and "tighter_compare" not in dropped:
            findings.append(
                PackageFinding(
                    "error",
                    "tighter_compare",
                    "截面稿第四件是更紧比较，不要套事件图门",
                )
            )
    if _has_llm_annotated_variable(pkg) and not _has_valid_dsl_ppi_audit(pkg):
        findings.append(
            PackageFinding(
                "error",
                "measurement_error_uncorrected",
                "检测到 source_type='llm_annotated' 变量但缺少有效的 dsl_ppi_audit 去偏审计块（须使用 PPI++/DSL 校正非经典测量误差）",
            )
        )
    findings.extend(_audit_policy_grounding(pkg))
    return findings


def audit_manuscript(text: str, pkg: Mapping[str, Any] | None = None) -> list[PackageFinding]:
    findings: list[PackageFinding] = []
    body = text or ""
    hay = body.lower()
    for phrase in _MEMO_PHRASES:
        if phrase.lower() in hay:
            findings.append(
                PackageFinding(
                    "error",
                    "memo_voice",
                    f"正文出现备忘录腔 {phrase!r}：摘要/结论第一句应是研究发现，限制嵌方法",
                )
            )
    bib = body
    for marker in ("参考文献", "References", "Bibliography"):
        if marker in body:
            bib = body[body.find(marker) :]
            break
    if _DOI_IN_BIB.search(bib) and any(
        m in body for m in ("参考文献", "References", "Bibliography")
    ):
        findings.append(
            PackageFinding(
                "error",
                "bib_doi",
                "正文参考文献表不要写 DOI；DOI 留 docs/ 或 BibTeX 后台",
            )
        )
    if _HYP_DIAGNOSTIC.search(body):
        findings.append(
            PackageFinding(
                "error",
                "hypothesis_diagnostic",
                "假说不要写成平行趋势/PSM/泊松/匹配等识别诊断",
            )
        )
    for phrase in _WORK_LANGUAGE:
        if phrase.lower() in body.lower():
            findings.append(
                PackageFinding(
                    "error",
                    "work_language",
                    f"正文出现工作语言 {phrase!r}：那是想问题用的词，不是刊面用词",
                )
            )
    if _is_h1_rejected_claim(body):
        findings.append(
            PackageFinding(
                "error",
                "h1_rejected",
                "结论/摘要不得写「H1 被拒绝」：主假说必须是主发现，对不上就重定问题",
            )
        )
    if pkg is not None:
        story = pkg.get("story") if isinstance(pkg.get("story"), Mapping) else {}
        answer = str(story.get("answer") or "").strip()
        if answer and not _answer_covered(answer, body):
            findings.append(
                PackageFinding(
                    "error",
                    "story_not_in_text",
                    "story.answer 须能在摘要或结论里复述出来（无数字答案句）",
                )
            )
        methods = [str(m).strip() for m in (pkg.get("mechanism_methods") or []) if str(m).strip()]
        hay = body.lower()
        for family in method_families(methods):
            markers = _FAMILY_MARKERS.get(family, ())
            if markers and not any(m.lower() in hay for m in markers):
                findings.append(
                    PackageFinding(
                        "warning",
                        "mechanism_method_named",
                        f"机制节须点名 {family} 这一推断家族（两步法 / 中介 / 调节 / 时序），不能只写 JSON 词",
                    )
                )
    if _STILL_HOLDS.search(body) and pkg is not None:
        fig = pkg.get("figure_gate") if isinstance(pkg.get("figure_gate"), Mapping) else {}
        cross0 = _safe_nonneg_int(fig.get("event_post_cross0_n"))
        outside = fig.get("placebo_true_outside_mass")
        if cross0 is None or cross0 > 0 or outside is False:
            findings.append(
                PackageFinding(
                    "error",
                    "still_holds",
                    "图门未过时摘要不得写「依然成立」",
                )
            )
    if re.search(r"^#{1,3}\s*.*(作用机制|机制分析)", body, re.M):
        if not re.search(r"(表\s*\d|\\begin\{table\}|coef|系数)", body):
            findings.append(
                PackageFinding(
                    "warning",
                    "mechanism_section",
                    "有机制节标题但未见表/系数：机制必须是处理→M 的表，不是道歉段",
                )
            )
    if pkg is not None and body.strip():
        from scripts.core.numeric_provenance import NumericLedger, bind_and_audit_manuscript

        ledger = NumericLedger.from_empirical_package(pkg)
        if len(ledger) > 0:
            num_report = bind_and_audit_manuscript(body, ledger, strict=False)
            for nf in num_report.findings:
                if nf.code in {"numeric_drift", "unbound_macro"}:
                    findings.append(PackageFinding(nf.severity, nf.code, nf.message))
    return findings


def find_package_path(search_dirs: Iterable[str | Path] | None = None) -> Path | None:
    names = (
        "empirical_package.json",
        "docs/empirical_package.json",
    )
    roots = [Path(p) for p in (search_dirs or ()) if p]
    for root in roots:
        if root.is_file() and root.name.endswith(".json"):
            return root
        for name in names:
            cand = root / name
            if cand.is_file():
                return cand
        nested = root / "fin-refinement" / "empirical_package.json"
        if nested.is_file():
            return nested
        nested = root / "fin-experiments" / "empirical_package.json"
        if nested.is_file():
            return nested
    return None


def load_package(path: str | Path) -> dict[str, Any]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, Mapping):
        raise ValueError("empirical_package.json 必须是对象")
    return dict(data)


def check_empirical_package(
    *,
    package: Mapping[str, Any] | None = None,
    manuscript: str | None = None,
    search_dirs: Iterable[str | Path] | None = None,
    package_path: str | Path | None = None,
) -> EmpiricalPackageReport:
    """Writing pre-gate adapter: skip if no package; fail-closed if one exists."""
    pkg: Mapping[str, Any] | None = package
    found: Path | None = Path(package_path) if package_path else None
    if pkg is None:
        found = found or find_package_path(search_dirs)
        if found is None:
            return EmpiricalPackageReport(
                passed=True,
                skipped=True,
                summary_message=(
                    "[empirical_package] skipped: no empirical_package.json "
                    "on writing-only track (compat soft-pass)"
                ),
            )
        try:
            pkg = load_package(found)
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            return EmpiricalPackageReport(
                passed=False,
                summary_message=f"[empirical_package] failed to load {found}: {exc}",
                details={"path": str(found)},
            )

    findings = write_gate(pkg)
    if manuscript:
        findings.extend(audit_manuscript(manuscript, pkg))
    errors = [f for f in findings if f.severity == "error"]
    passed = not errors
    loc = str(found) if found else "in-memory"
    summary = (
        f"[empirical_package] write-gate passed ({loc})"
        if passed
        else f"[empirical_package] write-gate blocked ({len(errors)} errors) @ {loc}"
    )
    return EmpiricalPackageReport(
        passed=passed,
        skipped=False,
        summary_message=summary,
        findings=findings,
        details={"path": loc, "mode": pkg.get("mode"), "n_errors": len(errors)},
    )


_DROP_REASONS: dict[str, str] = {
    "desc": "流水线未生成描述统计（面板为空或未跑 step2b）",
    "facts_before_reg": "未跑回归前结构事实表",
    "baseline_stepwise": "未跑逐步加信息的基准表",
    "tighter_compare": "未跑 within / 更局部 FE 的更紧比较",
    "robust_matrix": "未跑稳健性矩阵",
    "mechanism": "未点名 M：用 --mechanism 指定渠道后重跑，写稿前必须补机制表",
    "sample_flow": "未记录逐步流失 n",
    "parallel_trends": "未跑平行趋势/事件研究",
    "placebo": "未跑随机安慰剂",
    "exclusive": "未跑排他政策",
    "psm": "未跑 PSM；有排他金融政策时可保留此 dropped",
    "hetero": "未跑两条异质",
}


def _robustness_tests(ctx: Any) -> list[Any]:
    report = getattr(ctx, "robustness_report", None)
    if report is None:
        return []
    tests = getattr(report, "tests", None)
    if isinstance(tests, list):
        return tests
    return list(report) if isinstance(report, list) else []


def _find_test(tests: Iterable[Any], *needles: str) -> Any | None:
    for test in tests:
        name = f"{getattr(test, 'test_name', '')} {getattr(test, 'test_type', '')}".lower()
        if any(n in name for n in needles):
            return test
    return None


def _normalize_event_study_rows(raw: Any) -> list[dict[str, Any]]:
    """Normalize event-study output into rows carrying BOTH ``period`` and ``horizon``."""
    if raw is None:
        return []
    rows_in: list[Mapping[str, Any]] = []
    if hasattr(raw, "to_dict") and callable(raw.to_dict):
        try:
            recs = raw.to_dict("records")
            if isinstance(recs, list):
                rows_in = [r for r in recs if isinstance(r, Mapping)]
        except TypeError:
            d = raw.to_dict()
            if isinstance(d, Mapping):
                raw = d
    if not rows_in and isinstance(raw, Mapping):
        horizons = raw.get("horizons") or raw.get("periods")
        coefs = raw.get("coefs") or raw.get("estimates")
        ses = raw.get("ses") or raw.get("std_errors")
        if isinstance(horizons, list) and isinstance(coefs, list) and isinstance(ses, list):
            ci_lo = raw.get("ci_lower") or []
            ci_hi = raw.get("ci_upper") or []
            pvals = raw.get("pvals") or raw.get("p_values") or []
            for idx, (h, c, s) in enumerate(zip(horizons, coefs, ses)):
                entry: dict[str, Any] = {"horizon": h, "coef": c, "se": s}
                if idx < len(ci_lo):
                    entry["ci_lower"] = ci_lo[idx]
                if idx < len(ci_hi):
                    entry["ci_upper"] = ci_hi[idx]
                if idx < len(pvals):
                    entry["pval"] = pvals[idx]
                rows_in.append(entry)
    elif not rows_in and isinstance(raw, list):
        rows_in = [r for r in raw if isinstance(r, Mapping)]

    normalized: list[dict[str, Any]] = []
    for row in rows_in:
        raw_p = row.get("period") if row.get("period") is not None else row.get("horizon")
        if raw_p is None:
            raw_p = row.get("rel_time") if row.get("rel_time") is not None else row.get("t")
        p_num = _safe_finite_float(raw_p)
        coef = _safe_finite_float(row.get("coef") if row.get("coef") is not None else row.get("estimate"))
        se = _safe_finite_float(row.get("se") if row.get("se") is not None else row.get("std_error"))
        if p_num is None or coef is None or se is None:
            continue
        p_val: int | float = int(p_num) if p_num.is_integer() else p_num
        ci_lower = _safe_finite_float(row.get("ci_lower"))
        ci_upper = _safe_finite_float(row.get("ci_upper"))
        if ci_lower is None:
            ci_lower = round(coef - 1.96 * se, 6)
        if ci_upper is None:
            ci_upper = round(coef + 1.96 * se, 6)
        item: dict[str, Any] = {
            "period": p_val,
            "horizon": p_val,
            "coef": round(coef, 6),
            "se": round(se, 6),
            "ci_lower": round(ci_lower, 6),
            "ci_upper": round(ci_upper, 6),
        }
        pv = _safe_finite_float(row.get("pval") if row.get("pval") is not None else row.get("p_value"))
        if pv is not None:
            item["pval"] = round(pv, 6)
        normalized.append(item)
    normalized.sort(key=lambda r: r["period"])
    return normalized


def _compute_breakdown_m(
    m_grid: list[float],
    lower: list[float],
    upper: list[float],
) -> float | None:
    """Estimate first M_bar where robust CI [lower, upper] includes 0."""
    if not m_grid or len(m_grid) != len(lower) or len(m_grid) != len(upper):
        return None
    for idx, (m, lo, hi) in enumerate(zip(m_grid, lower, upper)):
        if lo <= 0.0 <= hi:
            if idx == 0:
                return round(float(m), 4)
            prev_m, prev_lo, prev_hi = m_grid[idx - 1], lower[idx - 1], upper[idx - 1]
            # Linear interpolation for whichever bound crossed 0
            if prev_lo > 0.0 >= lo and (prev_lo - lo) > 1e-12:
                frac = prev_lo / (prev_lo - lo)
                return round(float(prev_m + frac * (m - prev_m)), 4)
            if prev_hi < 0.0 <= hi and (hi - prev_hi) > 1e-12:
                frac = (-prev_hi) / (hi - prev_hi)
                return round(float(prev_m + frac * (m - prev_m)), 4)
            return round(float(m), 4)
    return None


def _extract_honest_did_summary(
    results: Mapping[str, Any],
    tests: Iterable[Any],
) -> dict[str, Any]:
    """Normalize HonestDiD sensitivity & optional Oster bounds into a compact dict."""
    raw = results.get("honest_did_sensitivity") or results.get("honest_did")
    out: dict[str, Any] = {}
    if isinstance(raw, Mapping):
        m_raw = raw.get("m_grid") or raw.get("m_bar_grid") or []
        lo_raw = raw.get("lower") or raw.get("ci_lower") or []
        hi_raw = raw.get("upper") or raw.get("ci_upper") or []
        pts_raw = raw.get("point_estimates") or raw.get("estimates") or []
        if isinstance(m_raw, list) and isinstance(lo_raw, list) and isinstance(hi_raw, list):
            m_grid = [v for v in (_safe_finite_float(x) for x in m_raw) if v is not None]
            lower = [v for v in (_safe_finite_float(x) for x in lo_raw) if v is not None]
            upper = [v for v in (_safe_finite_float(x) for x in hi_raw) if v is not None]
            n = min(len(m_grid), len(lower), len(upper))
            if n > 0:
                m_grid, lower, upper = m_grid[:n], lower[:n], upper[:n]
                out["m_grid"] = [round(v, 4) for v in m_grid]
                out["lower"] = [round(v, 6) for v in lower]
                out["upper"] = [round(v, 6) for v in upper]
                if isinstance(pts_raw, list) and len(pts_raw) >= n:
                    pts = [_safe_finite_float(x) for x in pts_raw[:n]]
                    if all(p is not None for p in pts):
                        out["point_estimates"] = [round(float(p), 6) for p in pts if p is not None]
                bm = _safe_finite_float(raw.get("breakdown_m") or raw.get("breakdown_value"))
                if bm is None:
                    bm = _compute_breakdown_m(m_grid, lower, upper)
                if bm is not None:
                    out["breakdown_m"] = bm
        if not out:
            # Single-point honest_did(m=0.5) fallback
            m_val = _safe_finite_float(raw.get("m") if raw.get("m") is not None else raw.get("m_bar"))
            lo_val = _safe_finite_float(raw.get("ci_lower") if raw.get("ci_lower") is not None else raw.get("lower"))
            hi_val = _safe_finite_float(raw.get("ci_upper") if raw.get("ci_upper") is not None else raw.get("upper"))
            if m_val is not None and lo_val is not None and hi_val is not None:
                out = {
                    "m_grid": [round(m_val, 4)],
                    "lower": [round(lo_val, 6)],
                    "upper": [round(hi_val, 6)],
                    "breakdown_m": _compute_breakdown_m([m_val], [lo_val], [hi_val]),
                }

    # Optional Oster (2019) bounds from results or robustness tests
    oster_raw = results.get("oster_bounds") or results.get("oster")
    if oster_raw is None:
        oster_test = _find_test(tests, "oster")
        if oster_test is not None:
            oster_raw = getattr(oster_test, "details", None) or {}
    if isinstance(oster_raw, Mapping) and oster_raw:
        oster_clean: dict[str, Any] = {}
        for k in ("delta", "beta_star", "r_max", "r2_controlled", "r2_uncontrolled", "beta_controlled", "beta_uncontrolled"):
            fv = _safe_finite_float(oster_raw.get(k))
            if fv is not None:
                oster_clean[k] = round(fv, 6)
        if oster_clean:
            out["oster"] = oster_clean
    return out


def _extract_placebo_summary(
    results: Mapping[str, Any],
    tests: Iterable[Any],
    *,
    main_coef: float | None = None,
) -> dict[str, Any]:
    """Normalize placebo distribution summary from modern_did_results or robustness tests."""
    raw = results.get("placebo") if isinstance(results, Mapping) else None
    placebo_test = _find_test(tests, "placebo")
    coefs: list[float] = []
    pvals: list[float] = []
    true_coef = main_coef
    tail_p: float | None = None

    if isinstance(raw, Mapping):
        if raw.get("true_coef") is not None:
            true_coef = _safe_finite_float(raw.get("true_coef")) or true_coef
        raw_c = raw.get("placebo_coefs") or raw.get("coefs") or []
        if isinstance(raw_c, list):
            coefs = [round(v, 6) for v in (_safe_finite_float(x) for x in raw_c) if v is not None]
        raw_p = raw.get("placebo_pvals") or raw.get("pvals") or []
        if isinstance(raw_p, list):
            pvals = [round(v, 6) for v in (_safe_finite_float(x) for x in raw_p) if v is not None]
        tail_p = _safe_finite_float(raw.get("tail_p") or raw.get("p_value") or raw.get("pval"))

    if placebo_test is not None:
        details = getattr(placebo_test, "details", None) or {}
        if not coefs and isinstance(details, Mapping):
            raw_c = details.get("placebo_coefs") or details.get("coefs") or []
            if isinstance(raw_c, list):
                coefs = [round(v, 6) for v in (_safe_finite_float(x) for x in raw_c) if v is not None]
            raw_p = details.get("placebo_pvals") or details.get("pvals") or []
            if isinstance(raw_p, list):
                pvals = [round(v, 6) for v in (_safe_finite_float(x) for x in raw_p) if v is not None]
        if tail_p is None:
            tail_p = _safe_finite_float(getattr(placebo_test, "did_pval", None))
        if true_coef is None:
            true_coef = _safe_finite_float(getattr(placebo_test, "did_coef", None))

    if not coefs and tail_p is None:
        return {}

    summary: dict[str, Any] = {}
    if true_coef is not None:
        summary["true_coef"] = round(float(true_coef), 6)
    if coefs:
        mean_c = sum(coefs) / len(coefs)
        var_c = sum((c - mean_c) ** 2 for c in coefs) / max(len(coefs) - 1, 1)
        summary["n_iter"] = len(coefs)
        summary["mean"] = round(mean_c, 6)
        summary["sd"] = round(math.sqrt(var_c), 6)
        summary["placebo_coefs"] = coefs[:500]
        if pvals:
            summary["placebo_pvals"] = pvals[:500]
        if true_coef is not None and tail_p is None:
            tail_p = sum(1 for c in coefs if abs(c) >= abs(true_coef)) / len(coefs)
    if tail_p is not None:
        summary["tail_p"] = round(float(tail_p), 6)
        summary["outside_mass"] = bool(tail_p < 0.05)
    return summary


def _infer_spec_tags(name: str, test_type: str) -> dict[str, str]:
    hay = f"{name} {test_type}".lower()
    fe = "Unit+Year FE"
    if "industry" in hay or "sector" in hay or "交互" in hay:
        fe = "Unit+Ind×Year FE"
    elif "no_fe" in hay or "ols" in hay:
        fe = "No FE"

    cluster = "Firm"
    if "city" in hay or "城市" in hay:
        cluster = "City"
    elif "province" in hay or "省" in hay:
        cluster = "Province"
    elif "industry" in hay or "sector" in hay or "行业" in hay:
        cluster = "Industry"
    elif "wild" in hay or "bootstrap" in hay:
        cluster = "Wild Bootstrap"

    winsor = "None"
    if "outlier" in hay or "winsor" in hay or "缩尾" in hay or "extreme" in hay or "trim" in hay:
        winsor = "1%/99%"

    estimator = "TWFE"
    if "sun_abraham" in hay or "sun-abraham" in hay:
        estimator = "Sun-Abraham"
    elif "bjs" in hay or "imputation" in hay:
        estimator = "BJS"
    elif "stacked" in hay:
        estimator = "Stacked DID"
    elif "callaway" in hay or hay.startswith("cs "):
        estimator = "Callaway-Sant'Anna"
    elif "psm" in hay:
        estimator = "PSM-DID"
    elif "ddd" in hay:
        estimator = "DDD"
    return {"fe": fe, "cluster": cluster, "winsor": winsor, "estimator": estimator}


def _extract_spec_curve_summary(
    results: Mapping[str, Any],
    tests: Iterable[Any],
    staggered_map: Mapping[str, Mapping[str, Any]],
    *,
    main_coef: float | None = None,
) -> dict[str, Any]:
    """Build normalized specification curve payload from robustness tests & staggered estimators."""
    raw_sc = results.get("spec_curve") if isinstance(results, Mapping) else None
    if isinstance(raw_sc, Mapping) and isinstance(raw_sc.get("specs"), list) and raw_sc["specs"]:
        return dict(raw_sc)

    specs: list[dict[str, Any]] = []
    seen_names: set[str] = set()

    # Add baseline TWFE if available
    base_res = results.get("did_2x2") if isinstance(results, Mapping) else None
    if isinstance(base_res, Mapping):
        c_v = _safe_finite_float(base_res.get("coef"))
        s_v = _safe_finite_float(base_res.get("se"))
        p_v = _safe_finite_float(base_res.get("pval"))
        if c_v is not None and s_v is not None:
            specs.append({
                "spec_id": "baseline_twfe",
                "name": "Baseline TWFE",
                "test_type": "baseline",
                "coef": round(c_v, 6),
                "se": round(s_v, 6),
                "pval": round(p_v, 6) if p_v is not None else None,
                "ci_lower": round(c_v - 1.96 * s_v, 6),
                "ci_upper": round(c_v + 1.96 * s_v, 6),
                "is_consistent": True,
                "is_significant": bool(p_v is not None and p_v < 0.05),
                "fe": "Unit+Year FE",
                "cluster": "Firm",
                "winsor": "None",
                "estimator": "TWFE",
                "note": "Primary baseline specification",
            })
            seen_names.add("baseline twfe")

    # Add staggered estimators
    for est_key, entry in staggered_map.items():
        c_v = _safe_finite_float(entry.get("coef"))
        s_v = _safe_finite_float(entry.get("se"))
        p_v = _safe_finite_float(entry.get("pval"))
        if c_v is None or s_v is None:
            continue
        tags = _infer_spec_tags(est_key, "staggered")
        is_cons = True if main_coef is None else (c_v * main_coef >= 0)
        specs.append({
            "spec_id": f"est_{est_key}",
            "name": est_key,
            "test_type": "staggered",
            "coef": round(c_v, 6),
            "se": round(s_v, 6),
            "pval": round(p_v, 6) if p_v is not None else None,
            "ci_lower": round(c_v - 1.96 * s_v, 6),
            "ci_upper": round(c_v + 1.96 * s_v, 6),
            "is_consistent": is_cons,
            "is_significant": bool(p_v is not None and p_v < 0.05),
            **tags,
            "note": f"Heterogeneity-robust estimator ({est_key})",
        })
        seen_names.add(est_key.lower())

    # Add robustness tests
    for idx, test in enumerate(tests):
        t_name = str(getattr(test, "test_name", f"spec_{idx + 1}"))
        t_type = str(getattr(test, "test_type", "robustness"))
        if t_name.lower() in seen_names:
            continue
        c_v = _safe_finite_float(getattr(test, "did_coef", None))
        s_v = _safe_finite_float(getattr(test, "did_se", None))
        p_v = _safe_finite_float(getattr(test, "did_pval", None))
        if c_v is None or s_v is None:
            continue
        tags = _infer_spec_tags(t_name, t_type)
        specs.append({
            "spec_id": f"rob_{idx + 1}",
            "name": t_name,
            "test_type": t_type,
            "coef": round(c_v, 6),
            "se": round(s_v, 6),
            "pval": round(p_v, 6) if p_v is not None else None,
            "ci_lower": round(c_v - 1.96 * s_v, 6),
            "ci_upper": round(c_v + 1.96 * s_v, 6),
            "is_consistent": bool(getattr(test, "is_consistent", True)),
            "is_significant": bool(getattr(test, "is_significant", p_v is not None and p_v < 0.05)),
            **tags,
            "note": str(getattr(test, "note", "") or ""),
        })
        seen_names.add(t_name.lower())

    if not specs:
        return {}

    ref_coef = main_coef if main_coef is not None else specs[0]["coef"]
    same_sign = sum(1 for s in specs if (s["coef"] * ref_coef >= 0))
    sig_cnt = sum(1 for s in specs if s.get("is_significant"))
    return {
        "baseline_coef": round(float(ref_coef), 6),
        "n_specs": len(specs),
        "sign_stability_pct": round(100.0 * same_sign / len(specs), 1),
        "sig_pct": round(100.0 * sig_cnt / len(specs), 1),
        "specs": specs,
    }


def package_from_pipeline_ctx(ctx: Any) -> dict[str, Any]:
    """Build the package from what the pipeline actually ran.

    Slots backed by a real table are filled; everything else stays ``dropped``
    with a reason. Control ``job`` / ``basis`` and ``mechanism_theory`` are
    left empty on purpose — generated text there would be the sticker the
    contract rejects, so the gate keeps asking the human for them.
    """
    pkg = empty_package(mode="core", unit="firm")
    topic = str(getattr(ctx, "topic", "") or "")
    if topic:
        pkg["topic"] = topic
    tables = getattr(ctx, "gold_tables", None)
    tests = _robustness_tests(ctx)
    results = getattr(ctx, "modern_did_results", None) or {}

    pkg["y_construct"] = getattr(tables, "y_var", "") or topic or "未点名 Y"
    pkg["x_construct"] = (
        f"处理组 {getattr(tables, 'treat_var', '')} × 政策后"
        if tables is not None
        else "处理（流水线未点名官方名单/时点）"
    )

    # ── panel column metadata from ctx.panel_profile ────────────────────
    prof = getattr(ctx, "panel_profile", None)
    if isinstance(prof, Mapping):
        for col_key in ("y_col", "treat_col", "unit_col", "time_col"):
            if prof.get(col_key):
                pkg[col_key] = str(prof[col_key])

    # ── slots the gold-table run can fill ───────────────────────────────
    if tables is not None:
        pkg["slots"].update(tables.to_slots())
        if callable(getattr(tables, "to_dict", None)):
            pkg["gold_tables"] = tables.to_dict()
        pkg.setdefault("y_col", str(getattr(tables, "y_var", "") or ""))
        pkg.setdefault("treat_col", str(getattr(tables, "treat_var", "") or ""))
        battery = list(getattr(tables, "battery", []) or [])
        pkg["battery"] = battery
        # Skeleton rows only: name + printed row. job/basis stay for the human.
        pkg["variable_jobs"] = [
            {"name": name, "table_row": "", "construct": "", "job": "", "basis": ""}
            for name in battery
        ]
        main = tables.main_column
        if main is not None:
            pkg["main_col"] = main.label
            pkg["main_p"] = main.pval
            pkg["main_coef"] = main.coef
            pkg["main_se"] = getattr(main, "se", None)
            pkg["main_n"] = getattr(main, "n_obs", None)
            pkg["main_r2"] = getattr(main, "r_squared", None)
            if getattr(main, "econ_sig", None) is not None:
                pkg["economic_significance"] = main.econ_sig.to_dict()
        mech_list = list(getattr(tables, "mechanism", []) or [])
        channels = [m.channel for m in mech_list]
        if channels:
            pkg["mechanism_channels"] = channels
            pkg["mechanism_methods"] = ["did_on_m"]
            pkg["mechanism_results"] = [
                m.to_dict() if callable(getattr(m, "to_dict", None)) else dict(m)
                for m in mech_list
            ]

    # ── causal method router override (IV / RDD / Synthetic DID / SCM / CausalML) ──
    causal_res = getattr(ctx, "causal_result", None)
    routed_method = str(
        (causal_res.get("method") if isinstance(causal_res, Mapping) else "")
        or getattr(ctx, "method", "")
        or ""
    ).strip().lower()
    if routed_method and routed_method not in ("auto", "did", "twfe", "staggered_did", "modern_did"):
        pkg["design_type"] = routed_method
        if isinstance(causal_res, Mapping) and causal_res:
            c_est = _safe_finite_float(causal_res.get("estimate", causal_res.get("coef")))
            c_se = _safe_finite_float(causal_res.get("se"))
            c_p = _safe_finite_float(causal_res.get("pval", causal_res.get("p")))
            c_n = causal_res.get("n_obs", causal_res.get("n"))
            if c_est is not None:
                pkg["main_coef"] = c_est
            if c_se is not None:
                pkg["main_se"] = c_se
            if c_p is not None:
                pkg["main_p"] = c_p
            if isinstance(c_n, (int, float)) and not isinstance(c_n, bool):
                pkg["main_n"] = int(c_n)
            pkg["main_col"] = routed_method
    else:
        pkg["design_type"] = "did"

    if pkg["main_p"] is None:
        for key, val in results.items() if isinstance(results, Mapping) else []:
            if not isinstance(val, Mapping):
                continue
            for pk in ("pval", "p", "pvalue", "p_value"):
                if pk in val:
                    try:
                        pkg["main_p"] = float(val[pk])
                        pkg["main_col"] = pkg["main_col"] or str(key)
                        if pkg.get("main_coef") is None and val.get("coef") is not None:
                            c_num = _safe_finite_float(val.get("coef"))
                            if c_num is not None:
                                pkg["main_coef"] = c_num
                        if pkg.get("main_se") is None and val.get("se") is not None:
                            s_num = _safe_finite_float(val.get("se"))
                            if s_num is not None:
                                pkg["main_se"] = s_num
                        if pkg.get("main_n") is None and val.get("n_obs") is not None:
                            pkg["main_n"] = int(val["n_obs"])
                    except (TypeError, ValueError):
                        continue
                    break
            if pkg["main_p"] is not None:
                break

    # ── staggered estimators + inference block from modern_did_results ──
    staggered_map: dict[str, dict[str, Any]] = {}
    if isinstance(results, Mapping):
        first_staggered_inf = ""
        for est_key in _STAGGERED_RESULT_KEYS:
            val = results.get(est_key)
            if not isinstance(val, Mapping):
                continue
            c_v = _safe_finite_float(val.get("coef"))
            s_v = _safe_finite_float(val.get("se"))
            p_v = _safe_finite_float(val.get("pval"))
            if c_v is not None and s_v is not None and p_v is not None:
                staggered_map[est_key] = {
                    "coef": c_v,
                    "se": s_v,
                    "pval": p_v,
                    "n_obs": int(val.get("n_obs", 0) or 0),
                }
                if not first_staggered_inf:
                    first_staggered_inf = _STAGGERED_KEY_TO_INF.get(est_key, "")
        if staggered_map:
            pkg["staggered_estimators"] = staggered_map

        inf_block: dict[str, Any] = {}
        if first_staggered_inf:
            inf_block["staggered"] = True
            inf_block["staggered_estimator"] = first_staggered_inf
            inf_block["in_baseline_table"] = True
        main_clusters = (
            getattr(tables.main_column, "n_clusters", None)
            if tables is not None and tables.main_column is not None
            else None
        )
        if main_clusters is not None:
            inf_block["treated_clusters"] = int(main_clusters)
        if "wild_bootstrap" in results:
            inf_block["few_cluster"] = "wild_cluster_bootstrap"
        elif main_clusters is not None and int(main_clusters) >= 50:
            inf_block["few_cluster"] = "none"
        if "honest_did_sensitivity" in results or "honest_did" in results:
            inf_block["pretrend_sensitivity"] = "honest_did"
        elif "joint_event_study" in results:
            inf_block["pretrend_sensitivity"] = "pretrend_power"
        elif "parallel_trends_test" in results or "parallel_trends" in results:
            inf_block["pretrend_sensitivity"] = "event_joint_test"
        if inf_block:
            pkg["inference"].update(inf_block)

    # ── optional figures manifest, causal DAG & multiple-testing metadata ──
    fig_manifest = getattr(ctx, "figure_manifest", None)
    if isinstance(fig_manifest, list) and fig_manifest:
        pkg["figures"] = list(fig_manifest)
    elif isinstance(fig_manifest, Mapping) and isinstance(fig_manifest.get("figures"), list):
        pkg["figures"] = list(fig_manifest["figures"])
    dag_audit = getattr(ctx, "causal_dag_audit", None) or getattr(ctx, "causal_dag", None)
    if isinstance(dag_audit, Mapping) and dag_audit:
        pkg["causal_dag"] = dict(dag_audit)
    mht_ctx = getattr(ctx, "multi_testing", None)
    if isinstance(mht_ctx, Mapping) and mht_ctx:
        pkg["multi_testing"] = dict(mht_ctx)

    # ── slots the robustness runner can fill ────────────────────────────
    if tests:
        pkg["slots"]["robust_matrix"] = f"稳健性矩阵（{len(tests)} 项）"
    for slot, needles in (
        ("parallel_trends", ("parallel", "trend")),
        ("placebo", ("placebo",)),
        ("psm", ("psm", "propensity")),
        ("hetero", ("hetero", "异质")),
    ):
        test = _find_test(tests, *needles)
        if test is not None:
            pkg["slots"][slot] = str(getattr(test, "test_name", slot))

    # ── normalized event_study, honest_did, placebo, spec_curve ─────────
    placebo_test = _find_test(tests, "placebo")
    placebo_p = getattr(placebo_test, "did_pval", None) if placebo_test is not None else None
    event_rows: list[dict[str, Any]] = []
    if isinstance(results, Mapping):
        for es_key in ("joint_event_study", "event_study_data", "event_study"):
            if es_key in results and results[es_key] is not None:
                event_rows = _normalize_event_study_rows(results[es_key])
                if event_rows:
                    break
        # Optional multi-estimator dynamic series for Studio v2 overlay
        es_series: dict[str, list[dict[str, Any]]] = {}
        raw_series = results.get("event_study_series")
        if isinstance(raw_series, Mapping):
            for est_name, s_raw in raw_series.items():
                norm_s = _normalize_event_study_rows(s_raw)
                if norm_s:
                    es_series[str(est_name)] = norm_s
        for est_key in _STAGGERED_RESULT_KEYS:
            val = results.get(est_key)
            if isinstance(val, Mapping):
                dyn = val.get("event_study") or val.get("dynamic_effects")
                norm_s = _normalize_event_study_rows(dyn)
                if norm_s and est_key not in es_series:
                    es_series[est_key] = norm_s
        if es_series:
            pkg["event_study_series"] = es_series

    if event_rows:
        pkg["event_study"] = event_rows

    if event_rows or placebo_p is not None:
        from scripts.research_framework.gold_tables import figure_gate_from_event_study

        pkg["figure_gate"] = figure_gate_from_event_study(
            event_rows,
            placebo_tail_p=placebo_p,
        )

    honest_summary = _extract_honest_did_summary(
        results if isinstance(results, Mapping) else {},
        tests,
    )
    if honest_summary:
        pkg["honest_did"] = honest_summary

    placebo_summary = _extract_placebo_summary(
        results if isinstance(results, Mapping) else {},
        tests,
        main_coef=_safe_finite_float(pkg.get("main_coef")),
    )
    if placebo_summary:
        pkg["placebo"] = placebo_summary

    spec_curve_summary = _extract_spec_curve_summary(
        results if isinstance(results, Mapping) else {},
        tests,
        staggered_map,
        main_coef=_safe_finite_float(pkg.get("main_coef")),
    )
    if spec_curve_summary:
        pkg["spec_curve"] = spec_curve_summary

    pkg["dropped"] = [
        {"slot": name, "reason": _DROP_REASONS.get(name, "未跑")}
        for name in (*GOLD_SLOTS, *CORE_OVERLAY_SLOTS)
        if not _slot_filled(pkg["slots"], name)
    ]
    return pkg


def _cli(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Empirical package write-gate")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("questions", help="Print the 10 thinking questions")
    sc = sub.add_parser("scaffold", help="Print an empty package JSON")
    sc.add_argument("--mode", default="gold", choices=sorted(MODES))
    sc.add_argument("--unit", default="firm", choices=sorted(UNITS))
    au = sub.add_parser("audit", help="Validate a package and optional manuscript")
    au.add_argument("package", help="Path to empirical_package.json")
    au.add_argument("--manuscript", default="", help="Optional draft path")
    args = parser.parse_args(argv)

    if args.cmd == "questions":
        for i, q in enumerate(THINKING_QUESTIONS, 1):
            print(f"{i}. {q}")
        return 0
    if args.cmd == "scaffold":
        print(json.dumps(empty_package(mode=args.mode, unit=args.unit), ensure_ascii=False, indent=2))
        return 0

    manuscript = ""
    if args.manuscript:
        m_path = Path(args.manuscript)
        if not m_path.is_file():
            print(f"ERROR: manuscript file not found: {m_path}", file=sys.stderr)
            return 2
        manuscript = m_path.read_text(encoding="utf-8")
    report = check_empirical_package(package_path=args.package, manuscript=manuscript or None)
    print(report.summary_message)
    for finding in report.findings:
        print(f"  [{finding.severity}] {finding.code}: {finding.message}")
    return 0 if report.passed else 1


if __name__ == "__main__":
    raise SystemExit(_cli())
