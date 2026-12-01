"""
text_data_pipeline.py — 金融文本数据管道

从多个来源获取金融文本数据：
1. 年报/半年报原文（巨潮资讯网）
2. 公司公告原文（巨潮资讯网）
3. 研报原文（东方财富/同花顺）
4. 电话会纪要（业绩说明会文字实录）
5. 政策文件全文
6. 新闻文章

文本处理：
- 情感分析（中文金融词汇）
- 语调分析（正面/负面/中性词）
- 关键信息披露提取
- 结构化数据提取（财务数字/日期/承诺）
"""

from __future__ import annotations

__all__ = [
    "TextSource",
    "TextRecord",
    "SentimentAnalyzer",
    "EconomicAnnotation",
    "ECONOMIC_VARIABLE_RUBRICS",
    "annotate_economic_variable",
    "batch_annotate_economic_variable",
]

import json
import logging
import re
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, Sequence
if TYPE_CHECKING:
    import requests

logger = logging.getLogger(__name__)

try:
    import requests
    _HAS_REQUESTS = True
except ImportError:
    _HAS_REQUESTS = False

try:
    from bs4 import BeautifulSoup
    _HAS_BS4 = True
except ImportError:
    _HAS_BS4 = False


class TextSource(str, Enum):
    """文本来源。"""
    ANNUAL_REPORT = "annual_report"           # 年报
    HALF_YEAR_REPORT = "half_year_report"   # 半年报
    QUARTERLY_REPORT = "quarterly_report"   # 季报
    PROSPECTUS = "prospectus"               # 招股说明书
    ANNOUNCEMENT = "announcement"           # 临时公告
    EARNINGS_CALL = "earnings_call"         # 业绩说明会
    RESEARCH_REPORT = "research_report"      # 研报
    POLICY_DOCUMENT = "policy_document"     # 政策文件
    NEWS = "news"                           # 新闻
    WEIBO = "weibo"                         # 社交媒体


@dataclass
class TextRecord:
    """单条文本记录。"""
    source_type: TextSource
    source_url: str | None
    title: str
    content: str
    publish_date: str | None
    company: str | None        # 公司名称
    ts_code: str | None       # A股代码
    word_count: int
    extracted_entities: dict = field(default_factory=dict)  # 提取的实体
    sentiment_scores: dict = field(default_factory=dict)   # 情感分数
    key_disclosures: list[str] = field(default_factory=list)  # 关键信息披露
    metadata: dict = field(default_factory=dict)


# ─── 情感词典 ────────────────────────────────────────────────────────────────

POSITIVE_WORDS = {
    # 财务表现
    "增长", "提升", "提高", "增长", "强劲", "稳健", "超预期",
    "创新高", "突破", "大幅增长", "显著增长", "快速增长",
    "扭亏为盈", "盈利", "利润增长", "营收增长", "市场份额提升",
    # 战略
    "战略布局", "转型升级", "深化改革", "高质量发展",
    "行业领先", "竞争优势", "核心竞争力", "护城河",
    # 合作
    "战略合作", "强强联合", "生态合作", "伙伴关系",
    # 研发
    "研发投入", "技术创新", "专利", "核心专利", "技术突破",
    # 运营
    "降本增效", "效率提升", "运营优化", "成本控制",
}

NEGATIVE_WORDS = {
    # 财务风险
    "亏损", "下降", "减少", "下滑", "放缓", "负增长",
    "不及预期", "低于预期", "风险", "不确定性",
    "债务风险", "流动性风险", "信用风险", "经营风险",
    "商誉减值", "资产减值", "计提减值", "亏损风险",
    # 经营问题
    "诉讼", "仲裁", "处罚", "监管", "整改",
    "竞争加剧", "价格战", "毛利率下降", "市场份额下滑",
    # 宏观风险
    "外部冲击", "贸易摩擦", "政策变化", "监管趋严",
    "行业下行", "需求疲软", "供给过剩",
    "技术迭代", "替代风险", "颠覆性风险",
}

UNCERTAINTY_WORDS = {
    "可能", "或将", "也许", "似乎", "预计", "预期",
    "计划", "拟", "将", "未来", "展望", "规划",
    "存在不确定性", "风险因素", "可能影响", "有待观察",
    "取决于", "视", "取决于", "依", "依据",
}

