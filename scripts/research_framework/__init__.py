"""research_framework — Generic academic paper & causal econometrics framework.

Uses PEP 562 lazy ``__getattr__`` so importing lightweight submodules (such as
``scripts.research_framework.base`` or ``scripts.research_framework.causal_router``)
completes in milliseconds without eagerly loading optional heavy third-party
stacks (``sklearn``, ``statsmodels``, ``linearmodels``, ``arch``, ``lifelines``,
``docx``, ``matplotlib``) until the requested class or function is accessed.
"""

from __future__ import annotations

import importlib
from pathlib import Path
from typing import Any

# Mapping: exported_name -> (submodule_name, attr_name, optional_fallback_none)
_EXPORTS: dict[str, tuple[str, str, bool]] = {
    # Provenance & data sources (shared via base.py)
    "DataSource": ("base", "DataSource", False),
    "ProvenanceTracker": ("base", "ProvenanceTracker", False),
    "DataProvenance": ("base", "DataProvenance", False),
    # Data fetching
    "DataFetcher": ("data_fetcher", "DataFetcher", False),
    "CachedDataFetcher": ("data_fetcher", "CachedDataFetcher", False),
    "ProxyVariableBuilder": ("data_fetcher", "ProxyVariableBuilder", False),
    "MCPCallError": ("data_fetcher", "MCPCallError", False),
    # A-share specialized variables
    "AShareVariableFetcher": ("a_share_variables", "AShareVariableFetcher", False),
    "AShareVariable": ("a_share_variables", "AShareVariable", False),
    "VariableAvailability": ("a_share_variables", "VariableAvailability", False),
    "VariableResult": ("a_share_variables", "VariableResult", False),
    "VariableSpec": ("a_share_variables", "VariableSpec", False),
    "VARIABLE_REGISTRY": ("a_share_variables", "VARIABLE_REGISTRY", False),
    # Policy experiment database
    "PolicyDatabase": ("policy_database", "PolicyDatabase", False),
    "load_policy_database": ("policy_database", "load_policy_database", False),
    # Financial charts
    "FinancialChartFactory": ("fin_charts", "FinancialChartFactory", True),
    "ChartConfig": ("fin_charts", "ChartConfig", True),
    "CHART_PRESETS": ("fin_charts", "CHART_PRESETS", True),
    # Regression
    "RegressionEngine": ("regression_engine", "RegressionEngine", True),
    "_extract": ("regression_engine", "_extract", True),
    "_fmt": ("regression_engine", "_fmt", True),
    # Report generation
    "ReportGenerator": ("report_generator", "ReportGenerator", False),
    "TableFormatter": ("report_generator", "TableFormatter", False),
    # Data validation
    "ProvinceDataValidator": ("data_validator", "ProvinceDataValidator", False),
    # Pipeline
    "main": ("pipeline", "main", True),
    "run_did": ("pipeline", "run_did", True),
    "check_dof": ("pipeline", "check_dof", True),
    "extract": ("pipeline", "extract", True),
    "fmt_coef": ("pipeline", "fmt_coef", True),
    "did_to_latex": ("pipeline", "did_to_latex", True),
    # Gold-slot tables & publication empirical figures
    "EconomicMagnitude": ("gold_tables", "EconomicMagnitude", False),
    "LadderColumn": ("gold_tables", "LadderColumn", False),
    "MechanismRow": ("gold_tables", "MechanismRow", False),
    "GoldTableSet": ("gold_tables", "GoldTableSet", False),
    "build_gold_tables": ("gold_tables", "build_gold_tables", False),
    "figure_gate_from_event_study": ("gold_tables", "figure_gate_from_event_study", False),
    "plot_event_study_pub": ("empirical_figures", "plot_event_study_pub", True),
    "plot_placebo_dual_axis": ("empirical_figures", "plot_placebo_dual_axis", True),
    "plot_bacon_decomposition": ("empirical_figures", "plot_bacon_decomposition", True),
    "plot_sensitivity_bounds": ("empirical_figures", "plot_sensitivity_bounds", True),
    "plot_heterogeneity_forest_pub": ("empirical_figures", "plot_heterogeneity_forest_pub", True),
    "plot_grouped_event_study": ("empirical_figures", "plot_grouped_event_study", True),
    "plot_spec_curve": ("empirical_figures", "plot_spec_curve", True),
    # Enhanced pipeline
    "EnhancedPipeline": ("enhanced_pipeline", "EnhancedPipeline", False),
    "PipelineContext": ("enhanced_pipeline", "PipelineContext", False),
    # Unified 6-Method Causal Router (v0.6.0)
    "CausalMethodRouter": ("causal_router", "CausalMethodRouter", False),
    "CausalEstimateContract": ("causal_router", "CausalEstimateContract", False),
    "SUPPORTED_METHODS": ("causal_router", "SUPPORTED_METHODS", False),
    "METHOD_ALIASES": ("causal_router", "METHOD_ALIASES", False),
    "anderson_rubin_test": ("causal_router", "anderson_rubin_test", False),
    "mccrary_density_check": ("causal_router", "mccrary_density_check", False),
    # Debiased Text-as-Data Econometrics — DSL & PPI++ (v0.6.0)
    "DSLEstimator": ("dsl_ppi_econometrics", "DSLEstimator", False),
    "PPIRegressor": ("dsl_ppi_econometrics", "PPIRegressor", False),
    "StratifiedAuditSampler": ("dsl_ppi_econometrics", "StratifiedAuditSampler", False),
    "AuditSample": ("dsl_ppi_econometrics", "AuditSample", False),
    "DebiasedRegressionResult": ("dsl_ppi_econometrics", "DebiasedRegressionResult", False),
    # Diagnostic reporter
    "DiagnosticReporter": ("diagnostic_reporter", "DiagnosticReporter", False),
    "DiagnosticDecision": ("diagnostic_reporter", "DiagnosticDecision", False),
    "DiagnosticCheck": ("diagnostic_reporter", "DiagnosticCheck", False),
    "DiagnosticReport": ("diagnostic_reporter", "DiagnosticReport", False),
    # Panel IV / GMM
    "IVPanel": ("iv_panel", "IVPanel", False),
    "DynamicGMM": ("iv_panel", "DynamicGMM", False),
    "FamaMacBeth": ("iv_panel", "FamaMacBeth", False),
    "PanelDiagnostic": ("iv_panel", "PanelDiagnostic", False),
    "DynamicPanelDiagnostics": ("iv_panel", "DynamicPanelDiagnostics", False),
    # Multi-language journal templates
    "TemplateStyle": ("journal_templates_multilang", "TemplateStyle", False),
    "JournalTemplate": ("journal_templates_multilang", "JournalTemplate", False),
    "get_multilang_templates": ("journal_templates_multilang", "get_multilang_templates", False),
    "get_template": ("journal_templates_multilang", "get_template", False),
    "list_multilang_templates": ("journal_templates_multilang", "list_multilang_templates", False),
    "format_latex_preamble": ("journal_templates_multilang", "format_latex_preamble", False),
    # KOB decomposition
    "KOBDecomposition": ("kob_decomposition", "KOBDecomposition", False),
    "KOBResult": ("kob_decomposition", "KOBResult", False),
    "OaxacaBlinderDecomposition": ("kob_decomposition", "OaxacaBlinderDecomposition", False),
    "OaxacaResult": ("kob_decomposition", "OaxacaResult", False),
    "wage_decomposition": ("kob_decomposition", "wage_decomposition", False),
    "credit_gap_decomposition": ("kob_decomposition", "credit_gap_decomposition", False),
    "investment_decomposition": ("kob_decomposition", "investment_decomposition", False),
    "plot_decomposition": ("kob_decomposition", "plot_decomposition", False),
    "to_latex": ("kob_decomposition", "to_latex", False),
    # Leamer sensitivity
    "LeamerSensitivity": ("leamer_sensitivity", "LeamerSensitivity", False),
    "LeamerResult": ("leamer_sensitivity", "LeamerResult", False),
    "EbersteinMagnacSensitivity": ("leamer_sensitivity", "EbersteinMagnacSensitivity", False),
    "BoundingResult": ("leamer_sensitivity", "BoundingResult", False),
    "OlleyPakesEstimator": ("leamer_sensitivity", "OlleyPakesEstimator", False),
    "LevinsohnPetrinEstimator": ("leamer_sensitivity", "LevinsohnPetrinEstimator", False),
    "ContagionTest": ("leamer_sensitivity", "ContagionTest", False),
    "SpilloverIndex": ("leamer_sensitivity", "SpilloverIndex", False),
    "CreditRiskSensitivity": ("leamer_sensitivity", "CreditRiskSensitivity", False),
    "test_ar2": ("leamer_sensitivity", "test_ar2", False),
    "LeamerDynamicPanelDiagnostics": ("leamer_sensitivity", "DynamicPanelDiagnostics", False),
    # Finance sensitivity
    "OLSPLSSensitivity": ("finance_sensitivity", "OLSPLSSensitivity", False),
    # PRISMA compliance
    "PRISMAStage": ("prisma_compliance", "PRISMAStage", False),
    "PRISMAStageStatus": ("prisma_compliance", "PRISMAStageStatus", False),
    "GRADEQuality": ("prisma_compliance", "GRADEQuality", False),
    "SearchStrategy": ("prisma_compliance", "SearchStrategy", False),
    "ScreeningRecord": ("prisma_compliance", "ScreeningRecord", False),
    "PICOExtract": ("prisma_compliance", "PICOExtract", False),
    "ROBAssessment": ("prisma_compliance", "ROBAssessment", False),
    "PRISMAFlowchart": ("prisma_compliance", "PRISMAFlowchart", False),
    "PRISMAReport": ("prisma_compliance", "PRISMAReport", False),
    # Provenance RAG
    "ProvenanceRAG": ("provenance_rag", "ProvenanceRAG", False),
    "ProvenanceResult": ("provenance_rag", "ProvenanceResult", False),
    "NumberWithContext": ("provenance_rag", "NumberWithContext", False),
    "NumberExtractor": ("provenance_rag", "NumberExtractor", False),
    # Robustness runner
    "RobustnessRunner": ("robustness_runner", "RobustnessRunner", False),
    "RobustnessTest": ("robustness_runner", "RobustnessTest", False),
    "RobustnessReport": ("robustness_runner", "RobustnessReport", False),
    "oster_bounds": ("robustness_runner", "oster_bounds", False),
    "apply_fdr_correction": ("robustness_runner", "apply_fdr_correction", False),
    "summarize_robustness_with_fdr": ("robustness_runner", "summarize_robustness_with_fdr", False),
    "run_with_fdr_correction": ("robustness_runner", "run_with_fdr_correction", False),
    # Modern DID + HTE
    "ModernDiDEngine": ("modern_did", "ModernDiDEngine", True),
    "DiDEstimationResult": ("modern_did", "DiDEstimationResult", True),
    "EventStudyResult": ("modern_did", "EventStudyResult", True),
    "EstimatorUnavailableError": ("modern_did", "EstimatorUnavailableError", True),
    "CSDIDHTE": ("modern_did", "CSDIDHTE", True),
    "cs_did_hte": ("modern_did", "cs_did_hte", True),
    # PSM-DID, RDD, Synthetic DiD, Spatial, LP-DID, DDD, Panel QR, IFE/CCE
    "PSMDID": ("psm_did", "PSMDID", True),
    "PSMDIDResult": ("psm_did", "PSMDIDResult", True),
    "RDDEngine": ("rdd", "RDDEngine", False),
    "RDDResult": ("rdd", "RDDResult", False),
    "FuzzyRDDResult": ("rdd", "FuzzyRDDResult", False),
    "BandwidthResult": ("rdd", "BandwidthResult", False),
    "DensityTestResult": ("rdd", "DensityTestResult", False),
    "CovariateBalanceResult": ("rdd", "CovariateBalanceResult", False),
    "SyntheticDiDEngine": ("synthetic_did", "SyntheticDiDEngine", False),
    "SyntheticDiDResult": ("synthetic_did", "SyntheticDiDResult", False),
    "SpatialRegressionEngine": ("spatial_regression", "SpatialRegressionEngine", False),
    "SpatialEstimationResult": ("spatial_regression", "SpatialEstimationResult", False),
    "SpatialLagModel": ("spatial_regression", "SpatialLagModel", False),
    "SpatialErrorModel": ("spatial_regression", "SpatialErrorModel", False),
    "SpatialDurbinModel": ("spatial_regression", "SpatialDurbinModel", False),
    "SpatialPanelRE": ("spatial_regression", "SpatialPanelRE", False),
    "SpatialPanelFE": ("spatial_regression", "SpatialPanelFE", False),
    "LocalProjectionsDIDEngine": ("local_projections_did", "LocalProjectionsDIDEngine", False),
    "LPDIDResult": ("local_projections_did", "LPDIDResult", False),
    "TripleDiffDIDEngine": ("triple_diff_did", "TripleDiffDIDEngine", False),
    "DDDResult": ("triple_diff_did", "DDDResult", False),
    "PanelQuantileRegression": ("panel_quantile_regression", "PanelQuantileRegression", False),
    "PanelQuantileResult": ("panel_quantile_regression", "PanelQuantileResult", False),
    "InteractiveFixedEffects": ("interactive_fixed_effects", "InteractiveFixedEffects", False),
    "IFEResult": ("interactive_fixed_effects", "IFEResult", False),
    "CCEPanelEstimator": ("interactive_fixed_effects", "CCEPanelEstimator", False),
    # Synthetic control
    "SyntheticControlEngine": ("synthetic_control", "SyntheticControlEngine", False),
    "SCEstimationResult": ("synthetic_control", "SCEstimationResult", False),
    # Panel threshold regression
    "PanelThresholdRegression": ("panel_threshold_regression", "PanelThresholdRegression", False),
    "ThresholdResult": ("panel_threshold_regression", "ThresholdResult", False),
    "ThresholdModel": ("panel_threshold_regression", "ThresholdModel", False),
    # Mediation analysis
    "MediationTest": ("mediation_test", "MediationTest", False),
    "MediationResult": ("mediation_test", "MediationResult", False),
    "JiangTwoStepResult": ("mediation_test", "JiangTwoStepResult", False),
    "BaselineModerationResult": ("mediation_test", "BaselineModerationResult", False),
    "jiang_two_step": ("mediation_test", "jiang_two_step", False),
    "jiang_two_step_suite": ("mediation_test", "jiang_two_step_suite", False),
    "baseline_moderation": ("mediation_test", "baseline_moderation", False),
    "romano_wolf_stepdown": ("mediation_test", "romano_wolf_stepdown", False),
    # Panel VAR
    "PanelVAR": ("panel_var", "PanelVAR", True),
    "PanelVARResult": ("panel_var", "PanelVARResult", True),
    # Discrete choice
    "DiscreteChoiceModel": ("discrete_choice", "DiscreteChoiceModel", True),
    "DiscreteChoiceSuite": ("discrete_choice", "DiscreteChoiceSuite", True),
    "DiscreteChoiceResult": ("discrete_choice", "DiscreteChoiceResult", True),
    "MarginalEffectsResult": ("discrete_choice", "MarginalEffectsResult", True),
    # Volatility models
    "GARCHModel": ("volatility_models", "GARCHModel", True),
    "RealizedVolatility": ("volatility_models", "RealizedVolatility", True),
    "VolatilitySuite": ("volatility_models", "VolatilitySuite", True),
    "VolatilityResult": ("volatility_models", "VolatilityResult", True),
    "HARModel": ("volatility_models", "HARModel", True),
    # Time-varying models
    "TVPVAR": ("time_varying_models", "TVPVAR", True),
    "DCCGARCH": ("time_varying_models", "DCCGARCH", True),
    "TVPVARResult": ("time_varying_models", "TVPVARResult", True),
    "DCCGARCHResult": ("time_varying_models", "DCCGARCHResult", True),
    # Survival analysis
    "CoxPHModel": ("survival_analysis", "CoxPHModel", True),
    "KaplanMeier": ("survival_analysis", "KaplanMeier", True),
    "SurvivalSuite": ("survival_analysis", "SurvivalSuite", True),
    "SurvivalResult": ("survival_analysis", "SurvivalResult", True),
    # Causal ML
    "CausalForest": ("causal_ml", "CausalForest", True),
    "DoubleML": ("causal_ml", "DoubleML", True),
    "CausalMLSuite": ("causal_ml", "CausalMLSuite", True),
    "CausalMLResult": ("causal_ml", "CausalMLResult", True),
    "HeterogeneityReport": ("causal_ml", "HeterogeneityReport", True),
    # Panel cointegration
    "PanelCointegrationTest": ("panel_cointegration", "PanelCointegrationTest", True),
    "PanelECM": ("panel_cointegration", "PanelECM", True),
    "CointegrationResult": ("panel_cointegration", "CointegrationResult", True),
    "ECMResult": ("panel_cointegration", "ECMResult", True),
    # Green bond premium
    "GreenBondFactorModel": ("green_bond_model", "GreenBondFactorModel", True),
    "GreenBondResult": ("green_bond_model", "GreenBondResult", True),
    "GreenBondESGModel": ("green_bond_model", "GreenBondESGModel", True),
    # Options IV surface
    "IVSurfaceBuilder": ("options_iv_surface", "IVSurfaceBuilder", True),
    "IVSurfaceResult": ("options_iv_surface", "IVSurfaceResult", True),
    "IVSurfaceModel": ("options_iv_surface", "IVSurfaceModel", True),
    "ImpliedVolatilityEngine": ("options_iv_surface", "ImpliedVolatilityEngine", True),
    # Vuong non-nested hypothesis test + Clarke test
    "VuongTest": ("vuong_test", "VuongTest", False),
    "VuongResult": ("vuong_test", "VuongResult", False),
    "vuong_did_vs_rdd": ("vuong_test", "vuong_did_vs_rdd", False),
    "ClarkeTest": ("vuong_test", "ClarkeTest", False),
    "ClarkeTestEN": ("vuong_test", "ClarkeTestEN", False),
    "vuong_different_controls": ("vuong_test", "vuong_different_controls", False),
    "vuong_different_samples": ("vuong_test", "vuong_different_samples", False),
    "vuong_linear_vs_logit": ("vuong_test", "vuong_linear_vs_logit", False),
    # Data/control catalogs
    "FirmControl": ("a_share_firm_controls", "FirmControl", True),
    "list_controls": ("a_share_firm_controls", "list_controls", True),
    "get_control": ("a_share_firm_controls", "get_control", True),
    "compute_controls": ("a_share_firm_controls", "compute_controls", True),
    "CarbonETSConfig": ("china_carbon_events", "CarbonETSConfig", True),
    "build_carbon_ets_panel": ("china_carbon_events", "build_carbon_ets_panel", True),
    "carbon_ets_regression_template": ("china_carbon_events", "carbon_ets_regression_template", True),
    "ChinaPolicyEvent": ("china_policy_events", "ChinaPolicyEvent", True),
    "get_china_policy_event": ("china_policy_events", "get_event", True),
    "list_china_policy_events": ("china_policy_events", "list_events", True),
}

__all__ = list(_EXPORTS.keys())


def __getattr__(name: str) -> Any:
    target = _EXPORTS.get(name)
    if target is not None:
        mod_name, attr_name, optional_none = target
        try:
            module = importlib.import_module(f"scripts.research_framework.{mod_name}")
            value = getattr(module, attr_name)
        except ImportError:
            if optional_none:
                value = None
            else:
                raise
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
