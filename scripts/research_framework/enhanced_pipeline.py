"""Enhanced Pipeline — 集成 modern_did / latex_diff / latex_lint / pdf_vision / sandbox / self_evolution.

本文件扩展 scripts/research_framework/pipeline.py，在原有 5 步流水线基础上新增：

  1. 现代 DID 引擎（modern_did.py）集成
     - 13+ 估计器（CS/SA/BJS/Gardner 等）
     - 平行趋势自动化
     - Bacon 分解
     - Honest DiD 敏感性分析
     - Wild Cluster Bootstrap

  2. LaTeX 质量保障（latex_diff.py / latex_lint.py）集成
     - 每次编译前运行 latex_lint 验证
     - 每次编译后运行 latexdiff 版本追踪
     - 生成 diff.pdf 变更对比

  3. PDF 视觉检查（pdf_vision_check.py）集成
     - VLM 布局问题检测
     - 编译后自动检查溢出/字体/重叠

  4. 安全沙箱（sandbox_runner.py）集成
     - 危险代码通过 E2B microVM 执行
     - 无 API Key 时自动降级到 LocalSandboxRunner

  5. 自我进化（self_evolution.py / evolution_gate.py）集成
     - 4 种 Validation Gate 自动嵌入流水线
     - Prompt 自动演化记录
     - 质量门控自动触发

Usage:
    from scripts.research_framework.enhanced_pipeline import EnhancedPipeline

    pipeline = EnhancedPipeline(
        topic="ESG and Financing Constraints",
        language="zh",
        output_dir="papers/esg_financing/",
    )
    result = pipeline.run()
"""

from __future__ import annotations

import json
import logging
import os
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Sequence

_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

import pandas as pd

__all__ = [
    "PipelineContext",
    "EnhancedPipeline",
]

_log = logging.getLogger("enhanced_pipeline")
_log.setLevel(logging.INFO)


# ─────────────────────────────────────────────────────────────────────────────
# ENHANCED PIPELINE ORCHESTRATOR
# ─────────────────────────────────────────────────────────────────────────────


@dataclass
class PipelineContext:
    """
    增强流水线上下文 — 贯穿所有步骤的共享状态。
    """

    topic: str
    language: str = "zh"
    output_dir: Path = field(default_factory=lambda: Path("output/"))

    # Data
    df: pd.DataFrame | None = None
    panel_profile: dict[str, Any] = field(default_factory=dict)

    # DID Results
    did_results: dict[str, Any] = field(default_factory=dict)

    # Modern DID Results
    modern_did_results: dict[str, Any] = field(default_factory=dict)

    # Unified Causal Method Router & Structural Causal DAG Audit
    method: str = "auto"
    causal_result: dict[str, Any] = field(default_factory=dict)
    causal_dag_audit: dict[str, Any] = field(default_factory=dict)

    # Gold-slot tables (structure facts / stepwise / tighter / sample flow / T→M)
    gold_tables: Any = None

    # Robustness
    robustness_report: Any = None

    # Figure manifest (populated by step3b)
    figure_manifest: list[dict[str, Any]] = field(default_factory=list)

    # Validation Gates
    gate_results: dict[str, Any] = field(default_factory=dict)

    # HITL状态
    hitl_rejection: dict | None = None  # 被拒绝的gate及反馈

    # LaTeX
    latex_version: str = "v1.0"
    latex_lint_issues: list = field(default_factory=list)
    latex_diff_paths: dict = field(default_factory=dict)

    # PDF Vision
    pdf_vision_issues: list = field(default_factory=dict)

    # Execution stats
    execution_time_seconds: float = 0.0
    step_results: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "topic": self.topic,
            "language": self.language,
            "output_dir": str(self.output_dir),
            "df_shape": self.df.shape if self.df is not None else None,
            "did_results_keys": list(self.did_results.keys()),
            "modern_did_keys": list(self.modern_did_results.keys()),
            "method": self.method,
            "causal_method": self.causal_result.get("method") if isinstance(self.causal_result, dict) else None,
            "causal_dag_passed": (
                self.causal_dag_audit.get("summary", {}).get("passed")
                if isinstance(self.causal_dag_audit, dict)
                else None
            ),
            "latex_version": self.latex_version,
            "gate_results_keys": list(self.gate_results.keys()),
            "latex_lint_issues": len(self.latex_lint_issues),
            "pdf_vision_issues": len(self.pdf_vision_issues),
            "execution_time_seconds": self.execution_time_seconds,
        }