FINANCIAL_MENTIONS = {
    # 业绩承诺
    "业绩承诺", "对赌协议", "盈利预测", "业绩目标",
    # 并购
    "并购重组", "收购", "资产重组", "股权转让",
    "商誉", "溢价收购", "估值调整",
    # 融资
    "定增", "配股", "发债", "可转债", "再融资",
    "IPO", "上市", "科创板", "创业板",
    # 分红
    "分红", "派息", "送股", "转增", "现金分红",
    # 高管变动
    "辞职", "离任", "换届", "任命", "新任",
    "董事长", "总经理", "高管", "核心人员",
}


# ─── 情感分析器 ──────────────────────────────────────────────────────────────

class SentimentAnalyzer:
    """基于词典的金融文本情感分析器。"""

    def __init__(self):
        self.positive_set = set(POSITIVE_WORDS)
        self.negative_set = set(NEGATIVE_WORDS)
        self.uncertainty_set = set(UNCERTAINTY_WORDS)
        self.financial_set = set(FINANCIAL_MENTIONS)

    @staticmethod
    def _count_lexicon_matches(clauses: list[str], word_set: set[str]) -> int:
        """在未分词的中文子句中按最长词优先统计词典命中次数。"""
        if not clauses or not word_set:
            return 0
        ordered_terms = sorted((w for w in word_set if w), key=len, reverse=True)
        if not ordered_terms:
            return 0
        pattern = re.compile("|".join(re.escape(term) for term in ordered_terms))
        return sum(len(pattern.findall(clause)) for clause in clauses)

    def analyze(self, text: str) -> dict:
        """分析文本情感。"""
        clauses = re.findall(r"[\u4e00-\u9fff]+", text)
        total = max(len(clauses), 1)

        pos_count = self._count_lexicon_matches(clauses, self.positive_set)
        neg_count = self._count_lexicon_matches(clauses, self.negative_set)
        unc_count = self._count_lexicon_matches(clauses, self.uncertainty_set)
        fin_count = self._count_lexicon_matches(clauses, self.financial_set)

        # 提取含关键词的句子
        pos_sentences = self._extract_sentences_with(text, self.positive_set)
        neg_sentences = self._extract_sentences_with(text, self.negative_set)
        unc_sentences = self._extract_sentences_with(text, self.uncertainty_set)
        fin_sentences = self._extract_sentences_with(text, self.financial_set)

        # 综合情感分数 [-1, 1]（分母取词典命中数与子句数的较大值，保证严格有界）
        denom = max(pos_count + neg_count, total)
        sentiment = max(-1.0, min(1.0, (pos_count - neg_count) / denom))
        uncertainty_ratio = unc_count / total

        return {
            "sentiment_score": round(sentiment, 4),   # -1 到 1
            "sentiment_label": "positive" if sentiment > 0.05 else "negative" if sentiment < -0.05 else "neutral",
            "positive_ratio": round(pos_count / total, 4),
            "negative_ratio": round(neg_count / total, 4),
            "uncertainty_ratio": round(uncertainty_ratio, 4),
            "financial_density": round(fin_count / total, 4),
            "word_count": total,
            "positive_count": pos_count,
            "negative_count": neg_count,
            "uncertainty_count": unc_count,
            "positive_highlights": pos_sentences[:5],
            "negative_highlights": neg_sentences[:5],
            "uncertainty_highlights": unc_sentences[:5],
            "key_disclosure_highlights": fin_sentences[:5],
        }

    def _extract_sentences_with(self, text: str, word_set: set) -> list[str]:
        """提取包含关键词的句子。"""
        sentences = re.split(r"[。！？；]", text)
        matched = []
        for sent in sentences:
            for kw in word_set:
                if kw in sent:
                    matched.append(sent.strip()[:200])
                    break
        return matched


# ─── 文本提取器 ──────────────────────────────────────────────────────────────

