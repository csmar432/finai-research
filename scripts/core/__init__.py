"""Core modules for the economic research agent.

Uses PEP 562 lazy module ``__getattr__`` so importing lightweight stdlib-only
submodules (such as ``scripts.core.empirical_package``,
``scripts.core.delivery_contract``, or ``scripts.core.paid_source_notifier``)
does not eagerly pull in heavy optional dependencies like ``openai`` via
``session -> llm_gateway -> ai_router``.
"""
from __future__ import annotations

import importlib
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from scripts.core.adversarial_referee import (
        AdversarialRefereeAgent,
        AdversarialReport,
        AttackResult,
        FalsificationExecutor,
        RefereeResponseBuilder,
    )
    from scripts.core.causal_dag_auditor import (
        CausalDAG,
        CausalDAGAuditor,
        DAGAuditReport,
        audit_package_dag,
        build_causal_dag_payload,
    )
    from scripts.core.empirical_catalog import (
        AuditDecision,
        DatasetProfile,
        EmpiricalCatalog,
        ProxyLaunderingAuditor,
    )
    from scripts.core.ide_harness_setup import (
        HARNESS_REGISTRY,
        detect_installed_harnesses,
        install_harness,
        list_supported_harnesses,
    )
    from scripts.core.langsmith_integration import (
        LangSmithTracer,
        LocalTracer,
        get_tracer,
        traceable,
    )
    from scripts.core.memory import ContextUnit, ResearchMemory
    from scripts.core.novelty_engine import (
        NoveltyReport,
        ResearchTuple,
        StructuredNoveltyEngine,
    )
    from scripts.core.numeric_provenance import (
        LedgerEntry,
        NumericAuditReport,
        NumericLedger,
        bind_and_audit_manuscript,
        compile_latex_macros,
        render_macros_in_text,
    )
    from scripts.core.observability import (
        AgentObserver,
        EvaluationReport,
        EvaluationResult,
        LLMasJudge,
        MetricsCollector,
        OTelTracer,
        Span,
        StructuredLogger,
        get_observer,
        reset_observer,
        wrap_llm_gateway,
        wrap_tool_selector,
    )
    from scripts.core.planner import ResearchPlanner, Task, TaskStatus, TaskType
    from scripts.core.policy_grounder import (
        PolicyGrounder,
        PolicyRecord,
        PolicyValidationResult,
    )
    from scripts.core.provenance import (
        ChartMetadata,
        ProvenanceNode,
        ProvenanceTracker,
        get_tracker,
        register_chart,
        register_data_source,
        reset_tracker,
        set_tracker,
    )
    from scripts.core.reflector import QUALITY_FLAGS, Evaluation, ResearchReflector
    from scripts.core.rr_workbench import (
        RefereeComment,
        RRWorkbench,
        build_rr_workbench_payload,
        write_rr_bundle,
    )
    from scripts.core.session import (
        ResearchSession,
        SessionConfig,
        SessionState,
        SessionStatus,
    )
    from scripts.core.tool_selector import (
        CostTier,
        ToolCapability,
        ToolResult,
        ToolSelection,
        ToolSelector,
    )

