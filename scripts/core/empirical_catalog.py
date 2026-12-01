"""Schema-aware zero-copy empirical data catalog and anti-proxy-laundering auditor.

Profiles local empirical datasets under ``FINAI_EMPIRICAL_DATA_ROOT`` without
loading full files into memory, caches profiles in a SHA-256 keyed
``.finai_catalog.json``, and fail-closed rejects granularity or construct proxy
laundering (e.g., substituting city-level patents for firm-level green patents,
overseas revenue for customs HS6 trade, or interest coverage for bond spreads).
"""
from __future__ import annotations

import csv
import hashlib
import json
import logging
import os
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from scripts.core.empirical_data_root import (
    EmpiricalDataRoot,
    resolve_empirical_data_root,
    scan_empirical_root,
)

__all__ = [
    "CATALOG_FILENAME",
    "ENTITY_GRANULARITIES",
    "DatasetProfile",
    "AuditDecision",
    "EmpiricalCatalog",
    "ProxyLaunderingAuditor",
]

_log = logging.getLogger("finai.empirical_catalog")

CATALOG_FILENAME = ".finai_catalog.json"
CATALOG_SCHEMA_VERSION = 1

ENTITY_GRANULARITIES = (
    "firm_a_share",
    "city",
    "province",
    "customs_hs6",
    "bond_isin",
    "unknown",
)

# ─── Column & value heuristics ────────────────────────────────────────────────

_FIRM_A_SHARE_COL_PATTERNS = (
    re.compile(r"^(stkcd|ts_code|stock_?code|secu_?code|symbol|ticker|firm_?id|company_?id|corp_?id|gvkey|permno|cusip|cik)$", re.I),
    re.compile(r"(证券代码|股票代码|上市公司代码|企业代码|企业id|公司代码|统一社会信用代码)", re.I),
)
_A_SHARE_VAL_RE = re.compile(r"^(?:00\d{4}|30\d{4}|60\d{4}|688\d{3}|8\d{5}|4\d{5})(?:\.(?:SH|SZ|BJ))?$", re.I)

_CITY_COL_PATTERNS = (
    re.compile(r"^(city|city_?code|city_?id|city_?name|prefecture|pref_?code|region_?city|adcode)$", re.I),
    re.compile(r"(城市代码|城市名称|城市|地级市|市代码|行政区划代码)", re.I),
)
_PROVINCE_COL_PATTERNS = (
    re.compile(r"^(province|prov|prov_?code|prov_?id|prov_?name|state|state_?code)$", re.I),
    re.compile(r"(省份代码|省份名称|省份|省代码|直辖市)", re.I),
)
_CUSTOMS_HS6_COL_PATTERNS = (
    re.compile(r"^(hs|hs2|hs4|hs6|hs8|hs_?code|hs6_?code|customs_?code|tariff_?line|commodity_?code|product_?hs)$", re.I),
    re.compile(r"(hs编码|hs码|海关编码|商品编码|税号|贸易方式|进出口额|报关单)", re.I),
)
_HS6_VAL_RE = re.compile(r"^\d{6,8}$")

_BOND_ISIN_COL_PATTERNS = (
    re.compile(r"^(isin|bond_?code|bond_?id|bond_?isin|cusip_?bond|credit_?spread|bond_?spread|ytm|yield_?spread)$", re.I),
    re.compile(r"(债券代码|债券简称|信用利差|债券利差|到期收益率|债项评级)", re.I),
)
_ISIN_VAL_RE = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}\d$")

_TIME_COL_PATTERNS = (
    re.compile(r"^(year|fyear|yr|accper|enddate|reptdt|trade_?date|date|quarter|qtr|month|ym|period|datadate|stat_?year)$", re.I),
    re.compile(r"(年份|年度|会计期间|统计年份|截止日期|交易日期|报告期|日期|年月|季度)", re.I),
)