class TextExtractor:
    """从各类来源提取结构化文本。"""

    def extract_financial_numbers(self, text: str) -> dict:
        """提取文本中的财务数字。"""
        patterns = {
            "营收": r"(?:营业收入|营收)[:：]?\s*([\d,，.]+)\s*(?:亿|万|元)?",
            "净利润": r"(?:净利润|归母净利润)[:：]?\s*([\d,，.+-]+)\s*(?:亿|万|元)?",
            "总资产": r"总资产[:：]?\s*([\d,，.]+)\s*(?:亿|万|元)?",
            "毛利率": r"毛利率[:：]?\s*([\d,，.]+)%",
            "ROE": r"ROE[:：]?\s*([\d,，.]+)%",
        }

        results = {}
        for name, pattern in patterns.items():
            matches = re.findall(pattern, text)
            if matches:
                results[name] = matches[0]

        return results

    def extract_dates(self, text: str) -> list[str]:
        """提取文本中的日期。"""
        patterns = [
            r"\d{4}年\d{1,2}月\d{1,2}日",
            r"\d{4}-\d{2}-\d{2}",
            r"\d{4}/\d{2}/\d{2}",
        ]
        dates = []
        for p in patterns:
            dates.extend(re.findall(p, text))
        return list(dict.fromkeys(dates))

    def extract_commitments(self, text: str) -> list[str]:
        """提取管理层承诺。"""
        patterns = [
            r"将[^\n。]{5,30}",
            r"承诺[^\n。]{5,50}",
            r"计划[^\n。]{5,50}",
            r"预计[^\n。]{5,50}",
            r"拟[^\n。]{5,50}",
            r"预计[^\n。]{5,30}",
        ]
        commitments = []
        for p in patterns:
            matches = re.findall(p, text)
            commitments.extend(matches)
        return commitments[:10]  # 最多10条

    def extract_key_metrics(self, text: str) -> dict:
        """提取关键财务指标（简化版）。"""
        metrics = {}

        # 增长率
        growth_patterns = [
            (r"(?:同比|YoY)[:：]?\s*([+-]?\d+\.?\d*)%", "yoy_growth"),
            (r"(?:环比|QoQ)[:：]?\s*([+-]?\d+\.?\d*)%", "qoq_growth"),
            (r"(?:同比增长|increase)[:：]?\s*([+-]?\d+\.?\d*)%", "yoy_growth"),
        ]
        for pattern, name in growth_patterns:
            m = re.search(pattern, text)
            if m:
                try:
                    metrics[name] = float(m.group(1))
                except ValueError:
                    logger.debug("Failed to parse growth metric %s from %r", name, m.group(1))

        return metrics


# ─── Web Scraper ────────────────────────────────────────────────────────────

class TextScraper:
    """网页文本抓取器。"""

    def __init__(self, session: "requests.Session | None" = None):
        self.session = session or (requests.Session() if _HAS_REQUESTS else None)
        if self.session is not None:
            self.session.headers.update({
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        })

    def fetch_page(self, url: str, timeout: int = 15) -> str | None:
        """获取网页内容。"""
        if not self.session:
            return None
        try:
            r = self.session.get(url, timeout=timeout)
            r.raise_for_status()
            if _HAS_BS4:
                soup = BeautifulSoup(r.text, "html.parser")
                # 移除脚本和样式
                for tag in soup(["script", "style", "nav", "header", "footer"]):
                    tag.decompose()
                return soup.get_text(separator="\n", strip=True)
            return r.text
        except Exception as e:
            logger.warning(f"Failed to fetch {url}: {e}")
            return None

    def fetch_cninfo_annual_report(self, company_name: str, year: int) -> TextRecord | None:
        """从巨潮资讯网抓取年报。"""
        # 巨潮资讯年报搜索URL
        search_url = f"http://www.cninfo.com.cn/new/fulltextSearch/full?searchkey={company_name}+{year}年报&sdate=&edate=&isfulltext=false&sortName=nothing&stockCode=&pageNo=1&pageSize=5"
        if not self.session:
            return None
        try:
            r = self.session.get(search_url, timeout=10)
            data = r.json()
            announcements = data.get("announcements", [])
            if not announcements:
                return None

            # 找到年报
            for ann in announcements:
                if f"{year}" in ann.get("announcementTitle", "") and "年报" in ann.get("announcementTitle", ""):
                    return TextRecord(
                        source_type=TextSource.ANNUAL_REPORT,
                        source_url=f"http://www.cninfo.com.cn/new/disclosure/detail?announcementTime={ann.get('announcementTime', '')}",
                        title=ann.get("announcementTitle", ""),
                        content="[需下载PDF后解析]",  # 年报PDF需要单独处理
                        publish_date=ann.get("announcementTime", ""),
                        company=company_name,
                        ts_code=ann.get("secCode", ""),
                        word_count=0,
                        metadata={"cninfo_id": ann.get("announcementId", "")},
                    )
        except Exception as e:
            logger.warning(f"cninfo fetch failed: {e}")
        return None

    def fetch_policy_document(self, url: str) -> TextRecord | None:
        """抓取政策文件全文。"""
        content = self.fetch_page(url)
        if not content:
            return None

        # 简单提取正文
        lines = content.split("\n")
        body_lines = [l for l in lines if len(l) > 50][:500]
        body = "\n".join(body_lines)

        return TextRecord(
            source_type=TextSource.POLICY_DOCUMENT,
            source_url=url,
            title=url.split("/")[-1],
            content=body,
            publish_date=None,
            company=None,
            ts_code=None,
            word_count=len(body),
        )


