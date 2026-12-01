"""Structured 5-Tuple Bilingual Novelty & Positioning Engine.

Provides deterministic, 100%-offline bilingual (English + CJK) novelty
assessment for economics and finance research topics by decomposing each
paper/idea into a structured 5-tuple ``(T, Y, I, S, K)``:

- **T** (Treatment / Policy / Shock)
- **Y** (Outcome / Dependent Variable)
- **I** (Identification Strategy)
- **S** (Sample / Empirical Context)
- **K** (Mechanism / Economic Channel)

Key capabilities:
1. ``reconstruct_openalex_abstract(inverted_index)`` — lossless OpenAlex
   ``abstract_inverted_index`` reconstruction (0% abstract loss).
2. ``bilingual_token_similarity(a, b)`` — CJK-aware char n-gram + Latin word
   similarity with containment-balanced scoring (fixes CJK zero-Jaccard and
   short-query vs long-abstract Jaccard asymmetry).
3. ``extract_research_tuple(text, title="", abstract="")`` — deterministic
   offline bilingual ontology extractor for ``ResearchTuple(T, Y, I, S, K)``.
4. ``StructuredNoveltyEngine`` — computes a venue-tier-weighted
   **Multi-Axis Saturation Matrix** across ``(T, Y, I, S, K)``, distinguishes
   Red-Ocean overlap from Blue-Ocean differentiation pivots ``(I', K', S')``,
   and exports ``novelty_matrix.json`` + publication-ready
   ``NOVELTY_POSITIONING.md``.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

__all__ = [
    "AXES",
    "AXIS_LABELS",
    "ResearchTuple",
    "PaperMatch",
    "AxisSaturation",
    "DifferentiationPivot",
    "NoveltyReport",
    "StructuredNoveltyEngine",
    "reconstruct_openalex_abstract",
    "bilingual_tokenize",
    "bilingual_token_similarity",
    "extract_research_tuple",
    "classify_venue_tier",
]

AXES: tuple[str, ...] = ("T", "Y", "I", "S", "K")

AXIS_LABELS: dict[str, str] = {
    "T": "Treatment / Policy",
    "Y": "Outcome",
    "I": "Identification",
    "S": "Sample / Context",
    "K": "Mechanism / Channel",
}

# ── OpenAlex Abstract Reconstruction ─────────────────────────────────────────


def reconstruct_openalex_abstract(inverted_index: Any) -> str:
    """Reconstruct plain-text abstract from OpenAlex ``abstract_inverted_index``.

    Handles:
    - ``dict[str, list[int]]`` (OpenAlex standard inverted index) -> full text
    - ``str`` -> returned stripped as-is
    - ``None`` / empty / malformed -> ``""``
    """
    if inverted_index is None:
        return ""
    if isinstance(inverted_index, str):
        return " ".join(inverted_index.split())
    if not isinstance(inverted_index, dict) or not inverted_index:
        return ""

    positions: list[tuple[int, str]] = []
    for token, idx_list in inverted_index.items():
        if not isinstance(token, str) or not token:
            continue
        if isinstance(idx_list, int):
            idx_iter = [idx_list]
        elif isinstance(idx_list, (list, tuple)):
            idx_iter = idx_list
        else:
            continue
        for pos in idx_iter:
            if isinstance(pos, int) and pos >= 0:
                positions.append((pos, token))

    if not positions:
        return ""

    positions.sort(key=lambda item: item[0])
    return " ".join(tok for _, tok in positions).strip()


# ── Bilingual CJK + English Tokenization & Similarity ────────────────────────

_CJK_RUN_RE = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf]+")
_LATIN_WORD_RE = re.compile(r"[a-z0-9]+(?:[-'][a-z0-9]+)?")

_EN_STOPWORDS: frozenset[str] = frozenset({
    "the", "and", "for", "with", "from", "that", "this", "these", "those",
    "are", "was", "were", "been", "being", "have", "has", "had", "does",
    "did", "will", "would", "could", "should", "may", "might", "can",
    "into", "onto", "upon", "about", "over", "under", "between", "among",
    "through", "during", "before", "after", "above", "below", "using",
    "based", "study", "paper", "evidence", "effect", "effects", "impact",
    "impacts", "analysis", "empirical", "research", "results", "find",
    "finds", "show", "shows", "examine", "examines", "investigate",
    "investigates", "whether", "how", "what", "when", "where", "which",
    "their", "they", "them", "our", "its", "not", "but", "also", "more",
    "than", "such", "other", "both", "each", "most", "some", "many",
    "very", "only", "new", "data", "model", "level", "rate", "role",
})

_CJK_STOPCHARS: frozenset[str] = frozenset(
    "的对在和与及是从中为以了着过等或而但并被把让将由向于对"
    "研究分析实证检验影响作用关系问题视角基于视角下机制路径"
)


def _normalize_en_token(tok: str) -> str:
    """Lightweight deterministic English stemmer for domain terms."""
    if len(tok) <= 3:
        return tok
    if tok.endswith("ies") and len(tok) > 4:
        return tok[:-3] + "y"
    if tok.endswith("ing") and len(tok) > 5:
        return tok[:-3]
    if tok.endswith("ed") and len(tok) > 4:
        return tok[:-2]
    if tok.endswith("s") and not tok.endswith("ss") and len(tok) > 3:
        return tok[:-1]
    return tok


def bilingual_tokenize(text: str) -> set[str]:
    """Extract CJK character bigrams/trigrams + normalized English tokens.

    Works 100% offline with zero external NLP dependencies.
    """
    if not text:
        return set()

    tokens: set[str] = set()
    lower = text.lower()

    # 1. Latin / numeric tokens
    for m in _LATIN_WORD_RE.finditer(lower):
        raw = m.group(0)
        if len(raw) < 2 or raw in _EN_STOPWORDS:
            continue
        norm = _normalize_en_token(raw)
        if len(norm) >= 2 and norm not in _EN_STOPWORDS:
            tokens.add(norm)

    # 2. CJK runs -> strip stopchars into content spans -> bigrams & trigrams
    for m in _CJK_RUN_RE.finditer(text):
        run = m.group(0)
        # Keep raw bigrams on cleaned spans (split on grammatical particles)
        cleaned = "".join(ch if ch not in _CJK_STOPCHARS else " " for ch in run)
        for span in cleaned.split():
            n = len(span)
            if n == 1:
                tokens.add(span)
            else:
                for i in range(n - 1):
                    tokens.add(span[i : i + 2])
                for i in range(n - 2):
                    tokens.add(span[i : i + 3])

    return tokens


def bilingual_token_similarity(a: str, b: str) -> float:
    """Containment-balanced bilingual similarity in ``[0.0, 1.0]``.

    Fixes two failure modes of naive whitespace Jaccard:
    1. CJK text without spaces producing 0.0 overlap.
    2. Short idea/title vs long title+abstract where ``|A ∪ B|`` swamps
       ``|A ∩ B|`` even when 100% of query concepts appear in the paper.
    """
    ta = bilingual_tokenize(a)
    tb = bilingual_tokenize(b)
    if not ta or not tb:
        return 0.0

    inter = len(ta & tb)
    if inter == 0:
        return 0.0

    jaccard = inter / len(ta | tb)
    overlap = inter / min(len(ta), len(tb))
    dice = (2.0 * inter) / (len(ta) + len(tb))

    # When lengths are asymmetric (e.g., short title/idea vs full abstract),
    # weight containment (overlap coefficient) more heavily while keeping
    # Dice/Jaccard to prevent spurious single-token matches from hitting 1.0.
    len_ratio = max(len(ta), len(tb)) / max(1, min(len(ta), len(tb)))
    if len_ratio >= 2.0:
        score = 0.65 * overlap + 0.25 * dice + 0.10 * jaccard
    else:
        score = 0.45 * overlap + 0.35 * dice + 0.20 * jaccard
    return round(min(1.0, max(0.0, score)), 4)


# ── Venue Tier Classification ────────────────────────────────────────────────

_TOP5_ECON: tuple[str, ...] = (
    "american economic review",
    "quarterly journal of economics",
    "econometrica",
    "journal of political economy",
    "review of economic studies",
)

_TOP3_FIN: tuple[str, ...] = (
    "journal of finance",
    "journal of financial economics",
    "review of financial studies",
)

_TOP5_CSSCI: tuple[str, ...] = (
    "经济研究",
    "管理世界",
    "经济学(季刊)",
    "经济学（季刊）",
    "中国工业经济",
    "金融研究",
    "中国社会科学",
    "世界经济",
    "会计研究",
)

_TOP_FIELD: tuple[str, ...] = (
    "management science",
    "review of economics and statistics",
    "journal of accounting research",
    "accounting review",
    "journal of accounting and economics",
    "journal of financial and quantitative analysis",
    "journal of monetary economics",
    "journal of public economics",
    "journal of environmental economics and management",
    "journal of development economics",
    "journal of international economics",
    "energy economics",
    "数量经济技术经济研究",
    "财经研究",
    "南开管理评论",
)

VENUE_TIER_WEIGHTS: dict[str, float] = {
    "top5_econ": 1.30,
    "top3_fin": 1.25,
    "top5_cssci": 1.20,
    "top_field": 1.10,
    "general": 1.00,
}

VENUE_TIER_LABELS: dict[str, str] = {
    "top5_econ": "Top-5 Econ",
    "top3_fin": "Top-3 Fin",
    "top5_cssci": "Top-5 CSSCI",
    "top_field": "Top Field",
    "general": "General",
}


def classify_venue_tier(venue: str, extra_top_journals: list[str] | None = None) -> tuple[str, float]:
    """Classify a journal/venue string into ``(tier_key, weight)``."""
    v = (venue or "").strip().lower()
    if not v:
        return ("general", VENUE_TIER_WEIGHTS["general"])

    if any(j in v for j in _TOP5_ECON):
        return ("top5_econ", VENUE_TIER_WEIGHTS["top5_econ"])
    if any(j in v for j in _TOP3_FIN):
        return ("top3_fin", VENUE_TIER_WEIGHTS["top3_fin"])
    if any(j in v for j in _TOP5_CSSCI):
        return ("top5_cssci", VENUE_TIER_WEIGHTS["top5_cssci"])
    if any(j in v for j in _TOP_FIELD):
        return ("top_field", VENUE_TIER_WEIGHTS["top_field"])
    if extra_top_journals and any(j.lower() in v for j in extra_top_journals if j):
        return ("top_field", VENUE_TIER_WEIGHTS["top_field"])
    return ("general", VENUE_TIER_WEIGHTS["general"])


# ── Bilingual Domain Ontology for (T, Y, I, S, K) ───────────────────────────

# Structure: axis -> concept_id -> (human_label, tuple_of_bilingual_patterns)
_ONTOLOGY: dict[str, dict[str, tuple[str, tuple[str, ...]]]] = {
    "T": {
        "carbon_ets": (
            "Carbon ETS / Emissions Trading Pilot",
            (
                "碳排放权交易", "碳交易", "碳市场", "碳试点", "碳排放交易",
                "碳配额", "碳定价", "carbon trading", "emissions trading",
                "emission trading", "carbon ets", "ets pilot", "cap-and-trade",
                "cap and trade", "carbon market", "carbon pricing",
            ),
        ),
        "environmental_regulation": (
            "Environmental Regulation / Carbon Tax",
            (
                "环境规制", "环保法", "排污费", "环保税", "低碳城市", "碳税",
                "绿色金融改革", "环保督察", "environmental regulation",
                "environmental protection law", "carbon tax", "low-carbon city",
                "pollution levy", "environmental inspection",
            ),
        ),
        "green_finance": (
            "Green Finance / Green Credit",
            (
                "绿色信贷", "绿色金融", "绿色债券", "green credit",
                "green finance", "green bond", "sustainable finance",
            ),
        ),
        "digital_transformation": (
            "Digital Transformation / AI Adoption",
            (
                "数字化转型", "数字经济", "人工智能", "工业机器人", "大数据",
                "金融科技", "宽带中国", "digital transformation",
                "digital economy", "artificial intelligence", "industrial robot",
                "fintech", "broadband china", "ai adoption",
            ),
        ),
        "trade_tariff": (
            "Trade Liberalization / Tariff Shock",
            (
                "关税", "贸易自由化", "贸易摩擦", "中美贸易", "出口退税", "自贸区",
                "tariff", "trade liberalization", "trade war", "trade shock",
                "export rebate", "free trade zone", "wto accession",
            ),
        ),
        "tax_fiscal_policy": (
            "Tax Incentive / Fiscal Policy",
            (
                "减税降费", "增值税", "研发费用加计扣除", "留抵退税", "财政补贴",
                "加速折旧", "tax cut", "tax incentive", "vat reform",
                "accelerated depreciation", "fiscal subsidy", "r&d tax credit",
            ),
        ),
        "monetary_credit_policy": (
            "Monetary Policy / Credit Shock",
            (
                "货币政策", "利率市场化", "降准", "信贷扩张", "金融开放", "资本市场开放",
                "沪港通", "深港通", "monetary policy", "interest rate",
                "credit shock", "financial liberalization", "stock connect",
                "quantitative easing", "bank deregulation",
            ),
        ),
        "esg_disclosure": (
            "ESG Rating / Mandatory Disclosure",
            (
                "esg评级", "esg信息披露", "信息披露", "环境信息披露", "社会责任报告",
                "esg rating", "esg disclosure", "mandatory disclosure",
                "csr disclosure", "climate disclosure",
            ),
        ),
        "infrastructure_transport": (
            "Infrastructure / High-Speed Rail",
            (
                "高铁", "高速铁路", "交通基础设施", "高速公路", "地铁",
                "high-speed rail", "high speed rail", "hsr",
                "transport infrastructure", "highway",
            ),
        ),
        "antitrust_regulation": (
            "Antitrust / Market Regulation",
            (
                "反垄断", "公平竞争审查", "注册制", "退市制度", "知识产权保护",
                "antitrust", "competition policy", "ipo reform",
                "registration-based ipo", "intellectual property protection",
            ),
        ),
    },
    "Y": {
        "green_patent": (
            "Green Patents / Green Innovation",
            (
                "绿色专利", "绿色技术创新", "绿色创新", "绿色发明", "环保专利",
                "低碳专利", "低碳技术创新", "green patent", "green innovation",
                "green technology innovation", "eco-innovation",
                "environmental patent", "low-carbon innovation",
            ),
        ),
        "firm_innovation": (
            "Corporate Innovation / Patents",
            (
                "企业创新", "技术创新", "专利申请", "发明专利", "研发创新", "创新质量",
                "corporate innovation", "firm innovation", "patent",
                "technological innovation", "innovation quality", "r&d output",
            ),
        ),
        "tfp_productivity": (
            "Total Factor Productivity (TFP)",
            (
                "全要素生产率", "生产率", "劳动生产率", "tfp",
                "total factor productivity", "productivity",
            ),
        ),
        "carbon_emission": (
            "Carbon Emissions / Pollution Intensity",
            (
                "碳排放", "碳减排", "碳强度", "污染排放", "二氧化硫", "减排效应",
                "carbon emission", "co2 emission", "carbon intensity",
                "emission reduction", "pollution", "decarbonization",
            ),
        ),
        "firm_value_performance": (
            "Firm Value / Stock Return / ROA",
            (
                "企业价值", "股票收益", "股价", "托宾q", "经营绩效", "财务绩效",
                "盈利能力", "firm value", "tobin's q", "stock return",
                "asset pricing", "firm performance", "profitability", "roa",
            ),
        ),
        "financing_cost_debt": (
            "Cost of Capital / Bond Spread / Debt",
            (
                "融资成本", "债务融资", "债券利差", "信用利差", "股权融资", "银行信贷",
                "cost of debt", "cost of capital", "bond spread",
                "credit spread", "loan pricing", "bank lending",
            ),
        ),
        "investment_capex": (
            "Corporate Investment / Efficiency",
            (
                "投资效率", "资本支出", "固定资产投资", "企业投资", "并购",
                "investment efficiency", "capital expenditure", "capex",
                "corporate investment", "mergers and acquisitions", "m&a",
            ),
        ),
        "employment_labor": (
            "Employment / Labor Income Share",
            (
                "就业", "劳动力", "劳动收入份额", "工资", "人力资本结构",
                "employment", "labor share", "wages", "job creation",
                "labor demand", "workforce",
            ),
        ),
        "export_trade": (
            "Export Performance / Global Value Chain",
            (
                "出口", "出口质量", "全球价值链", "国际贸易", "对外直接投资", "ofdi",
                "export", "export quality", "global value chain", "gvc",
                "foreign direct investment", "fdi",
            ),
        ),
        "esg_performance": (
            "ESG Performance / Sustainability",
            (
                "esg表现", "esg评分", "环境绩效", "可持续发展",
                "esg performance", "esg score", "environmental performance",
                "sustainability performance",
            ),
        ),
        "risk_crash": (
            "Stock Crash Risk / Risk-Taking",
            (
                "股价崩盘风险", "风险承担", "违约风险", "系统性风险",
                "crash risk", "risk-taking", "risk taking", "default risk",
                "systemic risk", "volatility",
            ),
        ),
    },
    "I": {
        "did": (
            "Difference-in-Differences (DID / Policy Pilot)",
            (
                "双重差分", "倍差法", "多期did", "渐进did", "交错did", "准自然实验",
                "政策试点", "试点政策", "试点", "difference-in-differences",
                "difference in differences", "diff-in-diff", "staggered did",
                "twfe", "two-way fixed effects", "quasi-natural experiment",
                "natural experiment", "policy pilot", "ets pilot", " did ",
                "did模型", "did方法", "(did)",
            ),
        ),
        "psm_did": (
            "PSM-DID / Matched DID",
            (
                "倾向得分匹配", "psm-did", "psm did", "propensity score matching",
            ),
        ),
        "ddd": (
            "Triple Differences (DDD)",
            (
                "三重差分", "ddd", "triple difference", "triple-difference",
            ),
        ),
        "iv_2sls": (
            "Instrumental Variable (IV / 2SLS)",
            (
                "工具变量", "两阶段最小二乘", "2sls", "巴蒂克", "份额移动",
                "instrumental variable", "2sls", "shift-share", "bartik",
                "exogenous instrument",
            ),
        ),
        "rdd": (
            "Regression Discontinuity Design (RDD)",
            (
                "断点回归", "地理断点", "空间断点", "rdd",
                "regression discontinuity", "spatial discontinuity",
                "border discontinuity",
            ),
        ),
        "synthetic_control": (
            "Synthetic Control / SDID",
            (
                "合成控制", "合成双重差分", "synthetic control",
                "synthetic difference-in-differences", "sdid",
            ),
        ),
        "event_study": (
            "Event Study / Dynamic Effects",
            (
                "事件研究", "动态效应", "平行趋势", "event study",
                "dynamic effects", "parallel trends", "car",
            ),
        ),
        "structural_model": (
            "Structural Estimation / General Equilibrium",
            (
                "结构估计", "一般均衡", "dsge", "量化空间", "structural model",
                "structural estimation", "general equilibrium",
            ),
        ),
    },
    "S": {
        "china_a_share": (
            "Chinese A-Share Listed Firms",
            (
                "上市企业", "上市公司", "a股", "沪深a股", "中国上市", "上市工业企业",
                "chinese listed", "china a-share", "a-share", "listed firms",
                "listed companies", "listed enterprises", "chinese public firms",
                "csmar",
            ),
        ),
        "china_industrial": (
            "Chinese Industrial Enterprises Survey",
            (
                "工业企业", "规模以上工业", "工企数据", "制造业企业",
                "industrial enterprises", "chinese manufacturing",
                "annual survey of industrial firms", "asif",
            ),
        ),
        "china_city_province": (
            "Chinese Prefecture Cities / Provinces",
            (
                "地级市", "城市面板", "省级面板", "中国城市", "县域",
                "prefecture-level", "chinese cities", "provincial panel",
                "county-level", "city-level",
            ),
        ),
        "china_sme_unlisted": (
            "Chinese SMEs / Unlisted / Tax Survey Firms",
            (
                "中小企业", "非上市", "税收调查", "新三板", "专精特新",
                "unlisted firms", "small and medium", "smes", "tax survey",
            ),
        ),
        "heavy_polluting": (
            "Heavy-Polluting / Energy-Intensive Industries",
            (
                "重污染", "高耗能", "高排放", "电力行业",
                "heavy-polluting", "heavy polluting", "energy-intensive",
                "high-emission", "power sector",
            ),
        ),
        "us_compustat": (
            "US Public Firms (Compustat / CRSP)",
            (
                "compustat", "crsp", "u.s. firms", "us firms", "united states",
                "s&p 500", "american firms", "nyse", "nasdaq",
            ),
        ),
        "eu_ets_sample": (
            "European / EU ETS Firms",
            (
                "eu ets", "european union", "european firms", "欧盟碳市场", "欧盟",
            ),
        ),
        "cross_country": (
            "Cross-Country / Global Panel",
            (
                "跨国", "全球", "oecd", "cross-country", "global panel",
                "international sample",
            ),
        ),
    },
    "K": {
        "financing_constraint": (
            "Financing Constraints / Credit Access",
            (
                "融资约束", "信贷约束", "资金约束", "流动性约束", "信贷可得性",
                "financing constraint", "financial constraint",
                "credit constraint", "credit access", "liquidity constraint",
            ),
        ),
        "rd_investment": (
            "R&D Investment / Resource Allocation",
            (
                "研发投入", "研发支出", "研发强度", "创新投入",
                "r&d investment", "r&d spending", "r&d expenditure",
                "r&d intensity",
            ),
        ),
        "compliance_cost_porter": (
            "Compliance Cost / Porter Hypothesis",
            (
                "遵循成本", "合规成本", "波特假说", "倒逼机制", "成本压力",
                "compliance cost", "porter hypothesis", "cost pressure",
                "regulatory pressure",
            ),
        ),
        "corporate_governance": (
            "Corporate Governance / Agency / Executive Incentives",
            (
                "公司治理", "代理成本", "高管激励", "管理层短视", "内部控制", "绿色高管",
                "corporate governance", "agency cost", "executive incentive",
                "managerial myopia", "internal control", "board oversight",
            ),
        ),
        "information_asymmetry": (
            "Information Asymmetry / Analyst & Media Attention",
            (
                "信息不对称", "分析师关注", "媒体关注", "市场监督", "信息透明度",
                "information asymmetry", "analyst coverage", "media attention",
                "market discipline", "transparency",
            ),
        ),
        "supply_chain_spillover": (
            "Supply-Chain / Production Network Spillover",
            (
                "供应链", "产业链", "上下游", "客户集中度", "溢出效应", "同伴效应",
                "supply chain", "production network", "upstream", "downstream",
                "spillover", "peer effect",
            ),
        ),
        "government_subsidy": (
            "Government Subsidies / Fiscal Support",
            (
                "政府补助", "财政补贴", "环保补助", "研发补贴",
                "government subsidy", "government subsidies", "public subsidy",
                "fiscal support",
            ),
        ),
        "market_competition": (
            "Product Market Competition / Entry-Exit Reallocation",
            (
                "市场竞争", "行业竞争", "资源错配", "进入退出", "市场集中度",
                "market competition", "reallocation", "entry and exit",
                "misallocation", "market concentration",
            ),
        ),
        "human_capital": (
            "Human Capital / Green Talent Upgrading",
            (
                "人力资本", "研发人员", "技能结构", "人才引进",
                "human capital", "skilled labor", "talent", "r&d personnel",
            ),
        ),
    },
}


# ── Data Structures ──────────────────────────────────────────────────────────


@dataclass
class ResearchTuple:
    """Structured 5-tuple ``(T, Y, I, S, K)`` extracted from a research text."""

    T: str = ""
    Y: str = ""
    I: str = ""
    S: str = ""
    K: str = ""
    axis_concepts: dict[str, list[str]] = field(
        default_factory=lambda: {ax: [] for ax in AXES}
    )
    raw_text: str = ""

    def get_axis(self, axis: str) -> str:
        return getattr(self, axis, "")

    def specified_axes(self) -> list[str]:
        return [ax for ax in AXES if self.axis_concepts.get(ax)]

    def to_dict(self) -> dict[str, Any]:
        return {
            "T": self.T,
            "Y": self.Y,
            "I": self.I,
            "S": self.S,
            "K": self.K,
            "axis_concepts": {ax: list(self.axis_concepts.get(ax, [])) for ax in AXES},
        }


@dataclass
class PaperMatch:
    """Overlap assessment of a single corpus paper against the query."""

    title: str
    year: int | None
    venue: str
    venue_tier: str
    venue_weight: float
    doi: str
    extracted_tuple: ResearchTuple
    axis_scores: dict[str, float]
    tyis_overlap: float
    raw_overlap: float
    weighted_overlap: float
    text_similarity: float
    source: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "year": self.year,
            "venue": self.venue,
            "venue_tier": self.venue_tier,
            "venue_weight": self.venue_weight,
            "doi": self.doi,
            "tuple": self.extracted_tuple.to_dict(),
            "axis_scores": dict(self.axis_scores),
            "tyis_overlap": self.tyis_overlap,
            "raw_overlap": self.raw_overlap,
            "weighted_overlap": self.weighted_overlap,
            "text_similarity": self.text_similarity,
            "source": self.source,
        }


@dataclass
class AxisSaturation:
    """Corpus-level saturation statistics for a single axis in (T, Y, I, S, K)."""

    axis: str
    label: str
    query_value: str
    max_overlap: float
    top3_mean_overlap: float
    weighted_saturation: float
    saturated_paper_count: int
    status: str  # "red_ocean" | "amber" | "blue_ocean" | "unspecified"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class DifferentiationPivot:
    """Actionable Blue-Ocean differentiation pivot along (I', K', S')."""

    axis: str  # "I'" | "K'" | "S'"
    title: str
    saturated_baseline: str
    proposed_design: str
    rationale: str
    expected_novelty_gain: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class NoveltyReport:
    """Complete structured novelty & positioning analysis."""

    query: str
    query_tuple: ResearchTuple
    corpus_size: int
    tyis_overlap: float
    overall_saturation: float
    regime: str  # "red_ocean" | "moderate_overlap" | "blue_ocean"
    saturation_matrix: dict[str, AxisSaturation]
    closest_papers: list[PaperMatch]
    pivots: list[DifferentiationPivot]

    def to_dict(self) -> dict[str, Any]:
        return {
            "query": self.query,
            "query_tuple": self.query_tuple.to_dict(),
            "corpus_size": self.corpus_size,
            "tyis_overlap": self.tyis_overlap,
            "overall_saturation": self.overall_saturation,
            "regime": self.regime,
            "saturation_matrix": {
                ax: sat.to_dict() for ax, sat in self.saturation_matrix.items()
            },
            "closest_papers": [p.to_dict() for p in self.closest_papers],
            "pivots": [pv.to_dict() for pv in self.pivots],
        }


# ── Deterministic Offline 5-Tuple Extractor ──────────────────────────────────


def _match_axis_concepts(text: str, axis: str) -> list[str]:
    """Match canonical ontology concept IDs for ``axis`` in ``text``."""
    if not text:
        return []
    padded = f" {text.lower()} "
    matched: list[str] = []
    for concept_id, (_, patterns) in _ONTOLOGY[axis].items():
        for pat in patterns:
            if pat.lower() in padded:
                matched.append(concept_id)
                break
    return matched


def _format_concept_labels(axis: str, concept_ids: list[str]) -> str:
    if not concept_ids:
        return ""
    labels = [_ONTOLOGY[axis][cid][0] for cid in concept_ids if cid in _ONTOLOGY[axis]]
    return "; ".join(labels)


def extract_research_tuple(
    text: str = "",
    *,
    title: str = "",
    abstract: str = "",
) -> ResearchTuple:
    """Extract a deterministic bilingual ``ResearchTuple(T, Y, I, S, K)`` offline.

    Accepts either a single ``text`` (e.g. a research idea/topic) or a paper's
    ``title`` + ``abstract`` (or all three).
    """
    combined = " ".join(part.strip() for part in (text, title, abstract) if part and part.strip())
    axis_concepts: dict[str, list[str]] = {}
    for ax in AXES:
        axis_concepts[ax] = _match_axis_concepts(combined, ax)

    return ResearchTuple(
        T=_format_concept_labels("T", axis_concepts["T"]),
        Y=_format_concept_labels("Y", axis_concepts["Y"]),
        I=_format_concept_labels("I", axis_concepts["I"]),
        S=_format_concept_labels("S", axis_concepts["S"]),
        K=_format_concept_labels("K", axis_concepts["K"]),
        axis_concepts=axis_concepts,
        raw_text=combined,
    )


# ── Structured Novelty Engine ────────────────────────────────────────────────

_DEFAULT_AXIS_WEIGHTS: dict[str, float] = {
    "T": 0.28,
    "Y": 0.28,
    "I": 0.18,
    "S": 0.16,
    "K": 0.10,
}

_TYIS_WEIGHTS: dict[str, float] = {
    "T": 0.31,
    "Y": 0.31,
    "I": 0.20,
    "S": 0.18,
}


class StructuredNoveltyEngine:
    """Multi-Axis ``(T, Y, I, S, K)`` Saturation & Positioning Engine.

    Operates 100% deterministically offline (zero LLM keys required).
    """

    def __init__(
        self,
        axis_weights: dict[str, float] | None = None,
        extra_top_journals: list[str] | None = None,
        max_closest_papers: int = 8,
    ):
        self.axis_weights = dict(axis_weights or _DEFAULT_AXIS_WEIGHTS)
        self.extra_top_journals = list(extra_top_journals or [])
        self.max_closest_papers = max(5, int(max_closest_papers))

    def normalize_corpus_item(self, item: dict[str, Any]) -> dict[str, Any]:
        """Normalize a Semantic Scholar / OpenAlex / custom paper dict."""
        title = str(item.get("title") or "").strip()
        year = item.get("year") or item.get("publication_year")
        venue = str(item.get("venue") or "").strip()
        if not venue and isinstance(item.get("primary_location"), dict):
            src = (item.get("primary_location") or {}).get("source") or {}
            if isinstance(src, dict):
                venue = str(src.get("display_name") or "").strip()

        raw_abs = item.get("abstract")
        if isinstance(raw_abs, dict):
            abstract = reconstruct_openalex_abstract(raw_abs)
        elif isinstance(raw_abs, str) and raw_abs.strip():
            abstract = raw_abs.strip()
        else:
            abstract = reconstruct_openalex_abstract(item.get("abstract_inverted_index"))

        doi = ""
        ext = item.get("externalIds") or item.get("external_ids") or {}
        if isinstance(ext, dict):
            doi = str(ext.get("DOI") or ext.get("doi") or "").strip()
        doi = doi or str(item.get("doi") or "").strip()
        if doi.startswith("https://doi.org/"):
            doi = doi.replace("https://doi.org/", "", 1)

        return {
            "title": title,
            "year": year,
            "venue": venue,
            "abstract": abstract,
            "doi": doi,
            "source": str(item.get("source") or ""),
        }

    def _axis_overlap(
        self,
        axis: str,
        q_tuple: ResearchTuple,
        p_tuple: ResearchTuple,
        text_sim: float,
    ) -> float:
        q_concepts = set(q_tuple.axis_concepts.get(axis, []))
        p_concepts = set(p_tuple.axis_concepts.get(axis, []))

        if q_concepts and p_concepts:
            inter = len(q_concepts & p_concepts)
            if inter > 0:
                containment = inter / min(len(q_concepts), len(p_concepts))
                jaccard = inter / len(q_concepts | p_concepts)
                concept_score = 0.70 * containment + 0.30 * jaccard
                # Blend lightly with text similarity while preserving strong
                # cross-lingual concept overlap (e.g. ZH query vs EN paper).
                return round(min(1.0, max(concept_score, 0.85 * concept_score + 0.15 * text_sim)), 4)
            # Both specify this axis, but different concepts -> low overlap
            return round(min(0.25, 0.35 * text_sim), 4)

        if q_concepts and not p_concepts:
            # Query specifies axis, paper does not mention it explicitly
            return round(min(0.30, 0.40 * text_sim), 4)

        if not q_concepts and p_concepts:
            # Query did not specify this axis (e.g. K is open) -> unsaturated
            return 0.0

        # Neither side matched ontology for this axis -> fall back to text similarity
        # only for core axes (T, Y) when topic is outside the ontology.
        if axis in ("T", "Y"):
            return round(text_sim, 4)
        return 0.0

    def score_paper(
        self,
        query: str,
        q_tuple: ResearchTuple,
        paper: dict[str, Any],
    ) -> PaperMatch:
        """Score a single corpus paper against ``(query, q_tuple)``."""
        norm = self.normalize_corpus_item(paper)
        blob = f"{norm['title']} {norm['abstract']}".strip()
        p_tuple = extract_research_tuple(title=norm["title"], abstract=norm["abstract"])
        text_sim = bilingual_token_similarity(query, blob)

        axis_scores: dict[str, float] = {
            ax: self._axis_overlap(ax, q_tuple, p_tuple, text_sim) for ax in AXES
        }

        # Compute (T, Y, I, S) overlap over axes relevant to the query
        tyis_active = [ax for ax in ("T", "Y", "I", "S") if q_tuple.axis_concepts.get(ax)]
        if tyis_active:
            w_sum = sum(_TYIS_WEIGHTS[ax] for ax in tyis_active)
            tyis_overlap = sum(_TYIS_WEIGHTS[ax] * axis_scores[ax] for ax in tyis_active) / w_sum
        else:
            # Fallback for topics outside the ontology: rely on bilingual text similarity
            tyis_overlap = text_sim

        # Compute overall 5-axis overlap
        active_all = [ax for ax in AXES if q_tuple.axis_concepts.get(ax)]
        if active_all:
            w_all = sum(self.axis_weights.get(ax, 0.2) for ax in active_all)
            structured_raw = (
                sum(self.axis_weights.get(ax, 0.2) * axis_scores[ax] for ax in active_all) / w_all
            )
            # Combine structured tuple overlap with bilingual text similarity
            raw_overlap = max(structured_raw, 0.70 * structured_raw + 0.30 * text_sim)
        else:
            raw_overlap = text_sim

        venue_tier, venue_weight = classify_venue_tier(
            norm["venue"], extra_top_journals=self.extra_top_journals
        )
        # Apply venue-tier multiplier (capped at 1.0)
        weighted_overlap = min(1.0, raw_overlap * venue_weight)

        return PaperMatch(
            title=norm["title"],
            year=norm["year"],
            venue=norm["venue"],
            venue_tier=venue_tier,
            venue_weight=venue_weight,
            doi=norm["doi"],
            extracted_tuple=p_tuple,
            axis_scores=axis_scores,
            tyis_overlap=round(min(1.0, tyis_overlap), 4),
            raw_overlap=round(min(1.0, raw_overlap), 4),
            weighted_overlap=round(weighted_overlap, 4),
            text_similarity=round(text_sim, 4),
            source=norm["source"],
        )

    def analyze(
        self,
        query: str,
        papers: list[dict[str, Any]],
        *,
        query_tuple: ResearchTuple | None = None,
    ) -> NoveltyReport:
        """Run full 5-tuple saturation & positioning analysis against ``papers``."""
        q_tuple = query_tuple or extract_research_tuple(query)
        matches = [self.score_paper(query, q_tuple, p) for p in papers]
        matches.sort(
            key=lambda m: (m.weighted_overlap, m.tyis_overlap, m.text_similarity),
            reverse=True,
        )

        # Build Multi-Axis Saturation Matrix
        saturation_matrix: dict[str, AxisSaturation] = {}
        for ax in AXES:
            scores = sorted((m.axis_scores[ax] for m in matches), reverse=True)
            weighted_scores = sorted(
                (min(1.0, m.axis_scores[ax] * m.venue_weight) for m in matches),
                reverse=True,
            )
            max_ov = scores[0] if scores else 0.0
            top3_mean = sum(scores[:3]) / len(scores[:3]) if scores else 0.0
            weighted_sat = (
                sum(weighted_scores[:3]) / len(weighted_scores[:3]) if weighted_scores else 0.0
            )
            sat_count = sum(1 for s in scores if s >= 0.60)

            q_val = q_tuple.get_axis(ax)
            if not q_val and ax in ("I", "S", "K") and max_ov == 0.0:
                status = "unspecified"
            elif max_ov >= 0.70 or weighted_sat >= 0.70:
                status = "red_ocean"
            elif max_ov >= 0.40:
                status = "amber"
            else:
                status = "blue_ocean"

            saturation_matrix[ax] = AxisSaturation(
                axis=ax,
                label=AXIS_LABELS[ax],
                query_value=q_val or "(unspecified / open)",
                max_overlap=round(max_ov, 4),
                top3_mean_overlap=round(top3_mean, 4),
                weighted_saturation=round(weighted_sat, 4),
                saturated_paper_count=sat_count,
                status=status,
            )

        tyis_overlap = max((m.tyis_overlap for m in matches), default=0.0)
        overall_saturation = max((m.weighted_overlap for m in matches), default=0.0)

        if tyis_overlap >= 0.70 or overall_saturation >= 0.65:
            regime = "red_ocean"
        elif tyis_overlap >= 0.35 or overall_saturation >= 0.35:
            regime = "moderate_overlap"
        else:
            regime = "blue_ocean"

        closest = matches[: self.max_closest_papers]
        pivots = self._generate_pivots(q_tuple, saturation_matrix, closest)

        return NoveltyReport(
            query=query,
            query_tuple=q_tuple,
            corpus_size=len(papers),
            tyis_overlap=round(tyis_overlap, 4),
            overall_saturation=round(overall_saturation, 4),
            regime=regime,
            saturation_matrix=saturation_matrix,
            closest_papers=closest,
            pivots=pivots,
        )

    def _generate_pivots(
        self,
        q_tuple: ResearchTuple,
        matrix: dict[str, AxisSaturation],
        closest: list[PaperMatch],
    ) -> list[DifferentiationPivot]:
        """Generate ≥3 grounded Blue-Ocean differentiation pivots along (I', K', S')."""
        covered_i: set[str] = set()
        covered_k: set[str] = set()
        covered_s: set[str] = set()
        for pm in closest:
            covered_i.update(pm.extracted_tuple.axis_concepts.get("I", []))
            covered_k.update(pm.extracted_tuple.axis_concepts.get("K", []))
            covered_s.update(pm.extracted_tuple.axis_concepts.get("S", []))

        t_desc = q_tuple.T or "the focal treatment"
        y_desc = q_tuple.Y or "the focal outcome"

        pivots: list[DifferentiationPivot] = []

        # 1. Identification Pivot I'
        if "did" in covered_i or "did" in q_tuple.axis_concepts.get("I", []):
            i_baseline = "Standard TWFE / staggered DID on policy pilot"
            if "rdd" not in covered_i:
                i_title = "Spatial Border RDD + Heterogeneous-Robust Staggered DID (CS/SA)"
                i_design = (
                    "Combine Callaway & Sant'Anna (2021) / Sun & Abraham (2021) group-time ATT "
                    "with a geographic border discontinuity (plants/firms within 50km of pilot "
                    "provincial borders) and continuous treatment intensity (actual quota tightness "
                    "or carbon price volatility) instead of a binary pilot dummy."
                )
            else:
                i_title = "Shift-Share (Bartik) IV + Continuous Treatment Intensity DID"
                i_design = (
                    "Construct a Bartik-style exposure instrument interacting pre-policy industry "
                    "energy intensity with exogenous carbon allowance tightening, paired with "
                    "Rambachan-Roth honest pre-trend sensitivity bounds."
                )
        elif "iv_2sls" in covered_i:
            i_baseline = "Cross-sectional / panel IV-2SLS"
            i_title = "Quasi-Experimental Triple-Differences (DDD) + Event-Study Dynamics"
            i_design = (
                "Exploit an exogenous regulatory threshold combined with pre-determined firm "
                "exposure in a DDD specification with firm×year and industry×year fixed effects."
            )
        else:
            i_baseline = matrix["I"].query_value
            i_title = "Modern Staggered DID + Shift-Share IV Triangulation"
            i_design = (
                "Triangulate causal identification via Callaway-Sant'Anna staggered DID "
                "alongside an exogenous exposure IV and Rambachan-Roth pre-trend bounds."
            )

        pivots.append(
            DifferentiationPivot(
                axis="I'",
                title=i_title,
                saturated_baseline=i_baseline,
                proposed_design=i_design,
                rationale=(
                    f"Existing studies on {t_desc} -> {y_desc} heavily concentrate on "
                    f"{i_baseline} (axis saturation={matrix['I'].max_overlap:.2f}); "
                    "upgrading identification eliminates TWFE negative-weight bias and "
                    "selection-into-pilot concerns."
                ),
                expected_novelty_gain="High — resolves top-journal referee objections on parallel trends & heterogeneous treatment timing.",
            )
        )

        # 2. Mechanism Pivot K' (pick uncovered channels grounded in corpus gaps)
        k_candidates: list[tuple[str, str, str]] = [
            (
                "supply_chain_spillover",
                "Supply-Chain Upstream/Downstream Spillover & Production Network Propagation",
                "Test whether treated firms transmit compliance incentives to non-pilot suppliers "
                "and customers via procurement contracts and vertical patent co-citation networks.",
            ),
            (
                "corporate_governance",
                "Executive Green-Pay Incentives & Internal Capital Market Reallocation",
                "Measure whether policy shocks alter CEO ESG-linked compensation, board green "
                "expertise, and within-conglomerate R&D capital reallocation across subsidiaries.",
            ),
            (
                "market_competition",
                "Entry-Exit Selection vs. Incumbent Upgrading & Radical vs. Strategic Patents",
                "Decompose aggregate innovation into citation-weighted radical green breakthroughs "
                "versus strategic low-quality utility-model filings, and separate incumbent upgrading "
                "from market reallocation.",
            ),
            (
                "financing_constraint",
                "Green Debt Contracting & Transition-Risk Pricing Channel",
                "Link policy exposure to green bond spreads, bank loan covenants, and collateral "
                "valuation shocks to separate financing-cost relief from compliance cost pressure.",
            ),
            (
                "human_capital",
                "Green Inventor Mobility & R&D Talent Reallocation Channel",
                "Track inventor-level patent histories to distinguish hiring of external green "
                "inventors from internal retraining of existing R&D teams.",
            ),
        ]

        chosen_k = None
        for cid, title, design in k_candidates:
            if cid not in covered_k:
                chosen_k = (cid, title, design)
                break
        if chosen_k is None:
            chosen_k = k_candidates[0]

        covered_k_labels = _format_concept_labels("K", sorted(covered_k)) or "generic R&D / financing channels"
        pivots.append(
            DifferentiationPivot(
                axis="K'",
                title=chosen_k[1],
                saturated_baseline=covered_k_labels,
                proposed_design=chosen_k[2],
                rationale=(
                    f"Closest papers already examine {covered_k_labels}; introducing "
                    f"{chosen_k[1]} provides an orthogonal, testable economic mechanism "
                    "distinct from standard single-channel mediation."
                ),
                expected_novelty_gain="High — opens a distinct theoretical channel with clean cross-sectional heterogeneity tests.",
            )
        )

        # 3. Sample / Context Pivot S'
        s_candidates: list[tuple[str, str, str]] = [
            (
                "china_sme_unlisted",
                "Unlisted SMEs / National Tax Survey & Plant-Level Microdata",
                "Move beyond saturated A-share listed firms to unlisted manufacturing firms "
                "(National Tax Survey / subsidiary-level emission-patent matched panel) where "
                "financing frictions and leakage margins are sharpest.",
            ),
            (
                "heavy_polluting",
                "Granular Installation/Plant-Level & Customs HS-Product Matched Sample",
                "Match firm-level patent IPC green codes with customs HS8 green product exports "
                "and facility-level emissions to separate domestic abatement from pollution haven leakage.",
            ),
            (
                "cross_country",
                "Cross-Jurisdiction Comparative Panel (China ETS vs. EU ETS / Regional Markets)",
                "Contrast intensity-based allowance allocation (China ETS) against absolute-cap "
                "systems (EU ETS) to identify institutional design heterogeneity.",
            ),
        ]

        chosen_s = None
        for cid, title, design in s_candidates:
            if cid not in covered_s:
                chosen_s = (cid, title, design)
                break
        if chosen_s is None:
            chosen_s = s_candidates[0]

        covered_s_labels = _format_concept_labels("S", sorted(covered_s)) or (matrix["S"].query_value)
        pivots.append(
            DifferentiationPivot(
                axis="S'",
                title=chosen_s[1],
                saturated_baseline=covered_s_labels,
                proposed_design=chosen_s[2],
                rationale=(
                    f"The existing literature is concentrated in {covered_s_labels} "
                    f"(axis saturation={matrix['S'].max_overlap:.2f}); shifting to "
                    f"{chosen_s[1]} mitigates listed-firm selection bias and unlocks richer "
                    "within-firm variation."
                ),
                expected_novelty_gain="Medium-High — strong empirical contribution via newly matched microdata.",
            )
        )

        return pivots

    # ── Export Helpers ───────────────────────────────────────────────────────

    @staticmethod
    def export_matrix_json(report: NoveltyReport, path: str | Path) -> Path:
        """Write ``novelty_matrix.json`` to ``path``."""
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(
            json.dumps(report.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return out

    @staticmethod
    def render_positioning_markdown(report: NoveltyReport) -> str:
        """Render publication-ready ``NOVELTY_POSITIONING.md`` content."""
        regime_badge = {
            "red_ocean": "RED OCEAN (High Saturation — Differentiation Required)",
            "moderate_overlap": "AMBER (Moderate Overlap — Targeted Positioning Recommended)",
            "blue_ocean": "BLUE OCEAN (Low Saturation — Strong Novelty Window)",
        }.get(report.regime, report.regime)

        lines: list[str] = [
            "# Novelty & Positioning Analysis (`NOVELTY_POSITIONING.md`)",
            "",
            f"- **Research Topic**: {report.query}",
            f"- **Regime Verdict**: **{regime_badge}**",
            f"- **Corpus Evaluated**: {report.corpus_size} candidate papers",
            f"- **(T, Y, I, S) Overlap Score**: `{report.tyis_overlap:.3f}`",
            f"- **Venue-Weighted Saturation Score**: `{report.overall_saturation:.3f}`",
            "",
            "## 1. Extracted 5-Tuple `(T, Y, I, S, K)`",
            "",
            "| Axis | Dimension | Extracted Concept |",
            "|------|-----------|-------------------|",
        ]
        for ax in AXES:
            val = report.query_tuple.get_axis(ax) or "*(unspecified / open)*"
            lines.append(f"| **{ax}** | {AXIS_LABELS[ax]} | {val} |")

        lines += [
            "",
            "## 2. Multi-Axis Saturation Matrix",
            "",
            "| Axis | Dimension | Max Overlap | Top-3 Mean | Venue-Weighted Saturation | Saturated Papers (>=0.60) | Status |",
            "|------|-----------|------------:|-----------:|--------------------------:|--------------------------:|--------|",
        ]
        for ax in AXES:
            sat = report.saturation_matrix[ax]
            lines.append(
                f"| **{ax}** | {sat.label} | {sat.max_overlap:.2f} | "
                f"{sat.top3_mean_overlap:.2f} | {sat.weighted_saturation:.2f} | "
                f"{sat.saturated_paper_count} | `{sat.status}` |"
            )

        lines += [
            "",
            "## 3. Positioning Table: Our Paper vs. Closest Literature",
            "",
            "| Paper | Year | Venue (Tier) | T | Y | I | S | K | (T,Y,I,S) Overlap | Weighted Overlap |",
            "|-------|------|--------------|---|---|---|---|---|------------------:|-----------------:|",
            (
                f"| **Our Paper (Proposed)** | — | Target | "
                f"{report.query_tuple.T or '—'} | {report.query_tuple.Y or '—'} | "
                f"{report.query_tuple.I or '—'} | {report.query_tuple.S or '—'} | "
                f"{report.query_tuple.K or '*(Open Pivot)*'} | — | — |"
            ),
        ]

        for pm in report.closest_papers[:8]:
            tier_lbl = VENUE_TIER_LABELS.get(pm.venue_tier, pm.venue_tier)
            venue_str = f"{pm.venue or 'N/A'} ({tier_lbl})"
            t_str = (pm.extracted_tuple.T or "—")[:45]
            y_str = (pm.extracted_tuple.Y or "—")[:45]
            i_str = (pm.extracted_tuple.I or "—")[:35]
            s_str = (pm.extracted_tuple.S or "—")[:35]
            k_str = (pm.extracted_tuple.K or "—")[:35]
            title_clean = pm.title.replace("|", "/").strip()[:70]
            lines.append(
                f"| {title_clean} | {pm.year or 'N/A'} | {venue_str.replace('|', '/')} | "
                f"{t_str} | {y_str} | {i_str} | {s_str} | {k_str} | "
                f"{pm.tyis_overlap:.2f} | {pm.weighted_overlap:.2f} |"
            )

        lines += [
            "",
            "## 4. Grounded Blue-Ocean Differentiation Pivots `(I', K', S')`",
            "",
        ]
        for idx, pv in enumerate(report.pivots, 1):
            lines += [
                f"### Pivot {idx} (`{pv.axis}`): {pv.title}",
                f"- **Saturated Baseline**: {pv.saturated_baseline}",
                f"- **Proposed Design**: {pv.proposed_design}",
                f"- **Rationale**: {pv.rationale}",
                f"- **Expected Novelty Gain**: {pv.expected_novelty_gain}",
                "",
            ]

        return "\n".join(lines).rstrip() + "\n"

    @classmethod
    def export_positioning_md(cls, report: NoveltyReport, path: str | Path) -> Path:
        """Write ``NOVELTY_POSITIONING.md`` to ``path``."""
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(cls.render_positioning_markdown(report), encoding="utf-8")
        return out

    def export_artifacts(
        self,
        report: NoveltyReport,
        output_dir: str | Path,
    ) -> dict[str, Path]:
        """Export both ``novelty_matrix.json`` and ``NOVELTY_POSITIONING.md``."""
        out_dir = Path(output_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        matrix_path = self.export_matrix_json(report, out_dir / "novelty_matrix.json")
        md_path = self.export_positioning_md(report, out_dir / "NOVELTY_POSITIONING.md")
        return {
            "novelty_matrix_json": matrix_path,
            "novelty_positioning_md": md_path,
        }
