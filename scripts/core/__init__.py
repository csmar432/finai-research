"""Core modules for the economic research agent.

Uses PEP 562 lazy module ``__getattr__`` so importing lightweight stdlib-only
submodules (such as ``scripts.core.empirical_package``,
``scripts.core.delivery_contract``, or ``scripts.core.paid_source_notifier``)
does not eagerly pull in heavy optional dependencies like ``openai`` via
``session -> llm_gateway -> ai_router``.
"""
from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from scripts.core.langsmith_integration import (
        LangSmithTracer,
        LocalTracer,
        get_tracer,
        traceable,
    )
    from scripts.core.memory import ContextUnit, ResearchMemory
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
}

__all__ = [
    # Memory
    "ResearchMemory",
    "ContextUnit",
    # Provenance
    "ProvenanceNode",
    "ProvenanceTracker",
    "ChartMetadata",
    "register_chart",
    "register_data_source",
    "get_tracker",
    "set_tracker",
    "reset_tracker",
    # Planner
    "ResearchPlanner",
    "Task",
    "TaskStatus",
    "TaskType",
    # Reflector
    "Evaluation",
    "QUALITY_FLAGS",
    "ResearchReflector",
    # Session
    "ResearchSession",
    "SessionConfig",
    "SessionState",
    "SessionStatus",
    # Tool selector
    "CostTier",
    "ToolCapability",
    "ToolSelection",
    "ToolResult",
    "ToolSelector",
    # Observability
    "AgentObserver",
    "Span",
    "MetricsCollector",
    "LLMasJudge",
    "StructuredLogger",
    "OTelTracer",
    "EvaluationResult",
    "EvaluationReport",
    "wrap_llm_gateway",
    "wrap_tool_selector",
    "get_observer",
    "reset_observer",
    # LangSmith / Tracing
    "LangSmithTracer",
    "LocalTracer",
    "get_tracer",
    "traceable",
]


def __getattr__(name: str) -> Any:
    target = _EXPORTS.get(name)
    if target is not None:
        mod_name, attr_name = target
        module = importlib.import_module(f"scripts.core.{mod_name}")
        value = getattr(module, attr_name)
        globals()[name] = value
        return value
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