# ─── 主管道 ────────────────────────────────────────────────────────────────

class TextDataPipeline:
    """金融文本数据管道——统一入口。

    Usage:
        pipeline = TextDataPipeline(cache_dir="data/text_cache/")
        record = pipeline.fetch_earnings_call("贵州茅台", "2024-03-28")
        print(f"情感: {record.sentiment_scores['sentiment_label']}")
        print(f"关键披露: {record.key_disclosures}")
    """

    def __init__(self, cache_dir: str | None = None):
        self.cache_dir = Path(cache_dir) if cache_dir else None
        self.sentiment = SentimentAnalyzer()
        self.extractor = TextExtractor()
        self.scraper = TextScraper()

    def _cache_key(self, source: TextSource, identifier: str) -> Path:
        if not self.cache_dir:
            return Path("/dev/null")
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        safe_id = re.sub(r"[^\w]", "_", identifier)[:50]
        return self.cache_dir / f"{source.value}_{safe_id}.json"

    def _load_cache(self, key: Path) -> TextRecord | None:
        if not key.exists() or key == Path("/dev/null"):
            return None
        try:
            with open(key) as f:
                data = json.load(f)
                return TextRecord(**data)
        except Exception:
            return None

    def _save_cache(self, key: Path, record: TextRecord) -> None:
        if key == Path("/dev/null"):
            return
        try:
            data = {
                "source_type": record.source_type.value,
                "source_url": record.source_url,
                "title": record.title,
                "content": record.content,
                "publish_date": record.publish_date,
                "company": record.company,
                "ts_code": record.ts_code,
                "word_count": record.word_count,
                "extracted_entities": record.extracted_entities,
                "sentiment_scores": record.sentiment_scores,
                "key_disclosures": record.key_disclosures,
                "metadata": record.metadata,
            }
            with open(key, "w") as f:
                json.dump(data, f, ensure_ascii=False)
        except Exception as e:
            logger.warning(f"Cache save failed: {e}")

    def process_text(
        self,
        text: str,
        source_type: TextSource = TextSource.NEWS,
        metadata: dict | None = None,
    ) -> TextRecord:
        """处理一段文本（抓取后或直接传入）。"""
        # 情感分析
        sentiment = self.sentiment.analyze(text)

        # 实体提取
        entities: dict[str, Any] = {}
        numbers = self.extractor.extract_financial_numbers(text)
        if numbers:
            entities["financial_numbers"] = numbers
        dates = self.extractor.extract_dates(text)
        if dates:
            entities["dates"] = dates
        _commitments = self.extractor.extract_commitments(text)
        self.extractor.extract_key_metrics(text)

        # 关键词披露
        key_disclosures = sentiment.get("key_disclosure_highlights", [])
        key_disclosures.extend(_commitments[:3])

        return TextRecord(
            source_type=source_type,
            source_url=metadata.get("url") if metadata else None,
            title=metadata.get("title", "") if metadata else "",
            content=text,
            publish_date=metadata.get("publish_date") if metadata else None,
            company=metadata.get("company") if metadata else None,
            ts_code=metadata.get("ts_code") if metadata else None,
            word_count=len(text),
            extracted_entities=entities,
            sentiment_scores=sentiment,
            key_disclosures=list(dict.fromkeys(key_disclosures))[:10],
            metadata=metadata or {},
        )

    def fetch_and_process(
        self,
        url: str,
        source_type: TextSource,
        metadata: dict | None = None,
    ) -> TextRecord | None:
        """抓取URL并处理。"""
        cache_key = self._cache_key(source_type, url)
        cached = self._load_cache(cache_key)
        if cached:
            return cached

        content = self.scraper.fetch_page(url)
        if not content:
            return None

        record = self.process_text(content, source_type, metadata)
        self._save_cache(cache_key, record)
        return record

    def batch_process_texts(
        self,
        texts: list[tuple[str, TextSource]],
    ) -> list[TextRecord]:
        """批量处理文本列表。"""
        records = []
        for text, source_type in texts:
            try:
                record = self.process_text(text, source_type)
                records.append(record)
            except Exception as e:
                logger.warning(f"Text processing failed: {e}")
        return records

    def generate_text_summary(self, records: list[TextRecord]) -> str:
        """生成文本集合摘要报告。"""
        if not records:
            return "无文本数据"

        avg_sentiment = sum(r.sentiment_scores.get("sentiment_score", 0) for r in records) / len(records)
        total_words = sum(r.word_count for r in records)

        lines = [
            "## 文本数据摘要",
            f"",
            f"文本数量: {len(records)} 篇",
            f"总字数: {total_words:,} 字",
            f"平均情感: {avg_sentiment:.3f} ({'偏正面' if avg_sentiment > 0.05 else '偏负面' if avg_sentiment < -0.05 else '中性'})",
            "",
            f"| 来源 | 篇数 | 平均情感 |",
            f"|------|------|----------|",
        ]

        by_source: dict[TextSource, list] = {}
        for r in records:
            by_source.setdefault(r.source_type, []).append(r)

        for source, recs in by_source.items():
            avg = sum(r.sentiment_scores.get("sentiment_score", 0) for r in recs) / len(recs)
            lines.append(f"| {source.value} | {len(recs)} | {avg:.3f} |")

        lines.append("")
        lines.append("## 关键信息披露")
        for r in records:
            if r.key_disclosures:
                lines.append(f"\n**{r.title}** ({r.publish_date or '未知日期'})")
                for d in r.key_disclosures[:3]:
                    lines.append(f"- {d}")

        return "\n".join(lines)

    def annotate_economic_variable(
        self,
        text: str,
        variable_name: str,
        rubric: dict[str, Any] | str | None = None,
        *,
        llm_client: Any = None,
        model: str | None = None,
        scale: Literal["binary", "continuous", "categorical"] = "binary",
        metadata: dict[str, Any] | None = None,
    ) -> "EconomicAnnotation":
        """Annotate a structured economic variable from financial text."""
        return annotate_economic_variable(
            text,
            variable_name,
            rubric=rubric,
            llm_client=llm_client,
            model=model,
            scale=scale,
            metadata=metadata,
        )