# Filename fallback heuristics (only used when columns do not contradict)
_FILENAME_GRANULARITY_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("customs_hs6", re.compile(r"(customs|海关|hs6|hs_?code|贸易明细|进出口明细)", re.I)),
    ("bond_isin", re.compile(r"(bond_?isin|bond_?spread|credit_?spread|债券利差|信用利差|公司债)", re.I)),
    ("city", re.compile(r"(^|[\W_])(city|prefecture|地级市|城市|市级)([\W_]|$)", re.I)),
    ("province", re.compile(r"(^|[\W_])(province|prov|省级|省份)([\W_]|$)", re.I)),
    ("firm_a_share", re.compile(r"(firm|a_?share|csmar|cnrds|stkcd|listed|compustat|企业|上市公司|公司)", re.I)),
)

# Construct tag detection rules: (tag, column_regex, filename_regex)
_CONSTRUCT_RULES: tuple[tuple[str, re.Pattern[str], re.Pattern[str]], ...] = (
    (
        "csmar",
        re.compile(r"^(stkcd|accper|typrep|indcd|a001000000|b001100000|f050101b)$", re.I),
        re.compile(r"(csmar|国泰安)", re.I),
    ),
    (
        "cnrds",
        re.compile(r"(cnrds|gpat|green_?inv|green_?um|绿色发明|绿色实用)", re.I),
        re.compile(r"(cnrds|中国研究数据服务)", re.I),
    ),
    (
        "compustat",
        re.compile(r"^(gvkey|fyear|datadate|at|lt|sale|revt|ni|csho|prcc_f|xrd|capx)$", re.I),
        re.compile(r"(compustat|crsp)", re.I),
    ),
    (
        "green_patent",
        re.compile(r"(green_?pat|gpat|green_?inv|green_?um|ipc_?green|wipo_?green|绿色专利|绿色发明|绿色实用|绿色技术专利)", re.I),
        re.compile(r"(green_?patent|绿色专利|gpat)", re.I),
    ),
    (
        "patent",
        re.compile(r"(patent|pat_?apply|pat_?grant|inv_?pat|ipc|专利|发明专利|实用新型)", re.I),
        re.compile(r"(patent|专利|ipc)", re.I),
    ),
    (
        "customs",
        re.compile(r"(hs6|hs_?code|customs|export_?val|import_?val|tariff|海关|进出口|hs码|hs编码)", re.I),
        re.compile(r"(customs|海关|hs6|hs_?trade|进出口)", re.I),
    ),
    (
        "bond_spread",
        re.compile(r"(credit_?spread|bond_?spread|yield_?spread|oas|利差|信用利差|债券利差)", re.I),
        re.compile(r"(bond_?spread|credit_?spread|利差)", re.I),
    ),
    (
        "bond",
        re.compile(r"(isin|bond_?code|bond_?id|ytm|coupon|maturity|债券代码|债券|公司债|到期收益率)", re.I),
        re.compile(r"(bond|isin|债券|信用债|公司债)", re.I),
    ),
    (
        "carbon_ets",
        re.compile(r"(carbon_?quota|ets|allowance|cea|carbon_?price|carbon_?emission|碳配额|碳排放|碳交易)", re.I),
        re.compile(r"(carbon|ets|配额|碳交易|碳市场|cea)", re.I),
    ),
    (
        "overseas_revenue",
        re.compile(r"(overseas_?rev|foreign_?rev|foreign_?sales|海外营收|境外收入|国外收入)", re.I),
        re.compile(r"(overseas_?rev|foreign_?rev|海外营收|境外收入)", re.I),
    ),
    (
        "interest_coverage",
        re.compile(r"(interest_?cov|icr|ebit_?int|利息保障倍数)", re.I),
        re.compile(r"(interest_?coverage|利息保障)", re.I),
    ),
    (
        "financial",
        re.compile(r"^(roa|roe|lev|size|tobinq|tobin_?q|asset|total_?assets|revenue|net_?profit|cashflow|sa_?index|ww_?index|kz_?index|总资产|营业收入|净利润|资产负债率)$", re.I),
        re.compile(r"(financial|balance_?sheet|income|财务|资产负债|利润表)", re.I),
    ),
)

_CONSTRUCT_ALIASES: dict[str, str] = {
    "firm_green_patents": "green_patent",
    "green_patents": "green_patent",
    "green-patent": "green_patent",
    "customs_hs": "customs",
    "customs_hs6": "customs",
    "bond_spreads": "bond_spread",
    "credit_spread": "bond_spread",
    "credit_spreads": "bond_spread",
    "carbon_quota": "carbon_ets",
    "carbon": "carbon_ets",
}