_EXPORTS: dict[str, tuple[str, str]] = {
    # LangSmith / Tracing
    "LangSmithTracer": ("langsmith_integration", "LangSmithTracer"),
    "LocalTracer": ("langsmith_integration", "LocalTracer"),
    "get_tracer": ("langsmith_integration", "get_tracer"),
    "traceable": ("langsmith_integration", "traceable"),
    # Memory
    "ContextUnit": ("memory", "ContextUnit"),
    "ResearchMemory": ("memory", "ResearchMemory"),
    # Observability
    "AgentObserver": ("observability", "AgentObserver"),
    "EvaluationReport": ("observability", "EvaluationReport"),
    "EvaluationResult": ("observability", "EvaluationResult"),
    "LLMasJudge": ("observability", "LLMasJudge"),
    "MetricsCollector": ("observability", "MetricsCollector"),
    "OTelTracer": ("observability", "OTelTracer"),
    "Span": ("observability", "Span"),
    "StructuredLogger": ("observability", "StructuredLogger"),
    "get_observer": ("observability", "get_observer"),
    "reset_observer": ("observability", "reset_observer"),
    "wrap_llm_gateway": ("observability", "wrap_llm_gateway"),
    "wrap_tool_selector": ("observability", "wrap_tool_selector"),
    # Planner
    "ResearchPlanner": ("planner", "ResearchPlanner"),
    "Task": ("planner", "Task"),
    "TaskStatus": ("planner", "TaskStatus"),
    "TaskType": ("planner", "TaskType"),
    # Provenance
    "ChartMetadata": ("provenance", "ChartMetadata"),
    "ProvenanceNode": ("provenance", "ProvenanceNode"),
    "ProvenanceTracker": ("provenance", "ProvenanceTracker"),
    "get_tracker": ("provenance", "get_tracker"),
    "register_chart": ("provenance", "register_chart"),
    "register_data_source": ("provenance", "register_data_source"),
    "reset_tracker": ("provenance", "reset_tracker"),
    "set_tracker": ("provenance", "set_tracker"),
    # Reflector
    "Evaluation": ("reflector", "Evaluation"),
    "QUALITY_FLAGS": ("reflector", "QUALITY_FLAGS"),
    "ResearchReflector": ("reflector", "ResearchReflector"),
    # Session
    "ResearchSession": ("session", "ResearchSession"),
    "SessionConfig": ("session", "SessionConfig"),
    "SessionState": ("session", "SessionState"),
    "SessionStatus": ("session", "SessionStatus"),
    # Tool selector
    "CostTier": ("tool_selector", "CostTier"),
    "ToolCapability": ("tool_selector", "ToolCapability"),
    "ToolResult": ("tool_selector", "ToolResult"),
    "ToolSelection": ("tool_selector", "ToolSelection"),
    "ToolSelector": ("tool_selector", "ToolSelector"),
    # v0.6.0 Flagship Core Engines
    # Numeric Provenance Ledger (\empval{} / {{emp:...}})
    "NumericLedger": ("numeric_provenance", "NumericLedger"),
    "LedgerEntry": ("numeric_provenance", "LedgerEntry"),
    "NumericAuditReport": ("numeric_provenance", "NumericAuditReport"),
    "compile_latex_macros": ("numeric_provenance", "compile_latex_macros"),
    "render_macros_in_text": ("numeric_provenance", "render_macros_in_text"),
    "bind_and_audit_manuscript": ("numeric_provenance", "bind_and_audit_manuscript"),
    # Executable Adversarial Referee
    "AdversarialRefereeAgent": ("adversarial_referee", "AdversarialRefereeAgent"),
    "FalsificationExecutor": ("adversarial_referee", "FalsificationExecutor"),
    "RefereeResponseBuilder": ("adversarial_referee", "RefereeResponseBuilder"),
    "AdversarialReport": ("adversarial_referee", "AdversarialReport"),
    "AttackResult": ("adversarial_referee", "AttackResult"),
    # Empirical Catalog & Proxy-Laundering Auditor
    "EmpiricalCatalog": ("empirical_catalog", "EmpiricalCatalog"),
    "ProxyLaunderingAuditor": ("empirical_catalog", "ProxyLaunderingAuditor"),
    "DatasetProfile": ("empirical_catalog", "DatasetProfile"),
    "AuditDecision": ("empirical_catalog", "AuditDecision"),
    # Policy Grounder
    "PolicyGrounder": ("policy_grounder", "PolicyGrounder"),
    "PolicyRecord": ("policy_grounder", "PolicyRecord"),
    "PolicyValidationResult": ("policy_grounder", "PolicyValidationResult"),
    # Structured 5-Tuple Novelty Engine
    "StructuredNoveltyEngine": ("novelty_engine", "StructuredNoveltyEngine"),
    "ResearchTuple": ("novelty_engine", "ResearchTuple"),
    "NoveltyReport": ("novelty_engine", "NoveltyReport"),
    # Structural Causal DAG Auditor
    "CausalDAGAuditor": ("causal_dag_auditor", "CausalDAGAuditor"),
    "CausalDAG": ("causal_dag_auditor", "CausalDAG"),
    "DAGAuditReport": ("causal_dag_auditor", "DAGAuditReport"),
    "audit_package_dag": ("causal_dag_auditor", "audit_package_dag"),
    "build_causal_dag_payload": ("causal_dag_auditor", "build_causal_dag_payload"),
    # R&R Workbench
    "RRWorkbench": ("rr_workbench", "RRWorkbench"),
    "RefereeComment": ("rr_workbench", "RefereeComment"),
    "write_rr_bundle": ("rr_workbench", "write_rr_bundle"),
    "build_rr_workbench_payload": ("rr_workbench", "build_rr_workbench_payload"),
    # 36-IDE / Agent Harness Installer
    "HARNESS_REGISTRY": ("ide_harness_setup", "HARNESS_REGISTRY"),
    "install_harness": ("ide_harness_setup", "install_harness"),
    "detect_installed_harnesses": ("ide_harness_setup", "detect_installed_harnesses"),
    "list_supported_harnesses": ("ide_harness_setup", "list_supported_harnesses"),
}

__all__ = list(_EXPORTS.keys())


def __getattr__(name: str) -> Any:
    target = _EXPORTS.get(name)
    if target is not None:
        mod_name, attr_name = target
        module = importlib.import_module(f"scripts.core.{mod_name}")
        value = getattr(module, attr_name)
        globals()[name] = value
        return value
    if not name.startswith("_"):
        pkg_dir = Path(__file__).resolve().parent
        if (pkg_dir / f"{name}.py").is_file() or (pkg_dir / name / "__init__.py").is_file():
            submod = importlib.import_module(f"{__name__}.{name}")
            globals()[name] = submod
            return submod
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