# ─── Structured LLM Economic-Variable Annotation ────────────────────────────

ECONOMIC_VARIABLE_RUBRICS: dict[str, dict[str, Any]] = {
    "green_innovation": {
        "description": "Whether the text discloses substantive green/low-carbon innovation or green patents.",
        "positive_keywords": [
            "绿色专利", "低碳技术", "节能减排", "碳中和", "清洁能源", "绿色转型",
            "环保技术", "绿色研发", "新能源技术", "碳捕集", "绿色创新",
            "green patent", "low-carbon", "clean energy", "carbon neutral", "green innovation",
        ],
        "negative_keywords": [
            "环保处罚", "超标排放", "污染事故", "高耗能", "碳排放增加",
            "environmental penalty", "excessive emissions", "pollution violation",
        ],
    },
    "policy_uncertainty": {
        "description": "Exposure to regulatory or macroeconomic policy uncertainty.",
        "positive_keywords": [
            "政策变化", "监管趋严", "不确定性", "贸易摩擦", "外部冲击",
            "监管风险", "政策调整", "宏观波动", "合规风险",
            "policy uncertainty", "regulatory tightening", "trade friction",
        ],
        "negative_keywords": [
            "政策稳定", "长期支持", "政策利好", "确定性增强",
            "policy stability", "regulatory certainty",
        ],
    },
    "financial_constraint": {
        "description": "Signals of financing constraints, liquidity stress, or credit tightening.",
        "positive_keywords": [
            "流动性风险", "债务风险", "融资困难", "资金紧张", "信用风险",
            "现金流压力", "偿债压力", "再融资受阻", "违约风险",
            "liquidity stress", "financing constraint", "credit risk", "debt pressure",
        ],
        "negative_keywords": [
            "现金流充裕", "资金充足", "授信额度充足", "财务稳健",
            "ample liquidity", "strong cash flow",
        ],
    },
    "digital_transformation": {
        "description": "Adoption of AI, cloud computing, big data, or industrial digitization.",
        "positive_keywords": [
            "数字化转型", "人工智能", "大模型", "云计算", "大数据", "智能制造",
            "工业互联网", "区块链", "自动化升级", "算力",
            "digital transformation", "artificial intelligence", "cloud computing",
        ],
        "negative_keywords": [
            "数字化滞后", "系统故障", "信息化不足",
        ],
    },
    "esg_disclosure": {
        "description": "Substantive ESG / sustainability governance disclosure.",
        "positive_keywords": [
            "可持续发展", "社会责任", "公司治理", "ESG", "碳足迹", "绿色供应链",
            "信息披露", "员工权益", "sustainability", "corporate governance",
        ],
        "negative_keywords": [
            "治理缺陷", "内控失效", "违规披露", "环保违规",
        ],
    },
}