_FORBIDDEN_PROXY_MAP: dict[str, tuple[str, ...]] = {
    "customs": ("overseas_revenue",),
    "bond_spread": ("interest_coverage",),
    "bond": ("interest_coverage",),
}


def _normalize_construct(name: str) -> str:
    key = (name or "").strip().lower().replace("-", "_").replace(" ", "_")
    return _CONSTRUCT_ALIASES.get(key, key)


def _compute_file_sha256(path: Path, full_threshold_bytes: int = 4 * 1024 * 1024) -> str:
    """Compute SHA-256 digest (full for <=4 MiB, head+tail+size for huge files)."""
    stat = path.stat()
    size = stat.st_size
    h = hashlib.sha256()
    if size <= full_threshold_bytes:
        with path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()

    # Large file fast zero-copy fingerprint: size + first 64KiB + last 64KiB
    h.update(f"size:{size}:".encode("ascii"))
    with path.open("rb") as fh:
        h.update(fh.read(65536))
        fh.seek(max(0, size - 65536))
        h.update(fh.read(65536))
    return h.hexdigest()


def _read_sample(path: Path, sample_rows: int = 50) -> tuple[list[str], list[dict[str, Any]], list[str]]:
    """Read only header and up to ``sample_rows`` rows without loading full file."""
    suffix = path.suffix.lower()
    notes: list[str] = []

    if suffix in {".csv", ".tsv"}:
        delimiter = "\t" if suffix == ".tsv" else ","
        for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
            try:
                with path.open("r", encoding=enc, newline="") as fh:
                    reader = csv.reader(fh, delimiter=delimiter)
                    header = next(reader, None)
                    if header is None:
                        return [], [], ["empty csv"]
                    cols = [c.strip() for c in header]
                    rows: list[dict[str, Any]] = []
                    for i, raw in enumerate(reader):
                        if i >= sample_rows:
                            break
                        row = {
                            cols[idx]: (raw[idx].strip() if idx < len(raw) else "")
                            for idx in range(len(cols))
                        }
                        rows.append(row)
                    return cols, rows, notes
            except UnicodeDecodeError:
                continue
            except Exception as exc:
                return [], [], [f"csv read error: {exc}"]
        return [], [], ["csv encoding failed"]

    if suffix in {".parquet", ".pq"}:
        try:
            import pyarrow.parquet as pq  # type: ignore[import-untyped]

            pf = pq.ParquetFile(path)
            cols = list(pf.schema_arrow.names)
            rows = []
            for batch in pf.iter_batches(batch_size=sample_rows):
                rows.extend(batch.to_pylist()[:sample_rows])
                if len(rows) >= sample_rows:
                    break
            return cols, rows[:sample_rows], notes
        except Exception as exc:
            notes.append(f"pyarrow fallback: {exc}")
            try:
                import pandas as pd

                df = pd.read_parquet(path).head(sample_rows)
                return list(df.columns.astype(str)), df.to_dict(orient="records"), notes
            except Exception as exc2:
                return [], [], [f"parquet read error: {exc2}"]

    if suffix == ".dta":
        try:
            import pandas as pd

            reader = pd.read_stata(path, chunksize=sample_rows)
            chunk = next(iter(reader), None)
            if chunk is None:
                return [], [], ["empty dta"]
            return list(chunk.columns.astype(str)), chunk.to_dict(orient="records"), notes
        except Exception as exc:
            return [], [], [f"dta read error: {exc}"]

    if suffix in {".xlsx", ".xls"}:
        try:
            import pandas as pd

            df = pd.read_excel(path, nrows=sample_rows)
            return list(df.columns.astype(str)), df.to_dict(orient="records"), notes
        except Exception as exc:
            return [], [], [f"excel read error: {exc}"]

    return [], [], [f"unsupported suffix for sampling: {suffix}"]


def _match_any(patterns: tuple[re.Pattern[str], ...], text: str) -> bool:
    return any(p.search(text) for p in patterns)