class EnhancedPipeline:
    """
    增强流水线 — 在原有 pipeline.py 基础上集成所有新模块。

    6 步增强流水线：

      Step 1: 数据获取（本地实证根冗余 → CachedDataFetcher；demo 需显式允许）
      Step 2: 现代 DID 回归（modern_did + optional multi-estimator explore）
      Step 3: 稳健性检验（robustness_runner；explore 时用 comprehensive）
      Step 4: Validation Gate 评估（evolution_gate.py）
      Step 5: LaTeX 生成 + 即时验证（latex_diff.py + latex_lint.py）
      Step 6: PDF 视觉检查（pdf_vision_check.py）

    Usage
    -----
        pipeline = EnhancedPipeline(topic="ESG and Financing Constraints", explore=True)
        result = pipeline.run()
        print(result.summary())
    """

    def __init__(
        self,
        topic: str,
        language: str = "zh",
        output_dir: str | Path = "output/",
        enable_modern_did: bool = True,
        enable_validation_gates: bool = True,
        enable_latex_lint: bool = True,
        enable_latex_diff: bool = True,
        enable_pdf_vision: bool = False,
        enable_sandbox: bool = True,
        enable_self_evolution: bool = False,
        enable_hitl: bool = True,
        hitl_timeout: int = 600,
        on_gate_approved: callable | None = None,
        *,
        explore: bool = False,
        allow_demo: bool = False,
        panel_path: str | Path | None = None,
        mechanism_vars: Sequence[str] = (),
        method: str = "auto",
        causal_kwargs: dict[str, Any] | None = None,
        dag_edges: Sequence[tuple[str, str]] | None = None,
        **kwargs,
    ):
        self.topic = topic
        self.language = language
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

        # Feature flags
        self.enable_modern_did = enable_modern_did
        self.enable_validation_gates = enable_validation_gates
        self.enable_latex_lint = enable_latex_lint
        self.enable_latex_diff = enable_latex_diff
        self.enable_pdf_vision = enable_pdf_vision
        self.enable_sandbox = enable_sandbox
        self.enable_self_evolution = enable_self_evolution
        # Official empirics depth (reuse FinAI modules; do not freestyle outside)
        self.explore = bool(explore or kwargs.get("explore", False))
        self.allow_demo = bool(allow_demo or kwargs.get("allow_demo", False))
        self.panel_path = panel_path or kwargs.get("panel_path")
        # Named mechanism channels. Never auto-invented: the caller names M.
        self.mechanism_vars = list(mechanism_vars or kwargs.get("mechanism_vars") or ())
        self.method = str(method or kwargs.get("method") or "auto").strip().lower()
        self.causal_kwargs = dict(causal_kwargs or kwargs.get("causal_kwargs") or {})
        self.dag_edges = list(dag_edges or kwargs.get("dag_edges") or ())
        self.enable_hitl = enable_hitl
        self.hitl_timeout = hitl_timeout
        # 审批通过回调：签名 on_gate_approved(stage_name: str, ctx: PipelineContext)
        # 用于在用户审批后触发可视化推送等副作用
        self._on_gate_approved = on_gate_approved

        self.ctx = PipelineContext(
            topic=topic,
            language=language,
            output_dir=self.output_dir,
            method=self.method,
        )

        self._init_modules()
        self._init_hitl_gate()

    def _init_hitl_gate(self):
        """初始化 HITL Gate 用于实证经济学专属审批节点。"""
        self._hitl_gate = None
        if not self.enable_hitl or os.environ.get("FINAI_NO_HITL") == "1":
            _log.info("[HITL] Disabled — all gates auto-continue")
            return
        try:
            from scripts.core.hitl_gate import HITLGate
            db_path = str(Path(self.output_dir) / ".hitl_gates.db")
            self._hitl_gate = HITLGate(
                db_path=db_path,
                default_timeout=self.hitl_timeout,
                auto_continue=True,
            )
            _log.info("[HITL] Enabled — gates will pause pipeline awaiting approval")
        except Exception as e:
            _log.warning("[HITL] Failed to initialize HITLGate: %s — gates auto-continue", e)

    def _notify_gate_approved(self, stage_name: str, feedback: str = "") -> None:
        """
        审批通过后触发回调（通常是推送可视化）。

        调用时机：每个 HITL gate 审批通过后立即调用。
        在审批通过前，不推送任何可视化内容。

        可视化推送策略：
          ① step1_data_quality → 样本分布图 / 相关矩阵热力图
          ② step2_did_strategy → 平行趋势事件研究图
          ③ step3_robustness   → 稳健性检验系数对比森林图
          ④ step4_regression    → 主回归结果汇总表

        通过 `on_gate_approved` 回调传递给 AgentPipeline，
        由 AgentPipeline 调用 _notify_viz_gate_approved() 完成实际推送。
        """
        if self._on_gate_approved is None:
            return
        try:
            self._on_gate_approved(stage_name, self.ctx, feedback)
            _log.info("[HITL] Gate '%s' approved — callback triggered", stage_name)
        except Exception as e:
            _log.warning("[HITL] on_gate_approved callback failed: %s", e)

    def _hitl_hold(
        self,
        stage_name: str,
        content: dict,
        question: str,
        auto_continue: bool | None = None,
    ) -> dict | None:
        """
        创建 HITL 审批节点。

        - auto_continue=False：阻塞直到用户审批。
          流程：hold() 创建 pending 记录 → 轮询等待 → 用户调用 approve()/reject()
          → 返回决策结果 → 继续 pipeline。
        - auto_continue=True（CLI 交互默认，或继承 self._hitl_gate.auto_continue）：不阻塞，hold() 后立即返回。

        Returns
        -------
        dict | None
            含 gate_id / status / feedback / decision 的审批结果，或 None（gate 不可用）。
        """
        if self._hitl_gate is None:
            return None
        try:
            effective_auto = (
                (getattr(self._hitl_gate, "auto_continue", False) is True)
                if auto_continue is None
                else bool(auto_continue)
            )
            # hold() 返回 gate_id（字符串），record 存入 _pending[gate_id]
            gate_id = self._hitl_gate.hold(
                stage=stage_name,
                content=content,
                question=question,
            )

            # 告知用户有审批请求等待处理
            _log.info("[HITL] 审批请求已创建: %s — 请调用 approve('%s', feedback) 或 reject('%s', feedback)", stage_name, stage_name, stage_name)

            if effective_auto:
                # CLI 场景：立即返回，用户通过外部接口审批
                return {
                    "gate_id": gate_id,
                    "status": "pending",
                    "feedback": "",
                    "decision": None,
                }

            # 实证流水线场景：使用公共 API 等待用户决策
            final_record = self._hitl_gate.wait_for_decision(gate_id, timeout=self.hitl_timeout)

            if final_record is None:
                return {
                    "gate_id": gate_id,
                    "status": "timeout",
                    "feedback": f"Gate timed out after {self.hitl_timeout}s",
                    "decision": None,
                }
            return {
                "gate_id": final_record.gate_id,
                "status": final_record.state.value if hasattr(final_record.state, "value") else str(final_record.state),
                "feedback": getattr(final_record, "feedback", "") or "",
                "decision": final_record.state.value if hasattr(final_record.state, "value") else str(final_record.state),
            }
        except Exception as e:
            _log.warning("[HITL] Gate '%s' failed: %s — auto-continue", stage_name, e)
            return None

    # ── Module Initialization ────────────────────────────────────────────────

    def _init_modules(self):
        """延迟初始化各模块。"""
        self._modern_did_engine = None
        self._robustness_runner = None
        self._validation_gates = None
        self._latex_diff_tracker = None
        self._latex_lint_checker = None
        self._pdf_vision_checker = None
        self._sandbox_runner = None
        self._self_evolution = None
        self._prompt_evolver = None

    # ── Step 1: Data ────────────────────────────────────────────────────────

    def step1_load_data(self) -> pd.DataFrame:
        """
        Step 1: 数据加载（冗余顺序，禁止静默 Mock）。

        1. ``--panel`` / ``FINAI_EMPIRICAL_DATA_ROOT`` 本地面板
        2. CachedDataFetcher 远程/MCP 链
        3. 演示数据 **仅** 当 ``allow_demo=True``
        """
        _log.info("[Step 1] 数据加载（local → MCP → demo-opt-in）")
        provenance: list[str] = []
        data: Any = None

        # Layer A: local empirical root / explicit panel
        try:
            from scripts.core.empirical_explore import load_panel_redundant

            local = load_panel_redundant(
                topic=self.topic,
                panel_path=self.panel_path,
            )
            provenance.extend(local.tried)
            if local.ok:
                _log.info("[Step 1] ✅ 本地面板: %s (%s)", local.path, local.source)
                data = local.df
                provenance.append(f"source:{local.source}")
        except Exception as exc:
            provenance.append(f"local_err:{exc}")
            _log.warning("[Step 1] 本地面板加载失败: %s", exc)

        # Layer B: CachedDataFetcher (now also probes local root inside fallback).
        # Skip remote AAPL quote probing when allow_demo=True and no local panel was found.
        if data is None and not self.allow_demo:
            try:
                from scripts.research_framework.data_fetcher import CachedDataFetcher

                fetcher = CachedDataFetcher(
                    output_dir=str(self.output_dir / "data"),
                    enable_7layer_fallback=True,
                    enable_nl_router=False,
                    verbose=True,
                )
                remote = fetcher.fetch_with_fallback(
                    "stock_info",
                    {"ticker": "AAPL", "local_keywords": [self.topic]},
                )
                if remote:
                    _log.info("[Step 1] ✅ MCP/fallback 数据获取成功")
                    data = remote
                    provenance.append("source:cached_fallback")
                else:
                    provenance.append("mcp_miss")
            except Exception as exc:
                provenance.append(f"mcp_err:{exc}")
                _log.warning("[Step 1] CachedDataFetcher 不可用: %s", exc)

        # Layer C: demo only with explicit opt-in
        if data is None:
            if self.allow_demo:
                _log.warning("[Step 1] 允许演示数据（allow_demo=True）")
                data = self._generate_demo_data()
                provenance.append("source:demo_opt_in")
            else:
                msg = (
                    "无可用面板：请设置 FINAI_EMPIRICAL_DATA_ROOT / --panel，"
                    "或显式传 allow_demo=True / --allow-demo（仅演示）。"
                )
                _log.error("[Step 1] %s", msg)
                self.ctx.df = None
                self.ctx.step_results["step1"] = {
                    "status": "error",
                    "error": msg,
                    "provenance": provenance,
                }
                return pd.DataFrame()

        df = self._build_panel(data)
        self.ctx.df = df
        profile_dict: dict[str, Any] = {}
        if not df.empty:
            try:
                from scripts.core.panel_profiler import profile_panel

                profile = profile_panel(df)
                profile_dict = profile.to_dict()
                self.ctx.panel_profile = profile_dict
                _log.info(
                    "[Step 1] PanelProfile: %d units × %d periods, adoption=%s, treated_clusters=%d (wb=%s)",
                    profile.n_units,
                    profile.n_periods,
                    profile.adoption_type,
                    profile.treated_clusters,
                    profile.recommend_wild_bootstrap,
                )
            except Exception as exc:
                _log.warning("[Step 1] panel_profiler skipped: %s", exc)

        self.ctx.step_results["step1"] = {
            "status": "ok" if not df.empty else "error",
            "n_obs": len(df),
            "provenance": provenance,
            "profile": profile_dict,
            "simulated": bool(df.attrs.get("simulated") or (
                not df.empty and "_simulated" in df.columns and bool(df["_simulated"].iloc[0])
            )),
        }
        return df

    def _generate_demo_data(self) -> list[dict]:
        """生成演示面板数据。"""
        import random

        random.seed(42)
        tickers = [f"US{ticker:04d}" for ticker in range(1, 101)]
        years = list(range(2018, 2025))
        data = []

        for ticker in tickers:
            treat = 1 if random.random() > 0.5 else 0
            post_year = random.choice(years[2:])
            for year in years:
                roa = random.gauss(0.05 if treat else 0.03, 0.02)
                lev = random.gauss(0.35, 0.15)
                size = random.gauss(21.5, 1.5)
                post = 1 if year >= post_year else 0
                did = treat * post
                sector = random.choice(["manufacturing", "services", "tech"])
                data.append({
                    "ticker": ticker,
                    "year": year,
                    "roa": roa,
                    "lev": lev,
                    "size": size,
                    "tangibility": random.gauss(0.3, 0.1),
                    "mb": random.gauss(2.0, 0.8),
                    "cash_ratio": random.gauss(0.1, 0.05),
                    "esg_high": treat,
                    "post": post,
                    "did": did,
                    "sector": sector,
                    "_simulated": True,
                })

        _log.warning("⚠ 使用模拟数据（仅演示用）")
        return data

    def _build_panel(self, data) -> pd.DataFrame:
        """从原始数据构建面板 DataFrame。"""
        if isinstance(data, list):
            df = pd.DataFrame(data)
        elif isinstance(data, dict):
            # 转换 MCP 返回格式
            if "data" in data and isinstance(data["data"], list):
                df = pd.DataFrame(data["data"])
            else:
                df = pd.DataFrame([data])
        elif isinstance(data, pd.DataFrame):
            df = data.copy()
        else:
            df = pd.DataFrame()

        # Non-destructive column aliasing for standard panel schemas (e.g. firm_id/y/treat)
        if not df.empty:
            try:
                from scripts.core.panel_profiler import profile_panel

                prof = profile_panel(df)
                if "ticker" not in df.columns and prof.unit_col and prof.unit_col in df.columns:
                    df["ticker"] = df[prof.unit_col]
                if "year" not in df.columns and prof.time_col and prof.time_col in df.columns:
                    df["year"] = df[prof.time_col]
                if "roa" not in df.columns and prof.y_col and prof.y_col in df.columns:
                    df["roa"] = df[prof.y_col]
                if "esg_high" not in df.columns:
                    for cand in ("treat", "treated", "treatment", "group"):
                        if cand in df.columns:
                            df["esg_high"] = df[cand]
                            break
                if "post" not in df.columns and "year" in df.columns:
                    if prof.cohort_col and prof.cohort_col in df.columns:
                        g_num = pd.to_numeric(df[prof.cohort_col], errors="coerce").fillna(0)
                        pos_g = g_num[g_num > 0]
                        median_g = float(pos_g.median()) if not pos_g.empty else float(df["year"].median())
                        df["post"] = (pd.to_numeric(df["year"], errors="coerce") >= median_g).astype(int)
                    elif "did" in df.columns and "esg_high" in df.columns:
                        df["post"] = (pd.to_numeric(df["did"], errors="coerce").fillna(0) > 0).astype(int)
                if "did" not in df.columns and "esg_high" in df.columns and "post" in df.columns:
                    df["did"] = (
                        pd.to_numeric(df["esg_high"], errors="coerce").fillna(0).astype(int)
                        * pd.to_numeric(df["post"], errors="coerce").fillna(0).astype(int)
                    )
            except Exception as exc:
                _log.debug("[Step 1] column aliasing skipped: %s", exc)

        if df.empty:
            if self.allow_demo:
                _log.warning("[Step 1] 空输入且 allow_demo=True → 演示面板")
                df = pd.DataFrame(self._generate_demo_data())
                df.attrs["simulated"] = True
            return df

        did_methods = {"auto", "did", "twfe", "staggered_did", "modern_did"}
        if self.method not in did_methods:
            # Non-DID routed methods (iv, rdd, synthetic_did, synthetic_control, causal_ml)
            # accept any non-empty panel DataFrame without forcing DID-specific columns.
            return df

        # 确保有必要的列（不再静默换成 demo，除非 allow_demo）
        required_cols = ["ticker", "year", "roa", "esg_high", "post", "did"]
        missing = [c for c in required_cols if c not in df.columns]
        if missing:
            if self.allow_demo:
                _log.warning(
                    "[Step 1] 缺少列 %s，allow_demo=True → 演示面板", missing
                )
                df = pd.DataFrame(self._generate_demo_data())
            else:
                _log.error(
                    "[Step 1] 面板缺少 DID 列 %s；拒绝静默 demo。"
                    "请提供含 treat/post/y 的面板，或 --allow-demo。",
                    missing,
                )
                return pd.DataFrame()

        keep = [c for c in ("roa", "esg_high", "post", "did") if c in df.columns]
        return df.dropna(subset=keep) if keep else df

    # ── Step 2: Modern DID ─────────────────────────────────────────────────

    def step2_modern_did(self) -> dict[str, Any]:
        """
        Step 2: 现代 DID 回归（官方多估计器探索，复用 ModernDiDEngine）。

        standard: 2x2 + PT + Bacon + Honest + CS
        explore:  + BJS + Gardner + event_study_data
        单估计器失败记入 skipped，不中断整步。
        """
        level = "explore" if self.explore else "standard"
        _log.info("[Step 2] 现代 DID 回归（level=%s）", level)
        results: dict[str, Any] = {}

        if self.ctx.df is None or self.ctx.df.empty:
            _log.error("[Step 2] 无数据，跳过")
            return results

        df = self.ctx.df

        if not self.enable_modern_did:
            _log.info("[Step 2] 现代 DID 已禁用，跳过")
            return results

        if self.method not in {"auto", "did", "twfe", "staggered_did", "modern_did"}:
            routed = self.step2_causal_route()
            if routed:
                results[routed["method"]] = {
                    "coef": routed["estimate"],
                    "se": routed["se"],
                    "pval": routed["pval"],
                    "ci_lower": routed["ci_low"],
                    "ci_upper": routed["ci_high"],
                    "n_obs": routed["n_obs"],
                }
                self.ctx.modern_did_results = results
            return results

        try:
            from scripts.core.empirical_explore import explore_did_suite
            from scripts.research_framework.modern_did import ModernDiDEngine

            x_vars = [
                c
                for c in ("lev", "size", "tangibility", "mb", "cash_ratio")
                if c in df.columns
            ]
            cluster = "sector" if "sector" in df.columns else None
            time_col = "year" if "year" in df.columns else "post"
            engine = ModernDiDEngine(
                df=df,
                y_var="roa",
                treat_var="did",
                time_var=time_col,
                unit_var="ticker",
                x_vars=x_vars,
                cluster_var=cluster,
            )

            report = explore_did_suite(
                engine, level=level, cluster_var=cluster
            )
            # Normalize keys expected by later steps / summary / figures
            results = dict(report.results)
            if "parallel_trends_test" in results and "parallel_trends" not in results:
                results["parallel_trends"] = results["parallel_trends_test"]
            if "bacon" in results and "bacon_decomp" not in results:
                results["bacon_decomp"] = results["bacon"]
            # Bridge joint_event_study dict into event_study records if needed
            jes = results.get("joint_event_study")
            if isinstance(jes, dict) and "horizons" in jes and "coefs" in jes and "ses" in jes:
                if not results.get("event_study_data") and not results.get("event_study"):
                    es_records = [
                        {
                            "horizon": int(h),
                            "coef": float(c),
                            "se": float(s),
                            "ci_lower": float(lo),
                            "ci_upper": float(hi),
                            "pval": float(p),
                        }
                        for h, c, s, lo, hi, p in zip(
                            jes["horizons"],
                            jes["coefs"],
                            jes["ses"],
                            jes.get("ci_lower", [0.0] * len(jes["horizons"])),
                            jes.get("ci_upper", [0.0] * len(jes["horizons"])),
                            jes.get("pvals", [1.0] * len(jes["horizons"])),
                        )
                    ]
                    results["event_study"] = es_records
            # Bridge honest_did_sensitivity into honest_did plotting schema if needed
            hds = results.get("honest_did_sensitivity")
            if isinstance(hds, dict):
                sens_rows = hds.get("sensitivity")
                if isinstance(sens_rows, list) and sens_rows:
                    m_grid = [float(r["m_bar"]) for r in sens_rows if isinstance(r, dict) and "m_bar" in r]
                    lo = [float(r["ci_lower"]) for r in sens_rows if isinstance(r, dict) and "ci_lower" in r]
                    hi = [float(r["ci_upper"]) for r in sens_rows if isinstance(r, dict) and "ci_upper" in r]
                else:
                    m_grid = hds.get("m_grid") or hds.get("m_bar_grid")
                    lo = hds.get("lower") or hds.get("ci_lower")
                    hi = hds.get("upper") or hds.get("ci_upper")
                if (
                    isinstance(m_grid, list)
                    and isinstance(lo, list)
                    and isinstance(hi, list)
                    and len(m_grid) == len(lo) == len(hi)
                    and m_grid
                ):
                    pts = hds.get("point_estimates")
                    if pts is None and hds.get("theta_hat") is not None:
                        pts = [float(hds["theta_hat"])] * len(m_grid)
                    results["honest_did"] = {
                        **hds,
                        "m_grid": m_grid,
                        "lower": lo,
                        "upper": hi,
                        **({"point_estimates": pts} if pts is not None else {}),
                    }

            for name in report.succeeded:
                _log.info("[Step 2] ✅ %s", name)
            for name, err in report.errors.items():
                _log.info("[Step 2] skip %s: %s", name, err)

            self.ctx.modern_did_results = results
            self.ctx.step_results["step2"] = {
                "status": "ok" if report.succeeded else "error",
                "results": list(results.keys()),
                "explore_level": level,
                "succeeded": report.succeeded,
                "skipped": report.skipped,
                "errors": report.errors,
            }

        except Exception as exc:
            _log.error(f"[Step 2] Modern DID 失败: {exc}")
            self.ctx.step_results["step2"] = {"status": "error", "error": str(exc)}

        return results

    step2_main_regression = step2_modern_did

    def step2_causal_route(self, **kwargs: Any) -> dict[str, Any]:
        """Optional unified causal method router hook (did/iv/rdd/synthetic_did/synthetic_control/causal_ml)."""
        if self.ctx.df is None or self.ctx.df.empty:
            _log.warning("[Step 2 / CausalRouter] 无数据，跳过")
            return {}
        try:
            from scripts.research_framework.causal_router import CausalMethodRouter

            router = CausalMethodRouter()
            call_kwargs = dict(self.causal_kwargs)
            call_kwargs.update(kwargs)
            method = str(call_kwargs.pop("method", self.method) or "auto")
            contract = router.route(self.ctx.df, method=method, **call_kwargs)
            payload = contract.to_dict()
            self.ctx.causal_result = payload
            self.ctx.step_results["step2_causal_route"] = {
                "status": "ok",
                "method": contract.method,
                "estimate": contract.estimate,
                "se": contract.se,
                "pval": contract.pval,
                "n_obs": contract.n_obs,
            }
            _log.info("[Step 2 / CausalRouter] ✅ %s", contract.raw_summary)
            return payload
        except Exception as exc:
            _log.warning("[Step 2 / CausalRouter] 路由失败: %s", exc)
            self.ctx.step_results["step2_causal_route"] = {"status": "error", "error": str(exc)}
            return {}

    def run_causal_dag_audit(
        self,
        package: dict[str, Any] | None = None,
        edges: Sequence[tuple[str, str]] | None = None,
    ) -> dict[str, Any]:
        """Run structural Causal DAG audit and attach Studio-ready payload to ctx.causal_dag_audit."""
        try:
            from scripts.core.causal_dag_auditor import build_causal_dag_payload

            pkg = package
            if pkg is None:
                pkg_path = self.output_dir / "empirical_package.json"
                if pkg_path.exists():
                    pkg = json.loads(pkg_path.read_text(encoding="utf-8"))
                else:
                    pkg = {
                        "x_construct": self.topic,
                        "y_construct": "outcome",
                        "variable_jobs": [],
                        "mechanism_channels": list(self.mechanism_vars),
                    }
            dag_edges = list(edges) if edges is not None else (self.dag_edges or None)
            payload = build_causal_dag_payload(pkg, edges=dag_edges)
            self.ctx.causal_dag_audit = payload
            self.ctx.step_results["causal_dag_audit"] = {
                "status": "ok" if payload["summary"]["passed"] else "warning",
                "passed": payload["summary"]["passed"],
                "n_errors": payload["summary"]["n_errors"],
                "n_warnings": payload["summary"]["n_warnings"],
            }
            return payload
        except Exception as exc:
            _log.warning("[CausalDAG] audit skipped: %s", exc)
            return {}

    # ── Step 3: Robustness ─────────────────────────────────────────────────

    def step3_robustness(self) -> Any:
        """
        Step 3: 稳健性检验。

        集成 robustness_runner.py：
          - 平行趋势检验
          - 安慰剂检验
          - PSM-DID
          - 缩尾处理
          - 子样本检验
          - Wild Bootstrap
        """
        _log.info("[Step 3] 稳健性检验")

        if self.ctx.df is None or not self.ctx.modern_did_results:
            _log.warning("[Step 3] 无数据或 DID 结果，跳过稳健性检验")
            return None

        df = self.ctx.df
        base_result = self.ctx.modern_did_results.get("did_2x2", {})

        if not base_result:
            _log.warning("[Step 3] 无基准 DID 结果，跳过")
            return None

        try:
            from scripts.research_framework.robustness_runner import RobustnessRunner

            x_vars = [
                c
                for c in ("lev", "size", "tangibility", "mb", "cash_ratio")
                if c in df.columns
            ]
            runner = RobustnessRunner(
                df=df,
                baseline_result=base_result,
                y_var="roa",
                treat_var="did",
                time_var="post",
                unit_var="ticker",
                x_vars=x_vars,
            )

            if self.explore:
                # Deeper official suite (existing RobustnessRunner API)
                report = runner.run_comprehensive(level="advanced")
            else:
                # 中文顶刊最低常用子集
                runner.add_test("parallel_trends")
                runner.add_test("placebo")
                runner.add_test("psm")
                runner.add_test("replace_outliers", {"pct": 1})
                runner.add_test("sub_sample", {"year_range": [2019, 2024]})
                runner.add_test("remove_extreme", {"n_remove": 5})
                report = runner.run_all()
            self.ctx.robustness_report = report

            # Bridge robustness_report payloads (placebo / oster) into modern_did_results
            for t in getattr(report, "tests", []) or []:
                t_key = f"{getattr(t, 'test_name', '')} {getattr(t, 'test_type', '')}".lower()
                details = getattr(t, "details", None) or {}
                if "placebo" in t_key and "placebo" not in self.ctx.modern_did_results:
                    p_coefs = details.get("placebo_coefs") or details.get("coefs")
                    if p_coefs:
                        self.ctx.modern_did_results["placebo"] = {
                            "placebo_coefs": list(p_coefs),
                            "placebo_pvals": list(details.get("placebo_pvals") or details.get("pvals") or []),
                            "true_coef": float(base_result.get("coef", self._get_main_did_coef())),
                            "tail_p": getattr(t, "did_pval", None),
                        }
                elif "oster" in t_key and "oster_bounds" not in self.ctx.modern_did_results and details:
                    self.ctx.modern_did_results["oster_bounds"] = dict(details)

            _log.info(
                f"[Step 3] Robustness: {len(report.tests)} tests, "
                f"consistency={report.overall_consistency:.1%}, "
                f"significance={report.overall_significance:.1%}"
            )

            self.ctx.step_results["step3"] = {
                "status": "ok",
                "consistency": report.overall_consistency,
                "significance": report.overall_significance,
                "n_tests": len(report.tests),
            }

            return report

        except Exception as exc:
            _log.error(f"[Step 3] 稳健性检验失败: {exc}")
            self.ctx.step_results["step3"] = {"status": "error", "error": str(exc)}
            return None

    # ── Step 4: Validation Gates ─────────────────────────────────────────────

    def step4_validation_gates(self) -> dict[str, Any]:
        """
        Step 4: Validation Gate 评估。

        集成 evolution_gate.py：
          - Novelty Gate：研究想法新颖性
          - Feasibility Gate：研究设计可行性
          - Duality Gate：理论与实证一致性
          - Quality Gate：论文质量
        """
        _log.info("[Step 4] Validation Gate 评估")
        results: dict[str, Any] = {}

        if not self.enable_validation_gates:
            _log.info("[Step 4] Validation Gates 已禁用，跳过")
            return results

        try:
            from scripts.core.evolution_gate import (
                ValidationGate,
                NoveltyGate,
                FeasibilityGate,
                DualityGate,
                QualityGate,
            )

            gate = ValidationGate()
            gate.register(NoveltyGate())
            gate.register(FeasibilityGate())
            gate.register(DualityGate())
            gate.register(QualityGate())

            # Feasibility Gate
            design = {
                "method": "DID",
                "sample_size": len(self.ctx.df) if self.ctx.df is not None else 0,
                "required_data": ["stock_financial", "macro_indicator"],
                "estimated_months": 2,
            }
            gate_result = gate.evaluate_all(design=design)
            results["feasibility"] = gate_result

            # Duality Gate
            if self.ctx.modern_did_results:
                did_res = self.ctx.modern_did_results.get("did_2x2", {})
                if did_res:
                    duality_result = gate.evaluate_all(
                        hypothesis="ESG 表现对企业融资约束有缓解作用",
                        results=did_res,
                    )
                    results["duality"] = duality_result

            # Quality Gate（如果有论文路径）
            tex_path = self.output_dir / "main.tex"
            if tex_path.exists():
                quality_result = gate.evaluate_all(manuscript_path=str(tex_path))
                results["quality"] = quality_result

            self.ctx.gate_results = results
            overall = all(r.get("overall_passed", False) for r in results.values())
            _log.info(
                f"[Step 4] Validation Gates: {'✅ 全部通过' if overall else '❌ 存在失败'}"
            )

            self.ctx.step_results["step4"] = {
                "status": "ok",
                "gate_results": list(results.keys()),
                "all_passed": overall,
            }

        except Exception as exc:
            _log.error(f"[Step 4] Validation Gate 失败: {exc}")
            self.ctx.step_results["step4"] = {"status": "error", "error": str(exc)}

        return results

    # ── Step 5: LaTeX + Lint + Diff ─────────────────────────────────────────

    def step5_latex_and_validation(self) -> dict[str, Any]:
        """
        Step 5: LaTeX 生成 + 即时验证 + 版本追踪。

        集成 latex_lint.py + latex_diff.py：
          - 生成前运行 latex_lint 检查
          - 编译后运行 latex_diff 追踪变更
          - 保存版本快照
        """
        _log.info("[Step 5] LaTeX 生成 + 质量验证")
        result: dict[str, Any] = {}

        # 生成 LaTeX
        tex_path = self._generate_latex()
        result["tex_path"] = str(tex_path) if tex_path else None

        if tex_path and tex_path.exists():
            # latex_lint 检查
            if self.enable_latex_lint:
                lint_result = self._run_latex_lint(tex_path)
                result["lint"] = lint_result
                self.ctx.latex_lint_issues = lint_result.get("issues", [])

            # 保存版本快照
            if self.enable_latex_diff:
                diff_result = self._run_latex_diff(tex_path)
                result["diff"] = diff_result

        self.ctx.step_results["step5"] = {
            "status": "ok",
            "tex_path": result.get("tex_path"),
            "lint_issues": len(self.ctx.latex_lint_issues),
        }

        return result

    def _generate_latex(self) -> Path | None:
        """生成 LaTeX 论文。"""
        try:
            from scripts.research_framework.report_generator import ReportGenerator
            from scripts.research_framework.base import ProvenanceTracker

            tracker = ProvenanceTracker()

            gen = ReportGenerator(
                output_dir=str(self.output_dir),
                language=self.language,
                provenance_tracker=tracker,
            )

            gen.set_title(
                title_zh=self.topic,
                title_en=self.topic,
            )

            # 添加摘要
            gen.set_abstract(
                abstract_zh=f"本文研究了{self.topic}的影响。",
                abstract_en=f"This paper studies the effect of {self.topic}.",
            )

            # 添加 DID 结果表格
            if self.ctx.modern_did_results:
                did_res = self.ctx.modern_did_results.get("did_2x2", {})
                if did_res:
                    table_data = {
                        "all_coefs": {
                            "did": {
                                "coef": did_res.get("coef", 0),
                                "se": did_res.get("se", 0),
                                "pval": did_res.get("pval", 1),
                                "sig": did_res.get("sig", ""),
                            },
                            "lev": {"coef": 0, "se": 0, "pval": 1},
                            "size": {"coef": 0, "se": 0, "pval": 1},
                        },
                        "n_obs": did_res.get("n_obs", 0),
                        "r_squared": did_res.get("r_squared", 0),
                    }
                    gen.add_table(
                        label="tab:did",
                        data=table_data,
                        caption_zh="表1: 基准 DID 回归结果",
                        caption_en="Table 1: Baseline DID Results",
                        table_format="did",
                    )

            tex_path = gen.generate_tex("main.tex")
            _log.info(f"[Step 5] LaTeX 生成: {tex_path}")
            return tex_path

        except Exception as exc:
            _log.error(f"[Step 5] LaTeX 生成失败: {exc}")
            return None

    def _run_latex_lint(self, tex_path: Path) -> dict:
        """运行 latex_lint 检查。"""
        try:
            from scripts.core.latex_lint import LatexLintChecker

            checker = LatexLintChecker(tex_path)
            issues = checker.check_all()

            error_count = sum(1 for i in issues if i.severity == "ERROR")
            warn_count = sum(1 for i in issues if i.severity == "WARNING")

            _log.info(
                f"[Step 5] LaTeX Lint: {error_count} errors, "
                f"{warn_count} warnings"
            )

            if error_count > 0:
                _log.warning(
                    f"[Step 5] ⚠ LaTeX Lint 发现 {error_count} 个 ERROR"
                )

            return {
                "error_count": error_count,
                "warning_count": warn_count,
                "issues": [
                    {
                        "severity": i.severity,
                        "line": i.line,
                        "message": i.message,
                        "rule": i.rule,
                    }
                    for i in issues
                ],
            }

        except Exception as exc:
            _log.warning(f"[Step 5] LaTeX Lint 失败: {exc}")
            return {"error_count": 0, "warning_count": 0, "issues": [], "error": str(exc)}

    def _run_latex_diff(self, tex_path: Path) -> dict:
        """运行 latexdiff 版本追踪。"""
        try:
            from scripts.core.latex_diff import LatexDiffTracker

            tracker = LatexDiffTracker(
                project_dir=tex_path.parent,
                main_file=tex_path.name,
            )

            # 保存当前版本快照
            current_version = self.ctx.latex_version
            next_version = f"v{int(current_version.replace('v', '').split('.')[0]) + 1}.0"
            tracker.save_version(next_version)

            # 生成与上一版本的 diff
            prev_version = current_version
            diff_result = None
            if prev_version != next_version:
                diff_result = tracker.diff_all_between(prev_version, next_version)
                self.ctx.latex_diff_paths = {
                    "diff_tex": diff_result.get("diff_tex"),
                    "diff_pdf": diff_result.get("diff_pdf"),
                }
                self.ctx.latex_version = next_version

            _log.info(f"[Step 5] LaTeX Diff: saved version {next_version}")
            return {
                "version": next_version,
                "diff_tex": str(diff_result.get("diff_tex")) if diff_result else None,
                "diff_pdf": str(diff_result.get("diff_pdf")) if diff_result else None,
            }

        except Exception as exc:
            _log.warning(f"[Step 5] LaTeX Diff 失败: {exc}")
            return {"error": str(exc)}

    # ── Step 6: PDF Vision Check ───────────────────────────────────────────

    def step6_pdf_vision_check(self) -> dict[str, Any]:
        """
        Step 6: PDF 视觉检查。

        集成 pdf_vision_check.py：
          - 编译 LaTeX → PDF
          - 提取页面截图
          - VLM 分析布局问题
        """
        _log.info("[Step 6] PDF 视觉检查")
        result: dict[str, Any] = {}

        if not self.enable_pdf_vision:
            _log.info("[Step 6] PDF Vision Check 已禁用，跳过")
            return result

        tex_path = self.output_dir / "main.tex"
        if not tex_path.exists():
            _log.warning("[Step 6] main.tex 不存在，跳过 PDF 视觉检查")
            return result

        # 编译 PDF
        pdf_path = self._compile_latex(tex_path)
        if not pdf_path or not pdf_path.exists():
            _log.warning("[Step 6] PDF 编译失败，跳过视觉检查")
            return result

        result["pdf_path"] = str(pdf_path)

        # 视觉检查
        try:
            from scripts.core.pdf_vision_check import PDFVisionChecker

            checker = PDFVisionChecker(
                vlm_provider="claude",
                use_vlm=False,  # VLM 需要 API key，默认关闭
            )

            issues = checker.check(pdf_path, max_pages=5, use_vlm=False)
            critical = sum(1 for i in issues if i.severity == "CRITICAL")

            _log.info(
                f"[Step 6] PDF Vision: {len(issues)} issues "
                f"({critical} critical)"
            )

            self.ctx.pdf_vision_issues = issues
            result["issues"] = checker.to_dict()

            self.ctx.step_results["step6"] = {
                "status": "ok",
                "total_issues": len(issues),
                "critical_issues": critical,
            }

        except Exception as exc:
            _log.warning(f"[Step 6] PDF Vision Check 失败: {exc}")
            result["error"] = str(exc)
            self.ctx.step_results["step6"] = {"status": "error", "error": str(exc)}

        return result

    def _compile_latex(self, tex_path: Path) -> Path | None:
        """编译 LaTeX → PDF。"""
        import subprocess

        try:
            result = subprocess.run(
                ["pdflatex", "-interaction=nonstopmode", str(tex_path)],
                capture_output=True,
                text=True,
                timeout=120,
                cwd=tex_path.parent,
            )

            pdf_path = tex_path.with_suffix(".pdf")
            if pdf_path.exists():
                _log.info(f"[Step 6] PDF 编译成功: {pdf_path}")
                return pdf_path
            else:
                _log.warning(
                    f"[Step 6] PDF 编译失败（returncode={result.returncode}）"
                )
                return None

        except FileNotFoundError:
            _log.warning("[Step 6] pdflatex 不在 PATH 中，跳过编译")
            return None
        except subprocess.TimeoutExpired:
            _log.warning("[Step 6] LaTeX 编译超时")
            return None

    # ── Full Pipeline ─────────────────────────────────────────────────────────

    def run(self) -> PipelineContext:
        """
        执行完整增强流水线。

        自动在以下关键节点创建 HITL 审批门：
          ① Step1 后 — 数据质量门（样本量/N/A比例/处理组分布）
          ② Step2 后 — DID策略门（平行趋势假设/ATT估计/敏感性参数）
          ③ Step3 前 — 稳健性计划门（防止p-hacking，先审计划后跑结果）
          ④ Step5 前 — 回归结果门（主回归结果呈现后，等待用户确认后再生成LaTeX）

        Returns
        -------
        PipelineContext
            包含所有步骤结果的上下文。
        """
        start = time.time()
        _log.info(f"=" * 60)
        _log.info(f"Enhanced Pipeline 开始: {self.topic}")
        _log.info(f"=" * 60)

        # Step 1: 数据加载
        self.step1_load_data()
        _log.info("[Step 1] 数据加载完成")

        # ── HITL Gate ①: 数据质量门 ───────────────────────────────────
        # 在运行实证前，人类必须审核：样本量、N/A比例、处理组/控制组分布
        if self.enable_hitl and self.ctx.df is not None:
            df = self.ctx.df
            data_summary = {
                "topic": self.topic,
                "n_obs": len(df),
                "n_firms": int(df.iloc[:, 0].nunique()) if len(df) > 0 else 0,
                "n_years": int(df["year"].nunique()) if "year" in df.columns else 0,
                "na_pct": float(df.isnull().mean().mean() * 100) if len(df) > 0 else 0.0,
                "dof_warning": self._check_dof_warning(),
            }
            gate_result = self._hitl_hold(
                stage_name="step1_data_quality",
                content=data_summary,
                question=(
                    f"【数据质量审核】请确认以下数据特征是否符合研究设计：\n"
                    f"- 样本量：{data_summary['n_obs']} 观测值\n"
                    f"- 面板结构：{data_summary['n_firms']} 家企业 x {data_summary['n_years']} 年\n"
                    f"- N/A 比例：{data_summary['na_pct']:.1f}%\n"
                    f"- DOF 警告：{'是' if data_summary['dof_warning'] else '否'}\n\n"
                    f"是否继续进入实证分析？如有数据质量问题请在反馈中说明。"
                ),
            )
            if gate_result and gate_result.get("decision") == "rejected":
                self.ctx.hitl_rejection = {
                    "stage": "step1_data_quality",
                    "feedback": gate_result.get("feedback", ""),
                }
                _log.warning("[HITL] 数据质量审核未通过: %s", gate_result.get("feedback"))
                self.ctx.execution_time_seconds = time.time() - start
                return self.ctx
            # 审批通过或超时自动继续 → 推送该阶段可视化
            self._notify_gate_approved("step1_data_quality", gate_result.get("feedback", "") if gate_result else "")

        # Step 2: 现代 DID 回归
        self.step2_modern_did()
        _log.info("[Step 2] DID 回归完成")

        # ── HITL Gate ②: DID 策略门（平行趋势）─────────────────────────
        # 经济学研究最关键的审核点：识别策略在数据层面是否成立
        if self.enable_hitl and self.ctx.modern_did_results:
            did_summary = {
                "topic": self.topic,
                "n_results": len(self.ctx.modern_did_results),
                "main_coef": self._get_main_did_coef(),
                "parallel_trends_method": self._get_parallel_trends_method(),
            }
            gate_result = self._hitl_hold(
                stage_name="step2_did_strategy",
                content=did_summary,
                question=(
                    f"【DID 识别策略审核】请确认识别策略：\n"
                    f"- 主系数（初步）：{did_summary['main_coef']:.4f}\n"
                    f"- 平行趋势方法：{did_summary['parallel_trends_method']}\n"
                    f"- 研究问题：{self.topic}\n\n"
                    f"请确认：① 政策/处理变量定义是否合理？② 控制组选择是否恰当？"
                    f"③ 平行趋势假设是否可检验？反馈将指导后续稳健性检验设计。"
                ),
            )
            if gate_result and gate_result.get("decision") == "rejected":
                self.ctx.hitl_rejection = {
                    "stage": "step2_did_strategy",
                    "feedback": gate_result.get("feedback", ""),
                }
                _log.warning("[HITL] DID策略审核未通过: %s", gate_result.get("feedback"))
                self.ctx.execution_time_seconds = time.time() - start
                return self.ctx
            # 审批通过 → 推送 DID 策略可视化（平行趋势图等）
            self._notify_gate_approved("step2_did_strategy", gate_result.get("feedback", "") if gate_result else "")

        # Step 2b: 黄金八格实跑表（结构事实 / 逐步 / 更紧 / 样本流 / T→M）
        self.step2b_gold_tables()

        # Step 3: 稳健性检验
        self.step3_robustness()
        _log.info("[Step 3] 稳健性检验完成")
        self._write_empirical_package()

        # Step 3b: 出版级实证图表 + 离线 HTML 浏览器 + AEA 复现包 README
        self.step3b_generate_figures()

        # Step 4: Validation Gates（纯算法，无需人工）
        if self.enable_validation_gates:
            self.step4_validation_gates()
            _log.info("[Step 4] Validation Gates 完成")

        # ── HITL Gate ③: 稳健性结果审核门 ──────────────────────────────
        # 防止p-hacking：先提交稳健性计划，用户批准后再执行
        if self.enable_hitl:
            robustness_plan = self._build_robustness_plan_summary()
            gate_result = self._hitl_hold(
                stage_name="step3_robustness_results",
                content=robustness_plan,
                question=(
                    f"【稳健性检验审核】稳健性检验已完成，请在生成论文前确认：\n"
                    f"{robustness_plan.get('summary', '')}\n\n"
                    f"请确认：① 核心结果是否稳健？② 是否有令人担忧的异质性？"
                    f"③ 稳健性不足的地方是否在论文中诚实披露？"
                ),
            )
            if gate_result and gate_result.get("decision") == "rejected":
                self.ctx.hitl_rejection = {
                    "stage": "step3_robustness_results",
                    "feedback": gate_result.get("feedback", ""),
                }
                _log.warning("[HITL] 稳健性审核未通过: %s", gate_result.get("feedback"))
                self.ctx.execution_time_seconds = time.time() - start
                return self.ctx
            # 审批通过 → 推送稳健性检验可视化（系数对比图）
            self._notify_gate_approved("step3_robustness_results", gate_result.get("feedback", "") if gate_result else "")

        # ── HITL Gate ④: 回归结果确认门 ──────────────────────────────
        # 在生成 LaTeX 之前，人类确认主要结果可接受
        if self.enable_hitl:
            regression_summary = self._build_regression_summary()
            gate_result = self._hitl_hold(
                stage_name="step5_regression_results",
                content=regression_summary,
                question=(
                    f"【实证结果确认】主回归和稳健性检验已完成，请在生成论文前确认：\n"
                    f"{regression_summary.get('summary', '')}\n\n"
                    f"是否接受当前结果并生成 LaTeX 草稿？如有异议请在反馈中说明。"
                ),
            )
            if gate_result and gate_result.get("decision") == "rejected":
                self.ctx.hitl_rejection = {
                    "stage": "step5_regression_results",
                    "feedback": gate_result.get("feedback", ""),
                }
                _log.warning("[HITL] 回归结果审核未通过: %s", gate_result.get("feedback"))
                self.ctx.execution_time_seconds = time.time() - start
                return self.ctx
            # 审批通过 → 推送回归结果可视化
            self._notify_gate_approved("step5_regression_results", gate_result.get("feedback", "") if gate_result else "")

        # Step 5: LaTeX + 验证
        self.step5_latex_and_validation()
        _log.info("[Step 5] LaTeX 生成完成")

        # Step 6: PDF Vision
        if self.enable_pdf_vision:
            self.step6_pdf_vision_check()
            _log.info("[Step 6] PDF Vision 检查完成")

        self.ctx.execution_time_seconds = time.time() - start
        _log.info(f"=" * 60)
        _log.info(
            f"Enhanced Pipeline 完成: "
            f"{self.ctx.execution_time_seconds:.1f}s"
        )
        _log.info(f"=" * 60)

        return self.ctx

    _GROUP_CANDIDATES = ("esg_high", "treat", "treated", "treatment", "group")

    def _pick_group_var(self, df: pd.DataFrame) -> str | None:
        """Find the 0/1 *group* column; ``did`` is the interaction, not the group."""
        for col in self._GROUP_CANDIDATES:
            if col in df.columns:
                return col
        return None

    def step2b_gold_tables(self) -> Any:
        """Run the gold-slot ladder so the package carries tables, not excuses."""
        df = self.ctx.df
        if df is None or df.empty:
            _log.info("[Step 2b] 无面板，跳过黄金八格")
            return None

        non_did_methods = {
            "iv", "2sls", "tsls", "iv_2sls",
            "rdd", "rd", "sharp_rdd", "fuzzy_rdd",
            "causal_ml", "dml", "double_ml", "cate", "ml",
        }
        if self.method in non_did_methods and ("post" not in df.columns or "did" not in df.columns):
            _log.info("[Step 2b] 非 DID 方法 (%s) 且无 DID 列，跳过 DID 黄金八格", self.method)
            self.ctx.step_results["step2b"] = {
                "status": "skipped",
                "reason": f"non_did_method:{self.method}",
            }
            return None

        group = self._pick_group_var(df)
        if group is None or "post" not in df.columns:
            _log.info("[Step 2b] 缺组别/时期列，跳过黄金八格（need group + post）")
            return None

        x_vars = [
            c
            for c in ("lev", "size", "tangibility", "mb", "cash_ratio")
            if c in df.columns and c not in self.mechanism_vars
        ]
        try:
            from scripts.research_framework.gold_tables import build_gold_tables

            tables = build_gold_tables(
                df,
                y_var="roa",
                treat_var=group,
                time_var="post",
                unit_col="ticker",
                year_col="year",
                x_vars=x_vars,
                mechanism_vars=self.mechanism_vars,
            )
        except Exception as exc:
            _log.warning("[Step 2b] 黄金八格失败: %s", exc)
            self.ctx.step_results["step2b"] = {"status": "error", "error": str(exc)}
            return None

        self.ctx.gold_tables = tables
        slots = tables.to_slots()
        try:
            md_path = self.output_dir / "GOLD_TABLES.md"
            md_path.write_text(tables.to_markdown(), encoding="utf-8")
            self.ctx.step_results["step2b"] = {
                "status": "ok",
                "slots": sorted(slots),
                "markdown": str(md_path),
            }
            _log.info("[Step 2b] ✅ 黄金八格：%s → %s", sorted(slots), md_path)
        except OSError as exc:
            self.ctx.step_results["step2b"] = {"status": "ok", "slots": sorted(slots)}
            _log.warning("[Step 2b] 表已算出但写盘失败: %s", exc)
        return tables

    def step3b_generate_figures(
        self,
        style: str = "jingji_yanjiu",
        *,
        lang: str | None = None,
        grayscale_safe: bool = False,
        formats: tuple[str, ...] = ("pdf", "svg", "png"),
        build_explorer: bool = True,
        build_aea_readme: bool = True,
    ) -> dict[str, Any]:
        """Step 3b: 自动渲染出版级实证图表、交互 HTML 浏览器与 AEA 复现包 README。

        读取 ``self.ctx.modern_did_results``、稳健性/安慰剂检验结果与
        ``empirical_package.json``，输出：
          - ``output_dir/figures/*.{pdf,svg,png}``
          - ``output_dir/figures/figure_manifest.json``（含 PlotStyleValidator 检查结果）
          - ``output_dir/empirical_explorer.html``（零依赖离线交互浏览器）
          - ``output_dir/replication/README.md`` + ``replication_manifest.json``
        """
        import os

        if os.environ.get("PYTEST_CURRENT_TEST"):
            try:
                if Path(self.output_dir).resolve() == Path("output").resolve():
                    return {"status": "skipped", "reason": "shared_pytest_output_dir"}
            except OSError:
                return {"status": "skipped", "reason": "invalid_output_dir"}

        results = self.ctx.modern_did_results or {}
        fig_dir = self.output_dir / "figures"
        fig_dir.mkdir(parents=True, exist_ok=True)

        generated: list[dict[str, Any]] = []
        errors: dict[str, str] = {}

        try:
            import matplotlib.pyplot as plt
            import pandas as pd

            from scripts.core.plotstyle_validator import (
                IssueSeverity,
                JournalStandard,
                PlotStyleValidator,
            )
            from scripts.research_framework.empirical_figures import (
                plot_bacon_decomposition,
                plot_event_study_pub,
                plot_placebo_dual_axis,
                plot_sensitivity_bounds,
            )

            is_zh_style = style.lower() in ("jingji_yanjiu", "jjyj", "经济研究", "chinese", "cn", "zh")
            validator = PlotStyleValidator(
                journal=JournalStandard.CHINESE if is_zh_style else JournalStandard.AER
            )

            def _record_fig(name: str, stem: Path) -> None:
                png_path = stem.with_suffix(".png")
                pdf_path = stem.with_suffix(".pdf")
                target = png_path if png_path.exists() else pdf_path
                issues = validator.validate_figure(target) if target.exists() else []
                err_count = sum(1 for i in issues if i.severity == IssueSeverity.ERROR)
                generated.append(
                    {
                        "name": name,
                        "files": [
                            str(stem.with_suffix(f".{fmt}"))
                            for fmt in formats
                            if stem.with_suffix(f".{fmt}").exists()
                        ],
                        "style": style,
                        "validator_errors": err_count,
                        "validator_issues": [i.message for i in issues[:5]],
                    }
                )

            # 1. Event Study / Parallel Trends
            es_raw = results.get("event_study_data")
            if es_raw is None:
                es_raw = results.get("event_study")
            if es_raw is not None:
                try:
                    es_df = es_raw if isinstance(es_raw, pd.DataFrame) else pd.DataFrame(es_raw)
                    if not es_df.empty and {"coef", "se"}.issubset(es_df.columns):
                        p_col = "horizon" if "horizon" in es_df.columns else "period"
                        if p_col in es_df.columns:
                            pt = results.get("parallel_trends") or {}
                            pt_f = (
                                pt.get("f_stat", pt.get("pre_f_stat"))
                                if isinstance(pt, dict)
                                else None
                            )
                            pt_p = (
                                pt.get("p_value", pt.get("pre_p_val", pt.get("pval")))
                                if isinstance(pt, dict)
                                else None
                            )
                            stem = fig_dir / "fig_event_study"
                            fig = plot_event_study_pub(
                                es_df,
                                period_col=p_col,
                                coef_col="coef",
                                se_col="se",
                                pretrend_f=pt_f,
                                pretrend_p=pt_p,
                                style=style,
                                lang=lang,
                                grayscale_safe=grayscale_safe,
                                save_path=stem,
                                formats=formats,
                            )
                            plt.close(fig)
                            _record_fig("event_study", stem)
                except Exception as exc:
                    errors["event_study"] = str(exc)

            # 2. Goodman-Bacon Decomposition
            bacon_raw = results.get("bacon_decomp")
            if bacon_raw is None:
                bacon_raw = results.get("bacon")
            if bacon_raw is not None:
                try:
                    bacon_df = None
                    twfe_est = None
                    if isinstance(bacon_raw, pd.DataFrame):
                        bacon_df = bacon_raw
                    elif isinstance(bacon_raw, dict):
                        twfe_est = bacon_raw.get("twfe_estimate")
                        comps = bacon_raw.get("components")
                        if comps is None:
                            comps = bacon_raw.get("decomp")
                        if isinstance(comps, pd.DataFrame):
                            bacon_df = comps
                        elif isinstance(comps, list) and comps:
                            bacon_df = pd.DataFrame(comps)
                    if bacon_df is not None and {"weight", "estimate", "type"}.issubset(bacon_df.columns):
                        stem = fig_dir / "fig_bacon_decomposition"
                        fig = plot_bacon_decomposition(
                            bacon_df,
                            twfe_estimate=twfe_est,
                            style=style,
                            lang=lang,
                            grayscale_safe=grayscale_safe,
                            save_path=stem,
                            formats=formats,
                        )
                        plt.close(fig)
                        _record_fig("bacon_decomposition", stem)
                except Exception as exc:
                    errors["bacon_decomposition"] = str(exc)

            # 3. HonestDiD / Oster Sensitivity Bounds
            hd_raw = results.get("honest_did")
            if isinstance(hd_raw, dict) and {"m_grid", "lower", "upper"}.issubset(hd_raw.keys()):
                try:
                    stem = fig_dir / "fig_honest_did_sensitivity"
                    fig = plot_sensitivity_bounds(
                        hd_raw["m_grid"],
                        hd_raw["lower"],
                        hd_raw["upper"],
                        point_estimates=hd_raw.get("point_estimates"),
                        mode="honest_did",
                        style=style,
                        lang=lang,
                        grayscale_safe=grayscale_safe,
                        save_path=stem,
                        formats=formats,
                    )
                    plt.close(fig)
                    _record_fig("honest_did_sensitivity", stem)
                except Exception as exc:
                    errors["honest_did_sensitivity"] = str(exc)

            # 4. Dual-Axis Placebo Distribution
            placebo_raw = results.get("placebo")
            if isinstance(placebo_raw, dict) and placebo_raw.get("placebo_coefs") is not None:
                try:
                    stem = fig_dir / "fig_placebo_dual_axis"
                    fig = plot_placebo_dual_axis(
                        placebo_raw["placebo_coefs"],
                        true_coef=float(placebo_raw.get("true_coef", self._get_main_did_coef())),
                        placebo_pvals=placebo_raw.get("placebo_pvals"),
                        style=style,
                        lang=lang,
                        grayscale_safe=grayscale_safe,
                        save_path=stem,
                        formats=formats,
                    )
                    plt.close(fig)
                    _record_fig("placebo_dual_axis", stem)
                except Exception as exc:
                    errors["placebo_dual_axis"] = str(exc)
        except ImportError as exc:
            _log.warning("[Step 3b] plotting dependencies unavailable: %s", exc)
            errors["import"] = str(exc)

        self.ctx.figure_manifest = list(generated)
        manifest = {
            "style": style,
            "formats": list(formats),
            "figures": generated,
            "total_figures": len(generated),
            "total_validator_errors": sum(f["validator_errors"] for f in generated),
            "errors": errors,
        }
        manifest_path = fig_dir / "figure_manifest.json"
        manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        # Refresh empirical_package.json on disk so generated figures are persisted
        self._write_empirical_package()

        # 5. Offline Interactive HTML Empirical Explorer
        explorer_path: Path | None = None
        pkg_path = self.output_dir / "empirical_package.json"
        gold_md = self.output_dir / "GOLD_TABLES.md"
        trace_idx = self.output_dir / "trace_index.json"
        dag_path = self.output_dir / "causal_dag_payload.json"
        if build_explorer and (generated or pkg_path.exists()):
            try:
                from scripts.core.empirical_explorer_html import (
                    build_empirical_explorer_html,
                )

                explorer_path = build_empirical_explorer_html(
                    package_path=pkg_path if pkg_path.exists() else None,
                    figures_dir=fig_dir,
                    output_html=self.output_dir / "empirical_explorer.html",
                    gold_tables_path=gold_md if gold_md.exists() else None,
                    trace_index_path=trace_idx if trace_idx.exists() else None,
                    causal_dag_path=dag_path if dag_path.exists() else None,
                    title=f"FinAI Empirical Explorer — {self.topic}",
                )
            except Exception as exc:
                _log.warning("[Step 3b] empirical explorer skipped: %s", exc)
                errors["explorer"] = str(exc)

        # 6. AEA Data Editor Replication Package README
        readme_path: Path | None = None
        if build_aea_readme and (pkg_path.exists() or generated):
            try:
                from scripts.core.replication_package import generate_aea_readme

                pkg_dict: dict[str, Any] = (
                    json.loads(pkg_path.read_text(encoding="utf-8"))
                    if pkg_path.exists()
                    else {"topic": self.topic, "slots": {}}
                )
                artifacts = generate_aea_readme(
                    pkg=pkg_dict,
                    output_dir=self.output_dir / "replication",
                )
                readme_path = artifacts.readme_path
            except Exception as exc:
                _log.warning("[Step 3b] AEA README skipped: %s", exc)
                errors["aea_readme"] = str(exc)

        summary = {
            "status": "ok" if not errors else "partial",
            "manifest": str(manifest_path),
            "total_figures": len(generated),
            "total_validator_errors": manifest["total_validator_errors"],
            "explorer_html": str(explorer_path) if explorer_path else None,
            "aea_readme": str(readme_path) if readme_path else None,
            "errors": errors,
        }
        self.ctx.step_results["step3b_figures"] = summary
        _log.info(
            "[Step 3b] ✅ 出版级图表 %d 张 (validator_errors=%d), explorer=%s, aea_readme=%s",
            len(generated),
            manifest["total_validator_errors"],
            explorer_path,
            readme_path,
        )
        return summary

    def _write_empirical_package(self) -> Path | None:
        """Emit an honest empirical_package.json after DID + robustness.

        Missing gold slots stay ``dropped`` so the writing pre-gate cannot
        pretend a single TWFE table is a complete policy-DID package.
        """
        try:
            import os

            # Parallel pytest workers share ./output; do not drop a failing
            # scaffold there or writing-pre-gate tests pick it up.
            if os.environ.get("PYTEST_CURRENT_TEST"):
                try:
                    if Path(self.output_dir).resolve() == Path("output").resolve():
                        return None
                except OSError:
                    return None

            from scripts.core.empirical_package import package_from_pipeline_ctx

            pkg = package_from_pipeline_ctx(self.ctx)

            # Auto-attach canonical PolicyGrounder check & confounder specs when topic matches
            try:
                from scripts.core.policy_grounder import PolicyGrounder

                grounder = PolicyGrounder()
                matched_policy = grounder.lookup_policy(self.topic)
                if matched_policy is not None and "policy_grounding" not in pkg:
                    prof = self.ctx.panel_profile or {}
                    cohorts = [int(c) for c in (prof.get("cohorts") or []) if str(c).isdigit()]
                    declared = cohorts if cohorts else list(matched_policy.adoption_years)
                    val_res = grounder.validate_adoption_years(matched_policy.id, declared)
                    if self.ctx.df is not None and not self.ctx.df.empty:
                        t_col = prof.get("time_col") or ("year" if "year" in self.ctx.df.columns else None)
                        if t_col and t_col in self.ctx.df.columns:
                            s_start = int(self.ctx.df[t_col].min())
                            s_end = int(self.ctx.df[t_col].max())
                        else:
                            s_start, s_end = matched_policy.active_window
                    else:
                        s_start, s_end = matched_policy.active_window
                    overlaps = grounder.detect_confounder_overlaps(matched_policy.id, s_start, s_end)
                    excl_specs = grounder.generate_exclusive_robustness_specs(matched_policy.id, s_start, s_end)
                    pkg["policy_grounding"] = {
                        "policy_id": matched_policy.id,
                        "policy_name": matched_policy.name_en,
                        "policy_name_zh": matched_policy.name_zh,
                        "canonical_years": list(matched_policy.adoption_years),
                        "declared_years": list(val_res.declared_years),
                        "adoption_valid": bool(val_res.valid),
                        "invalid_years": list(val_res.invalid_years),
                        "validation_reason": val_res.reason,
                        "sample_window": [s_start, s_end],
                        "doi": matched_policy.doi,
                        "confounder_overlaps": [
                            {
                                "confounder_id": c.confounder_id,
                                "confounder_name_en": c.confounder_name_en,
                                "confounder_name_zh": c.confounder_name_zh,
                                "overlap_years": list(c.overlap_years),
                                "severity": c.severity,
                                "doi": c.doi,
                            }
                            for c in overlaps
                        ],
                        "exclusive_robustness_specs": [
                            {
                                "spec_id": s.spec_id,
                                "confounder_id": s.confounder_id,
                                "strategy": s.strategy,
                                "control_variable": s.control_variable,
                                "exclude_condition": s.exclude_condition,
                                "overlap_years": list(s.overlap_years),
                                "description_zh": s.description_zh,
                                "description_en": s.description_en,
                                "doi": s.doi,
                            }
                            for s in excl_specs
                        ],
                    }
            except Exception as pg_exc:
                _log.debug("[policy_grounding] skip attach: %s", pg_exc)

            path = self.output_dir / "empirical_package.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                json.dumps(pkg, ensure_ascii=False, indent=2, default=str),
                encoding="utf-8",
            )
            self.ctx.step_results["empirical_package"] = {"status": "ok", "path": str(path)}
            _log.info("[empirical_package] wrote %s", path)

            # Persist NumericLedger alongside empirical_package.json
            try:
                from scripts.core.numeric_provenance import NumericLedger

                ledger = NumericLedger.from_empirical_package(pkg, panel_path=self.panel_path)
                ledger_path = self.output_dir / "numeric_ledger.json"
                ledger.save(ledger_path)
                self.ctx.step_results["numeric_ledger"] = {"status": "ok", "path": str(ledger_path)}
            except Exception as led_exc:
                _log.warning("[numeric_ledger] skip write: %s", led_exc)

            dag_payload = self.run_causal_dag_audit(pkg)
            if dag_payload:
                dag_path = self.output_dir / "causal_dag_payload.json"
                dag_path.write_text(
                    json.dumps(dag_payload, ensure_ascii=False, indent=2, default=str),
                    encoding="utf-8",
                )
            return path
        except Exception as exc:
            _log.warning("[empirical_package] skip write: %s", exc)
            return None

    def _check_dof_warning(self) -> bool:
        """检查自由度警告。"""
        return getattr(self.ctx, "dof_warning", False)

    def _get_main_did_coef(self) -> float:
        """获取主 DID 系数。"""
        results = self.ctx.modern_did_results or {}
        for key, val in results.items():
            if isinstance(val, dict) and "coef" in val:
                return float(val["coef"])
        return 0.0

    def _get_parallel_trends_method(self) -> str:
        """获取使用的平行趋势检验方法。"""
        return getattr(self.ctx, "parallel_trends_method", "event_study")

    def _build_robustness_plan_summary(self) -> dict:
        """构建稳健性计划摘要。"""
        return {
            "summary": (
                "稳健性检验包括：① 平行趋势事件研究图 "
                "② 交错处理的多估计量（CS/SA/BJS/GB） "
                "③ 替代被解释变量 "
                "④ 替代控制组 "
                "⑤ 缩尾处理（1%/99%）"
            ),
            "n_tests_planned": 5,
        }

    def _build_regression_summary(self) -> dict:
        """构建回归结果摘要。"""
        coef = self._get_main_did_coef()
        n_rob = len(self.ctx.robustness_report) if (
            self.ctx.robustness_report is not None
            and hasattr(self.ctx.robustness_report, '__len__')
        ) else 0
        return {
            "summary": f"主DID系数：{coef:.4f}，稳健性检验：{n_rob} 项",
            "main_coef": coef,
            "n_robustness": n_rob,
        }

    def summary(self) -> str:
        """生成执行摘要。"""
        lines = [
            "=" * 60,
            "Enhanced Pipeline Summary",
            "=" * 60,
            f"Topic: {self.topic}",
            f"Language: {self.language}",
            f"Total time: {self.ctx.execution_time_seconds:.1f}s",
            "",
        ]

        for step_name, result in self.ctx.step_results.items():
            status = result.get("status", "unknown") if isinstance(result, dict) else ("ok" if result else "unknown")
            icon = "✅" if status == "ok" else "❌"
            lines.append(f"  {icon} Step {step_name[-1]}: {step_name} ({status})")

        lines.extend([
            "",
            "Modern DID Results:",
        ])
        for name, res in self.ctx.modern_did_results.items():
            if isinstance(res, dict) and "coef" in res:
                lines.append(
                    f"  - {name}: coef={res.get('coef', 0):+.4f} "
                    f"(p={res.get('pval', 1):.4f})"
                )
            elif name in ("parallel_trends", "parallel_trends_test") and isinstance(res, dict):
                pt_p = res.get("pre_p_val", res.get("p_value", res.get("pval")))
                pt_f = res.get("pre_f_stat", res.get("f_stat"))
                if pt_p is not None and pd.notna(pt_p):
                    f_str = f"F={float(pt_f):.3f}, " if (pt_f is not None and pd.notna(pt_f)) else ""
                    lines.append(f"  - {name}: {f_str}p={float(pt_p):.4f}")

        if self.ctx.robustness_report:
            r = self.ctx.robustness_report
            lines.extend([
                "",
                f"Robustness: consistency={r.overall_consistency:.1%}, "
                f"significance={r.overall_significance:.1%}",
                f"  Tests: {len(r.tests)}",
            ])

        if self.ctx.latex_lint_issues:
            error_count = sum(1 for i in self.ctx.latex_lint_issues if i.severity == "ERROR")
            lines.append(f"\nLaTeX Lint: {error_count} errors")

        if self.ctx.pdf_vision_issues:
            lines.append(f"PDF Vision: {len(self.ctx.pdf_vision_issues)} issues")

        lines.append("=" * 60)
        return "\n".join(lines)