@dataclass
class EconomicAnnotation:
    """Structured economic variable annotation derived from text.

    Always carries ``source_type="llm_annotated"`` so downstream econometric
    pipelines (``PPIRegressor`` / ``DSLEstimator``) can track LLM/rubric-derived
    variables and enforce design-based debiasing before causal claims.
    """

    variable_name: str
    value: float | int | str | None
    label: str | None
    confidence: float
    rationale: str
    source_type: str = "llm_annotated"
    annotator: str = "offline_rubric"
    evidence_spans: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.source_type = "llm_annotated"
        self.metadata.setdefault("source_type", "llm_annotated")
        self.metadata.setdefault("variable_name", self.variable_name)
        self.metadata.setdefault("annotator", self.annotator)

    def to_dict(self) -> dict[str, Any]:
        """Serialize annotation to a JSON-compatible dictionary."""
        return {
            "variable_name": self.variable_name,
            "value": self.value,
            "label": self.label,
            "confidence": round(float(self.confidence), 4),
            "rationale": self.rationale,
            "source_type": self.source_type,
            "annotator": self.annotator,
            "evidence_spans": list(self.evidence_spans),
            "metadata": dict(self.metadata),
        }


def _match_keywords_with_spans(text: str, keywords: Sequence[str]) -> tuple[int, list[str]]:
    """Count longest-first non-overlapping keyword hits and return matched spans."""
    terms = sorted({k.strip() for k in keywords if k and k.strip()}, key=len, reverse=True)
    if not terms or not text:
        return 0, []
    pattern = re.compile("|".join(re.escape(t) for t in terms), flags=re.IGNORECASE)
    hits = pattern.findall(text)
    if not hits:
        return 0, []
    sentences = re.split(r"[。！？；.!?\n]+", text)
    spans: list[str] = []
    for sent in sentences:
        s = sent.strip()
        if s and pattern.search(s):
            spans.append(s[:200])
            if len(spans) >= 5:
                break
    return len(hits), spans


def _invoke_llm_annotator(llm_client: Any, prompt: str, model: str | None = None) -> str:
    """Invoke a duck-typed LLM client and return raw text response."""
    if callable(llm_client):
        resp = llm_client(prompt)
        return resp if isinstance(resp, str) else json.dumps(resp, ensure_ascii=False)
    if hasattr(llm_client, "complete"):
        return str(llm_client.complete(prompt))
    if hasattr(llm_client, "chat") and hasattr(llm_client.chat, "completions"):
        kwargs: dict[str, Any] = {
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.0,
        }
        if model:
            kwargs["model"] = model
        completion = llm_client.chat.completions.create(**kwargs)
        return str(completion.choices[0].message.content or "")
    if hasattr(llm_client, "chat") and callable(llm_client.chat):
        return str(llm_client.chat(prompt))
    raise TypeError("Unsupported llm_client interface; expected callable, .complete(), or OpenAI-compatible client.")