def _infer_entity_granularity(
    filename: str,
    columns: list[str],
    rows: list[dict[str, Any]],
) -> tuple[str, list[str]]:
    """Infer entity granularity; column/value schema evidence overrides filename."""
    firm_cols = [c for c in columns if _match_any(_FIRM_A_SHARE_COL_PATTERNS, c)]
    city_cols = [c for c in columns if _match_any(_CITY_COL_PATTERNS, c)]
    prov_cols = [c for c in columns if _match_any(_PROVINCE_COL_PATTERNS, c)]
    hs_cols = [c for c in columns if _match_any(_CUSTOMS_HS6_COL_PATTERNS, c)]
    bond_cols = [c for c in columns if _match_any(_BOND_ISIN_COL_PATTERNS, c)]

    # Check sample value patterns to confirm or detect unlabelled IDs
    has_a_share_vals = False
    has_isin_vals = False
    has_hs6_vals = False
    for col in columns:
        vals = [str(r.get(col, "")).strip() for r in rows[:20] if r.get(col) not in (None, "")]
        if not vals:
            continue
        if col in firm_cols or col.lower() in {"id", "code"}:
            if sum(1 for v in vals if _A_SHARE_VAL_RE.match(v)) >= max(1, len(vals) // 2):
                has_a_share_vals = True
                if col not in firm_cols:
                    firm_cols.append(col)
        if col in bond_cols or "isin" in col.lower():
            if sum(1 for v in vals if _ISIN_VAL_RE.match(v)) >= max(1, len(vals) // 2):
                has_isin_vals = True
                if col not in bond_cols:
                    bond_cols.append(col)
        if col in hs_cols:
            if sum(1 for v in vals if _HS6_VAL_RE.match(v)) >= max(1, len(vals) // 2):
                has_hs6_vals = True

    # Priority order: specialized entity grains first when schema columns exist
    if hs_cols or has_hs6_vals:
        return "customs_hs6", hs_cols
    if bond_cols or has_isin_vals:
        return "bond_isin", bond_cols
    if firm_cols or has_a_share_vals:
        # Firm panel may also carry city/province columns as firm location controls;
        # presence of firm ID makes the panel firm-level.
        return "firm_a_share", firm_cols
    if city_cols:
        return "city", city_cols
    if prov_cols:
        return "province", prov_cols

    # Only when columns are completely generic (e.g. "id,y") fall back to filename
    for grain, pat in _FILENAME_GRANULARITY_RULES:
        if pat.search(filename):
            return grain, []
    return "unknown", []


def _infer_time_info(
    columns: list[str],
    rows: list[dict[str, Any]],
) -> tuple[str, str | None, tuple[int, int] | None]:
    """Infer time column, time grain (annual/quarterly/monthly/daily), and year span."""
    time_cols = [c for c in columns if _match_any(_TIME_COL_PATTERNS, c)]
    if not time_cols:
        return "unknown", None, None

    tcol = time_cols[0]
    vals = [str(r.get(tcol, "")).strip() for r in rows if r.get(tcol) not in (None, "")]
    if not vals:
        return "unknown", tcol, None

    years: list[int] = []
    grain_votes: dict[str, int] = {"annual": 0, "quarterly": 0, "monthly": 0, "daily": 0}
    for v in vals:
        if re.match(r"^(19|20)\d{2}(?:\.0)?$", v):
            years.append(int(v[:4]))
            grain_votes["annual"] += 1
        elif re.match(r"^(19|20)\d{2}[-/]?Q[1-4]$", v, re.I):
            years.append(int(v[:4]))
            grain_votes["quarterly"] += 1
        elif re.match(r"^(19|20)\d{2}[-/](0[1-9]|1[0-2])$", v) or re.match(r"^(19|20)\d{2}(0[1-9]|1[0-2])$", v):
            years.append(int(v[:4]))
            grain_votes["monthly"] += 1
        elif re.match(r"^(19|20)\d{2}[-/](0[1-9]|1[0-2])[-/](0[1-9]|[12]\d|3[01])", v):
            years.append(int(v[:4]))
            # Distinguish quarterly reporting dates (03-31, 06-30, 09-30, 12-31) if column is accper/enddate
            if re.search(r"(03-31|06-30|09-30|12-31)$", v[:10]) and tcol.lower() in {"accper", "enddate", "reptdt", "datadate"}:
                grain_votes["quarterly"] += 1
            else:
                grain_votes["daily"] += 1
        else:
            m = re.search(r"(19|20)\d{2}", v)
            if m:
                years.append(int(m.group(0)))

    best_grain = max(grain_votes, key=lambda k: grain_votes[k])
    grain = best_grain if grain_votes[best_grain] > 0 else "unknown"
    span = (min(years), max(years)) if years else None
    return grain, tcol, span


def _infer_construct_tags(filename: str, columns: list[str]) -> tuple[list[str], str]:
    """Infer semantic construct tags and probable data vendor."""
    tags: list[str] = []
    for tag, col_pat, file_pat in _CONSTRUCT_RULES:
        col_hit = any(col_pat.search(c) for c in columns)
        file_hit = bool(file_pat.search(filename))
        if col_hit or file_hit:
            tags.append(tag)

    # Deduplicate preserving order
    seen: set[str] = set()
    uniq_tags: list[str] = []
    for t in tags:
        if t not in seen:
            seen.add(t)
            uniq_tags.append(t)

    source = "unknown"
    if "csmar" in uniq_tags:
        source = "CSMAR"
    elif "cnrds" in uniq_tags:
        source = "CNRDS"
    elif "compustat" in uniq_tags:
        source = "Compustat"
    elif "customs" in uniq_tags:
        source = "ChinaCustoms"
    elif "bond" in uniq_tags or "bond_spread" in uniq_tags:
        source = "BondMarket"
    return uniq_tags, source


@dataclass
class DatasetProfile:
    """Zero-copy schema & semantic profile of one empirical dataset file."""

    path: str
    filename: str
    format: str
    sha256: str
    size_bytes: int
    mtime_ns: int
    columns: list[str] = field(default_factory=list)
    sample_row_count: int = 0
    entity_granularity: str = "unknown"
    entity_id_columns: list[str] = field(default_factory=list)
    time_grain: str = "unknown"
    time_column: str | None = None
    time_span: tuple[int, int] | None = None
    construct_tags: list[str] = field(default_factory=list)
    inferred_source: str = "unknown"
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        if self.time_span is not None:
            d["time_span"] = list(self.time_span)
        return d

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> DatasetProfile:
        span = raw.get("time_span")
        time_span = (int(span[0]), int(span[1])) if isinstance(span, (list, tuple)) and len(span) == 2 else None
        return cls(
            path=str(raw["path"]),
            filename=str(raw["filename"]),
            format=str(raw.get("format", "")),
            sha256=str(raw.get("sha256", "")),
            size_bytes=int(raw.get("size_bytes", 0)),
            mtime_ns=int(raw.get("mtime_ns", 0)),
            columns=list(raw.get("columns", [])),
            sample_row_count=int(raw.get("sample_row_count", 0)),
            entity_granularity=str(raw.get("entity_granularity", "unknown")),
            entity_id_columns=list(raw.get("entity_id_columns", [])),
            time_grain=str(raw.get("time_grain", "unknown")),
            time_column=raw.get("time_column"),
            time_span=time_span,
            construct_tags=list(raw.get("construct_tags", [])),
            inferred_source=str(raw.get("inferred_source", "unknown")),
            notes=list(raw.get("notes", [])),
        )


@dataclass(frozen=True)
class AuditDecision:
    """Fail-closed decision from ProxyLaunderingAuditor."""

    allowed: bool
    reason: str
    requested_entity_level: str
    requested_construct: str
    actual_entity_level: str
    actual_construct_tags: tuple[str, ...]
    laundering_type: str  # none | granularity_mismatch | construct_mismatch | forbidden_proxy | unknown_schema
    dataset_path: str


class EmpiricalCatalog:
    """Zero-copy schema profiler with SHA-256 cached ``.finai_catalog.json``."""

    def __init__(
        self,
        root: EmpiricalDataRoot | Path | str | None = None,
        *,
        cache_path: Path | None = None,
        sample_rows: int = 50,
    ) -> None:
        if isinstance(root, EmpiricalDataRoot):
            self.root = root
        elif root is not None:
            self.root = resolve_empirical_data_root(explicit=root)
        else:
            self.root = resolve_empirical_data_root()
        self.sample_rows = max(1, sample_rows)
        self.cache_path = cache_path or (
            (self.root.path / CATALOG_FILENAME) if self.root.path is not None else None
        )
        self.profiles: dict[str, DatasetProfile] = {}

    def profile_file(self, path: Path) -> DatasetProfile:
        """Profile a single dataset file without loading full content."""
        resolved = path.resolve()
        stat = resolved.stat()
        digest = _compute_file_sha256(resolved)
        cols, rows, notes = _read_sample(resolved, sample_rows=self.sample_rows)
        granularity, id_cols = _infer_entity_granularity(resolved.name, cols, rows)
        time_grain, time_col, time_span = _infer_time_info(cols, rows)
        construct_tags, inferred_source = _infer_construct_tags(resolved.name, cols)

        return DatasetProfile(
            path=str(resolved),
            filename=resolved.name,
            format=resolved.suffix.lower().lstrip("."),
            sha256=digest,
            size_bytes=stat.st_size,
            mtime_ns=stat.st_mtime_ns,
            columns=cols,
            sample_row_count=len(rows),
            entity_granularity=granularity,
            entity_id_columns=id_cols,
            time_grain=time_grain,
            time_column=time_col,
            time_span=time_span,
            construct_tags=construct_tags,
            inferred_source=inferred_source,
            notes=notes,
        )

    def _load_cache(self) -> dict[str, DatasetProfile]:
        if self.cache_path is None or not self.cache_path.is_file():
            return {}
        try:
            raw = json.loads(self.cache_path.read_text(encoding="utf-8"))
            if raw.get("schema_version") != CATALOG_SCHEMA_VERSION:
                return {}
            out: dict[str, DatasetProfile] = {}
            for key, entry in (raw.get("datasets") or {}).items():
                out[key] = DatasetProfile.from_dict(entry)
            return out
        except Exception as exc:
            _log.debug("Ignoring unreadable catalog cache %s: %s", self.cache_path, exc)
            return {}

    def _save_cache(self) -> None:
        if self.cache_path is None:
            return
        payload = {
            "schema_version": CATALOG_SCHEMA_VERSION,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "root": str(self.root.path) if self.root.path else "",
            "datasets": {k: v.to_dict() for k, v in sorted(self.profiles.items())},
        }
        try:
            tmp = self.cache_path.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self.cache_path)
        except OSError as exc:
            _log.debug("Could not persist catalog cache %s: %s", self.cache_path, exc)

    def scan(self, *, force: bool = False, max_files: int = 500) -> list[DatasetProfile]:
        """Scan the empirical data root, reusing SHA-256 cached profiles."""
        if not self.root.available or self.root.path is None:
            self.profiles = {}
            return []

        cached = {} if force else self._load_cache()
        files = scan_empirical_root(self.root, max_files=max_files)
        updated: dict[str, DatasetProfile] = {}

        for p in files:
            resolved = p.resolve()
            key = str(resolved)
            try:
                digest = _compute_file_sha256(resolved)
            except OSError as exc:
                _log.debug("Skipping unreadable file %s: %s", resolved, exc)
                continue
            prev = cached.get(key)
            if prev is not None and prev.sha256 == digest:
                updated[key] = prev
            else:
                updated[key] = self.profile_file(resolved)

        self.profiles = updated
        self._save_cache()
        return list(self.profiles.values())

    def get_profile(self, path: Path | str) -> DatasetProfile:
        """Return cached or freshly computed profile for a single file."""
        resolved = Path(path).resolve()
        key = str(resolved)
        if key in self.profiles:
            return self.profiles[key]
        prof = self.profile_file(resolved)
        self.profiles[key] = prof
        return prof

    def find_matching(
        self,
        *,
        entity_level: str | None = None,
        construct: str | None = None,
    ) -> list[DatasetProfile]:
        """Return catalog profiles matching entity granularity and/or construct."""
        if not self.profiles and self.root.available:
            self.scan()
        norm_construct = _normalize_construct(construct) if construct else None
        out: list[DatasetProfile] = []
        for prof in self.profiles.values():
            if entity_level and prof.entity_granularity != entity_level:
                continue
            if norm_construct and norm_construct not in prof.construct_tags:
                continue
            out.append(prof)
        return out


class ProxyLaunderingAuditor:
    """Fail-closed auditor preventing entity-granularity and construct proxy laundering."""

    def audit(
        self,
        requested_entity_level: str,
        requested_construct: str,
        profile: DatasetProfile,
    ) -> AuditDecision:
        """Check whether ``profile`` legitimately satisfies the requested level & construct."""
        req_level = (requested_entity_level or "").strip().lower()
        req_construct = _normalize_construct(requested_construct)
        actual_level = (profile.entity_granularity or "unknown").strip().lower()
        actual_tags = tuple(profile.construct_tags)

        # 1. Fail-closed on unknown entity granularity when a concrete level is requested
        if req_level and req_level != "unknown" and actual_level == "unknown":
            return AuditDecision(
                allowed=False,
                reason=(
                    f"Fail-closed: dataset '{profile.filename}' has unknown entity granularity "
                    f"(columns={profile.columns[:8]}), cannot satisfy required '{req_level}'."
                ),
                requested_entity_level=req_level,
                requested_construct=req_construct,
                actual_entity_level=actual_level,
                actual_construct_tags=actual_tags,
                laundering_type="unknown_schema",
                dataset_path=profile.path,
            )

        # 2. Granularity laundering check (e.g. city_green_patent.csv vs firm_a_share)
        if req_level and req_level != "unknown" and actual_level != req_level:
            return AuditDecision(
                allowed=False,
                reason=(
                    f"Granularity proxy laundering rejected: dataset '{profile.filename}' is "
                    f"'{actual_level}'-level, but '{req_level}'-level data is required for "
                    f"construct '{req_construct}'."
                ),
                requested_entity_level=req_level,
                requested_construct=req_construct,
                actual_entity_level=actual_level,
                actual_construct_tags=actual_tags,
                laundering_type="granularity_mismatch",
                dataset_path=profile.path,
            )

        # 3. Explicit forbidden proxy construct check
        forbidden = _FORBIDDEN_PROXY_MAP.get(req_construct, ())
        if forbidden and req_construct not in actual_tags:
            hit_proxies = [p for p in forbidden if p in actual_tags]
            if hit_proxies:
                return AuditDecision(
                    allowed=False,
                    reason=(
                        f"Forbidden proxy construct rejected: dataset '{profile.filename}' carries "
                        f"{hit_proxies}, which cannot substitute for '{req_construct}'."
                    ),
                    requested_entity_level=req_level,
                    requested_construct=req_construct,
                    actual_entity_level=actual_level,
                    actual_construct_tags=actual_tags,
                    laundering_type="forbidden_proxy",
                    dataset_path=profile.path,
                )

        # 4. Construct match check (fail-closed)
        if req_construct:
            construct_ok = req_construct in actual_tags
            # Allow bond_spread to satisfy generic bond, but NEVER plain patent -> green_patent
            if not construct_ok and req_construct == "bond" and "bond_spread" in actual_tags:
                construct_ok = True
            if not construct_ok:
                return AuditDecision(
                    allowed=False,
                    reason=(
                        f"Construct mismatch rejected: dataset '{profile.filename}' tags="
                        f"{list(actual_tags)} do not cover required construct '{req_construct}'."
                    ),
                    requested_entity_level=req_level,
                    requested_construct=req_construct,
                    actual_entity_level=actual_level,
                    actual_construct_tags=actual_tags,
                    laundering_type="construct_mismatch",
                    dataset_path=profile.path,
                )

        return AuditDecision(
            allowed=True,
            reason=(
                f"Verified '{profile.filename}' matches entity_level='{req_level}' "
                f"and construct='{req_construct}'."
            ),
            requested_entity_level=req_level,
            requested_construct=req_construct,
            actual_entity_level=actual_level,
            actual_construct_tags=actual_tags,
            laundering_type="none",
            dataset_path=profile.path,
        )

    def filter_candidates(
        self,
        requested_entity_level: str,
        requested_construct: str,
        profiles: list[DatasetProfile],
    ) -> tuple[list[DatasetProfile], list[AuditDecision]]:
        """Partition candidate profiles into verified matches and rejected audit decisions."""
        accepted: list[DatasetProfile] = []
        rejected: list[AuditDecision] = []
        for prof in profiles:
            decision = self.audit(requested_entity_level, requested_construct, prof)
            if decision.allowed:
                accepted.append(prof)
            else:
                rejected.append(decision)
        return accepted, rejected