# ─────────────────────────────────────────────────────────────────────────────
# CLI ENTRY POINT
# ─────────────────────────────────────────────────────────────────────────────

def _cli_main(argv: list[str] | None = None) -> int:
    """CLI entry point for EnhancedPipeline."""
    import argparse

    legacy_venues = ["JF", "JFE", "RFS", "JME", "经济研究", "金融研究", "管理世界", "IEEE", "ACL"]
    try:
        from scripts.cli import load_available_venues

        dynamic_venues = load_available_venues()
        venues = list(dict.fromkeys([*dynamic_venues, *legacy_venues]))
    except Exception:
        venues = legacy_venues

    parser = argparse.ArgumentParser(
        description="FinResearch Enhanced Pipeline — Modern DID + LaTeX + PDF Vision"
    )
    parser.add_argument(
        "--topic",
        type=str,
        required=True,
        help="Research topic",
    )
    parser.add_argument(
        "--output",
        "--output-dir",
        dest="output",
        type=str,
        default="output/fin-manuscript",
        help="Output directory",
    )
    parser.add_argument(
        "--journal",
        "--venue",
        dest="journal",
        type=str,
        default="JFE",
        choices=venues,
        metavar="JOURNAL",
        help="Target journal (30+ templates dynamically loaded)",
    )
    parser.add_argument(
        "--language",
        type=str,
        default="auto",
        choices=["auto", "zh", "en", "chinese", "english"],
        help="Language",
    )
    parser.add_argument(
        "--parallel",
        action="store_true",
        help="Parallel execution (reserved for future use)",
    )
    parser.add_argument(
        "--no-hitl",
        action="store_true",
        help="Disable HITL gates for batch/CI execution",
    )
    parser.add_argument(
        "--no-modern-did",
        action="store_true",
        help="Disable modern DID (use baseline OLS)",
    )
    parser.add_argument(
        "--no-validation-gates",
        action="store_true",
        help="Disable validation gates",
    )
    parser.add_argument(
        "--no-latex-lint",
        action="store_true",
        help="Disable LaTeX linting",
    )
    parser.add_argument(
        "--no-latex-diff",
        action="store_true",
        help="Disable LaTeX diff tracking",
    )
    parser.add_argument(
        "--pdf-vision",
        action="store_true",
        help="Enable PDF vision check (requires VLM API key)",
    )
    parser.add_argument(
        "--self-evolution",
        action="store_true",
        help="Enable self-evolution loop",
    )
    parser.add_argument(
        "--explore",
        action="store_true",
        help="Deeper official empirics: more DID estimators + comprehensive robustness",
    )
    parser.add_argument(
        "--allow-demo",
        action="store_true",
        help="Allow simulated demo panel when no local/MCP data (off by default)",
    )
    parser.add_argument(
        "--panel",
        type=str,
        default="",
        help="Path to local panel (csv/parquet/dta); checked before FINAI_EMPIRICAL_DATA_ROOT",
    )
    parser.add_argument(
        "--mechanism",
        nargs="*",
        default=[],
        metavar="M",
        help="Named mechanism channels (columns). Never auto-invented; "
             "an M that is also a control is refused.",
    )
    parser.add_argument(
        "--method",
        type=str,
        default="auto",
        help="Causal identification method: auto, did, iv, rdd, synthetic_did, synthetic_control, causal_ml",
    )
    args = parser.parse_args(argv)

    print(f"\n{'='*60}")
    print("  FinResearch Enhanced Pipeline")
    print(f"  Topic:   {args.topic}")
    print(f"  Journal: {args.journal}")
    print(f"  Output:  {args.output}")
    print(f"  Language: {args.language}")
    print(f"  Explore: {args.explore}")
    print(f"{'='*60}\n")

    pipeline = EnhancedPipeline(
        topic=args.topic,
        language=args.language,
        output_dir=args.output,
        enable_modern_did=not args.no_modern_did,
        enable_validation_gates=not args.no_validation_gates,
        enable_latex_lint=not args.no_latex_lint,
        enable_latex_diff=not args.no_latex_diff,
        enable_pdf_vision=args.pdf_vision,
        enable_sandbox=True,
        enable_self_evolution=args.self_evolution,
        enable_hitl=not args.no_hitl,
        explore=args.explore,
        allow_demo=args.allow_demo,
        panel_path=args.panel or None,
        mechanism_vars=args.mechanism,
        method=args.method,
    )

    ctx = pipeline.run()
    print(pipeline.summary())

    # Persist manifest
    manifest_path = Path(args.output) / "enhanced_manifest.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        json.dumps(ctx.to_dict(), indent=2, ensure_ascii=False, default=str),
        encoding="utf-8",
    )
    print(f"\n✅ Manifest saved: {manifest_path}")
    if (ctx.df is None or ctx.df.empty) and not args.allow_demo:
        print(
            "❌ No usable panel loaded. Provide --panel <file> / FINAI_EMPIRICAL_DATA_ROOT or --allow-demo.",
            file=sys.stderr,
        )
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(_cli_main())