def _parse_llm_json(raw: str) -> dict[str, Any]:
    """Extract a JSON object from an LLM response string."""
    cleaned = raw.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, flags=re.DOTALL)
    if fence:
        cleaned = fence.group(1)
    else:
        brace = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if brace:
            cleaned = brace.group(0)
    parsed = json.loads(cleaned)
    if not isinstance(parsed, dict):
        raise ValueError("LLM annotation payload must be a JSON object.")
    return parsed


def annotate_economic_variable(
    text: str,
    variable_name: str,
    rubric: dict[str, Any] | str | None = None,
    *,
    llm_client: Any = None,
    model: str | None = None,
    scale: Literal["binary", "continuous", "categorical"] = "binary",
    metadata: dict[str, Any] | None = None,
) -> EconomicAnnotation:
    """Extract a structured economic variable from text with offline rubric fallback.

    Args:
        text: Financial/policy document text (Chinese or English).
        variable_name: Target economic construct (e.g. ``"green_innovation"``,
            ``"policy_uncertainty"``, ``"financial_constraint"``, ``"sentiment"``).
        rubric: Optional coding rubric — either a dict with
            ``positive_keywords`` / ``negative_keywords`` / ``categories`` /
            ``description``, or a plain-text rubric description.
        llm_client: Optional LLM client (callable, ``.complete()``, or OpenAI
            ``.chat.completions.create()``). When omitted or failing, falls back
            deterministically to the offline rubric coder.
        model: Optional LLM model identifier recorded in metadata.
        scale: Output scale — ``"binary"`` (0/1), ``"continuous"`` (float in
            ``[-1, 1]`` or ``[0, 1]``), or ``"categorical"`` (label string).
        metadata: Optional caller metadata merged into the returned annotation.

    Returns:
        ``EconomicAnnotation`` tagged with ``source_type="llm_annotated"``.
    """
    meta: dict[str, Any] = dict(metadata) if metadata else {}
    meta["source_type"] = "llm_annotated"
    meta["scale"] = scale

    # Resolve rubric specification
    rubric_dict: dict[str, Any]
    if isinstance(rubric, dict):
        rubric_dict = dict(rubric)
    elif isinstance(rubric, str):
        rubric_dict = {"description": rubric}
    else:
        rubric_dict = dict(ECONOMIC_VARIABLE_RUBRICS.get(variable_name, {}))

    # 1. Optional live LLM path
    if llm_client is not None:
        prompt = (
            f"You are an economics research assistant coding the variable '{variable_name}'.\n"
            f"Scale: {scale}.\n"
            f"Rubric: {json.dumps(rubric_dict, ensure_ascii=False)}\n"
            "Return ONLY a JSON object with keys: value, label, confidence (0-1), "
            "rationale, evidence_spans (list of short quotes).\n"
            f"Text:\n{text[:4000]}"
        )
        try:
            raw_resp = _invoke_llm_annotator(llm_client, prompt, model=model)
            payload = _parse_llm_json(raw_resp)
            val = payload.get("value")
            if scale == "binary" and val is not None:
                val = int(bool(int(val))) if isinstance(val, (int, float, bool)) else (1 if str(val).lower() in {"1", "true", "yes", "positive"} else 0)
            elif scale == "continuous" and val is not None:
                val = float(val)
            conf = float(payload.get("confidence", 0.75))
            conf = max(0.0, min(1.0, conf))
            spans = payload.get("evidence_spans") or []
            if not isinstance(spans, list):
                spans = [str(spans)]
            return EconomicAnnotation(
                variable_name=variable_name,
                value=val,
                label=str(payload.get("label", val)),
                confidence=conf,
                rationale=str(payload.get("rationale", "Annotated by LLM client.")),
                source_type="llm_annotated",
                annotator=model or "llm_client",
                evidence_spans=[str(s)[:200] for s in spans[:5]],
                metadata={**meta, "fallback_used": False},
            )
        except Exception as exc:
            logger.warning(
                "LLM annotation for %s failed (%s); falling back to offline rubric.",
                variable_name,
                exc,
            )
            meta["fallback_reason"] = str(exc)

    # 2. Deterministic offline rubric / rule-based fallback
    meta["fallback_used"] = True
    categories = rubric_dict.get("categories")
    if isinstance(categories, dict) and categories:
        best_cat = "neutral"
        best_hits = 0
        best_spans: list[str] = []
        cat_counts: dict[str, int] = {}
        for cat_name, kws in categories.items():
            hits, spans = _match_keywords_with_spans(text, kws)
            cat_counts[str(cat_name)] = hits
            if hits > best_hits:
                best_hits = hits
                best_cat = str(cat_name)
                best_spans = spans
        total_hits = sum(cat_counts.values())
        conf = round(best_hits / max(total_hits, 1), 4) if best_hits > 0 else 0.5
        if scale == "binary":
            value: float | int | str = 1 if best_hits > 0 else 0
        elif scale == "continuous":
            value = round(best_hits / max(total_hits, 1), 4) if total_hits > 0 else 0.0
        else:
            value = best_cat
        return EconomicAnnotation(
            variable_name=variable_name,
            value=value,
            label=best_cat,
            confidence=conf,
            rationale=f"Offline rubric category match ({cat_counts}).",
            source_type="llm_annotated",
            annotator="offline_rubric",
            evidence_spans=best_spans,
            metadata={**meta, "category_counts": cat_counts},
        )

    pos_kws = rubric_dict.get("positive_keywords") or rubric_dict.get("keywords")
    neg_kws = rubric_dict.get("negative_keywords") or []

    if pos_kws:
        pos_hits, pos_spans = _match_keywords_with_spans(text, pos_kws)
        neg_hits, neg_spans = _match_keywords_with_spans(text, neg_kws)
        total_hits = pos_hits + neg_hits
        score = (pos_hits - neg_hits) / max(total_hits, 1)
        spans = (pos_spans + neg_spans)[:5]
        rationale = (
            f"Offline rubric matched {pos_hits} positive and {neg_hits} negative "
            f"indicators for '{variable_name}'."
        )
    else:
        # Generic fallback via SentimentAnalyzer
        sa_res = SentimentAnalyzer().analyze(text)
        pos_hits = int(sa_res["positive_count"])
        neg_hits = int(sa_res["negative_count"])
        total_hits = pos_hits + neg_hits
        score = float(sa_res["sentiment_score"])
        spans = (sa_res["positive_highlights"] + sa_res["negative_highlights"])[:5]
        rationale = (
            f"Offline lexicon fallback for '{variable_name}': "
            f"pos={pos_hits}, neg={neg_hits}, score={score:.4f}."
        )

    if score > 0.05:
        label = "positive"
    elif score < -0.05:
        label = "negative"
    else:
        label = "neutral"

    if scale == "binary":
        value = 1 if (pos_hits > neg_hits and pos_hits > 0) else 0
    elif scale == "continuous":
        value = round(float(score), 4)
    else:
        value = label

    confidence = round(min(0.95, 0.5 + 0.1 * total_hits), 4) if total_hits > 0 else 0.5
    return EconomicAnnotation(
        variable_name=variable_name,
        value=value,
        label=label,
        confidence=confidence,
        rationale=rationale,
        source_type="llm_annotated",
        annotator="offline_rubric",
        evidence_spans=spans,
        metadata={
            **meta,
            "positive_hits": pos_hits,
            "negative_hits": neg_hits,
            "rubric_score": round(float(score), 4),
        },
    )


def batch_annotate_economic_variable(
    texts: Sequence[str],
    variable_name: str,
    rubric: dict[str, Any] | str | None = None,
    *,
    llm_client: Any = None,
    model: str | None = None,
    scale: Literal["binary", "continuous", "categorical"] = "binary",
) -> list[EconomicAnnotation]:
    """Batch-annotate a sequence of texts into structured ``EconomicAnnotation`` objects."""
    return [
        annotate_economic_variable(
            t,
            variable_name,
            rubric=rubric,
            llm_client=llm_client,
            model=model,
            scale=scale,
        )
        for t in texts
    ]
