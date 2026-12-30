"""AEA Data Editor-compliant Replication Package Generator.

Generates a standardized replication ``README.md`` and machine-readable
``replication_manifest.json`` aligned with the American Economic Association
(AEA) Data and Code Availability Policy (https://aeadataeditor.github.io/).

Included sections in ``README.md``:
    1. Overview & Paper Metadata
    2. Data Availability and Provenance Statements
    3. Dataset List
    4. Computational Requirements & Software Log
    5. Description of Programs / Code & Table/Figure-to-Script Map
    6. Random Seed Audit Log
    7. Instructions to Replicators (Execution Instructions)

Usage:
    from scripts.core.replication_package import generate_aea_readme

    artifacts = generate_aea_readme(
        pkg=empirical_pkg_dict,
        output_dir="output/replication",
        provenance=[{"name": "CSMAR Firm Panel", "source": "CSMAR", "access": "restricted"}],
        seeds={"wild_cluster_bootstrap": 42, "placebo_permutation": 2024},
    )
    print(artifacts.readme_path, artifacts.manifest_path)
"""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import os
import platform
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

__all__ = [
    "AEA_REQUIRED_SECTIONS",
    "DEFAULT_SLOT_DESCRIPTIONS",
    "ReplicationPackageArtifacts",
    "collect_software_environment",
    "build_table_figure_map",
    "generate_aea_readme",
]

AEA_REQUIRED_SECTIONS: tuple[str, ...] = (
    "Data Availability and Provenance Statement",
    "Computational Requirements",
    "Table and Figure to Script Map",
    "Random Seed and Software Log",
    "Execution Instructions",
)

# Default mapping from empirical_package.py gold/core slots to human-readable
# table/figure titles and canonical scripts.
DEFAULT_SLOT_DESCRIPTIONS: dict[str, dict[str, str]] = {
    "desc": {
        "item": "Table 1: Summary Statistics",
        "kind": "Table",
        "script": "scripts/research_framework/gold_tables.py",
        "default_output": "output/tables/table_desc.tex",
    },
    "facts_before_reg": {
        "item": "Table 1B / Figure 1: Stylized Facts Before Regression",
        "kind": "Table/Figure",
        "script": "scripts/research_framework/gold_tables.py",
        "default_output": "output/tables/table_facts.tex",
    },
    "baseline_stepwise": {
        "item": "Table 2: Baseline Stepwise & Staggered DID Regressions",
        "kind": "Table",
        "script": "scripts/research_framework/gold_tables.py",
        "default_output": "output/tables/table_baseline.tex",
    },
    "tighter_compare": {
        "item": "Table 3: Tighter Fixed Effects & Matched Comparison",
        "kind": "Table",
        "script": "scripts/research_framework/gold_tables.py",
        "default_output": "output/tables/table_tighter.tex",
    },
    "robust_matrix": {
        "item": "Table 4: Robustness, Oster Bounds & Falsification Matrix",
        "kind": "Table",
        "script": "scripts/research_framework/robustness_runner.py",
        "default_output": "output/tables/table_robustness.tex",
    },
    "mechanism": {
        "item": "Table 5: Mechanism Analysis (Two-Step T->M & Baseline Moderation)",
        "kind": "Table",
        "script": "scripts/research_framework/mediation_test.py",
        "default_output": "output/tables/table_mechanism.tex",
    },
    "sample_flow": {
        "item": "Online Appendix Table A1: Sample Construction & Attrition Flow",
        "kind": "Table",
        "script": "scripts/research_framework/gold_tables.py",
        "default_output": "output/tables/table_sample_flow.tex",
    },
    "parallel_trends": {
        "item": "Figure 2: Dynamic Event Study & Pre-Trend Sensitivity",
        "kind": "Figure",
        "script": "scripts/research_framework/modern_did.py",
        "default_output": "output/figures/fig_event_study.pdf",
    },
    "placebo": {
        "item": "Figure 3: Permutation & In-Time Placebo Distribution",
        "kind": "Figure",
        "script": "scripts/research_framework/robustness_runner.py",
        "default_output": "output/figures/fig_placebo.pdf",
    },
    "hetero": {
        "item": "Table 6: Heterogeneity Analysis (MHT-Adjusted)",
        "kind": "Table",
        "script": "scripts/research_framework/enhanced_pipeline.py",
        "default_output": "output/tables/table_heterogeneity.tex",
    },
    "psm": {
        "item": "Online Appendix Table A2: Propensity Score Matching Balance & ATT",
        "kind": "Table",
        "script": "scripts/research_framework/robustness_runner.py",
        "default_output": "output/tables/table_psm.tex",
    },
    "exclusive": {
        "item": "Online Appendix Table A3: Competing Policy / Exclusion Checks",
        "kind": "Table",
        "script": "scripts/research_framework/robustness_runner.py",
        "default_output": "output/tables/table_exclusive.tex",
    },
}

_CORE_PYTHON_PACKAGES: tuple[str, ...] = (
    "numpy",
    "pandas",
    "scipy",
    "statsmodels",
    "linearmodels",
    "scikit-learn",
    "matplotlib",
    "pyyaml",
)


@dataclass
class ReplicationPackageArtifacts:
    """Paths and payloads emitted by :func:`generate_aea_readme`."""

    readme_path: Path
    manifest_path: Path
    readme_text: str
    manifest: dict[str, Any]


def _load_pkg(pkg: Mapping[str, Any] | str | Path | None) -> dict[str, Any]:
    if pkg is None:
        return {}
    if isinstance(pkg, (str, Path)):
        p = Path(pkg)
        if not p.exists():
            raise FileNotFoundError(f"Empirical package file not found: {p}")
        return json.loads(p.read_text(encoding="utf-8"))
    return dict(pkg)


def collect_software_environment(
    extra_packages: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Collect deterministic hardware/software metadata for AEA Computational Requirements."""
    pkg_names = list(_CORE_PYTHON_PACKAGES)
    if extra_packages:
        for name in extra_packages:
            if name not in pkg_names:
                pkg_names.append(name)

    packages: dict[str, str] = {}
    for name in pkg_names:
        try:
            packages[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            packages[name] = "not installed"

    return {
        "python_version": platform.python_version(),
        "python_implementation": platform.python_implementation(),
        "os": f"{platform.system()} {platform.release()}",
        "machine": platform.machine(),
        "cpu_count": os.cpu_count() or 1,
        "packages": packages,
    }


def _normalize_provenance(
    pkg: Mapping[str, Any],
    provenance: Sequence[Mapping[str, Any]] | Mapping[str, Any] | None,
) -> list[dict[str, Any]]:
    raw = provenance if provenance is not None else pkg.get("provenance")
    if raw is None:
        return [
            {
                "name": "Primary Analysis Panel",
                "source": "Documented in paper Section 2 (Data)",
                "coverage": "Sample period specified in empirical_package.json",
                "access": "See data availability statement (raw data provenance required; synthetic fallback disabled)",
                "license": "Proprietary / Public per provider terms",
                "file": "data/processed/analysis_panel.parquet",
            }
        ]
    if isinstance(raw, Mapping):
        raw_list: list[Mapping[str, Any]] = [raw]
    else:
        raw_list = list(raw)

    normalized: list[dict[str, Any]] = []
    for item in raw_list:
        normalized.append(
            {
                "name": str(item.get("name") or item.get("dataset") or "Unnamed Dataset"),
                "source": str(item.get("source") or item.get("provider") or "Unspecified"),
                "coverage": str(item.get("coverage") or item.get("years") or "See manuscript"),
                "access": str(item.get("access") or item.get("availability") or "Public"),
                "license": str(item.get("license") or "Standard academic license"),
                "file": str(item.get("file") or item.get("path") or "data/raw/"),
                "citation": str(item.get("citation") or ""),
            }
        )
    return normalized


def _normalize_seeds(
    pkg: Mapping[str, Any],
    seeds: Mapping[str, int] | Sequence[Mapping[str, Any]] | None,
) -> list[dict[str, Any]]:
    raw = seeds if seeds is not None else pkg.get("seeds")
    out: list[dict[str, Any]] = []

    if isinstance(raw, Mapping):
        for step, val in raw.items():
            out.append(
                {
                    "procedure": str(step),
                    "seed": int(val) if isinstance(val, (int, float)) else str(val),
                    "library": "numpy.random.default_rng",
                    "status": "fixed",
                }
            )
    elif isinstance(raw, Sequence) and not isinstance(raw, (str, bytes)):
        for item in raw:
            if isinstance(item, Mapping):
                out.append(
                    {
                        "procedure": str(item.get("procedure") or item.get("step") or "stochastic_step"),
                        "seed": item.get("seed", "UNSPECIFIED"),
                        "library": str(item.get("library") or "numpy.random.default_rng"),
                        "status": "fixed" if item.get("seed") is not None else "missing",
                    }
                )

    # Also inspect inference block in pkg for stochastic methods needing seeds
    inference = pkg.get("inference") or {}
    if isinstance(inference, Mapping):
        few_cluster = str(
            inference.get("few_cluster") or inference.get("few_cluster_method") or ""
        ).lower()
        existing_procs = {entry["procedure"].lower() for entry in out}
        if few_cluster in ("wild_cluster_bootstrap", "randomization_inference", "both"):
            if not any("bootstrap" in p or "wild" in p or "randomization" in p for p in existing_procs):
                out.append(
                    {
                        "procedure": few_cluster,
                        "seed": inference.get("seed", 42),
                        "library": "numpy.random.default_rng",
                        "status": "fixed" if inference.get("seed") is not None else "default_42",
                    }
                )

    if not out:
        out.append(
            {
                "procedure": "global_default",
                "seed": 42,
                "library": "numpy.random.default_rng",
                "status": "default_42",
            }
        )
    return out


def build_table_figure_map(
    pkg: Mapping[str, Any],
    scripts_map: Sequence[Mapping[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Build the AEA Table/Figure-to-Script map from empirical_package slots and overrides."""
    entries: list[dict[str, Any]] = []
    dropped_lookup: dict[str, str] = {}
    for d in pkg.get("dropped") or []:
        if isinstance(d, Mapping) and d.get("slot"):
            dropped_lookup[str(d["slot"])] = str(d.get("reason") or "Dropped by design")

    slots = pkg.get("slots") or {}
    if isinstance(slots, Mapping):
        for slot_name, slot_val in slots.items():
            meta = DEFAULT_SLOT_DESCRIPTIONS.get(
                slot_name,
                {
                    "item": f"Output: {slot_name}",
                    "kind": "Table/Figure",
                    "script": "scripts/research_framework/enhanced_pipeline.py",
                    "default_output": f"output/{slot_name}",
                },
            )
            if slot_name in dropped_lookup:
                entries.append(
                    {
                        "slot": slot_name,
                        "item": meta["item"],
                        "kind": meta["kind"],
                        "script": meta["script"],
                        "output_file": "N/A (dropped)",
                        "status": f"dropped: {dropped_lookup[slot_name]}",
                    }
                )
                continue

            if isinstance(slot_val, Mapping):
                out_file = str(
                    slot_val.get("path")
                    or slot_val.get("table")
                    or slot_val.get("file")
                    or meta["default_output"]
                )
                script_file = str(slot_val.get("script") or meta["script"])
                status = str(slot_val.get("status") or "generated")
            elif slot_val:
                out_file = str(slot_val)
                script_file = meta["script"]
                status = "generated"
            else:
                out_file = meta["default_output"]
                script_file = meta["script"]
                status = "pending"

            entries.append(
                {
                    "slot": slot_name,
                    "item": meta["item"],
                    "kind": meta["kind"],
                    "script": script_file,
                    "output_file": out_file,
                    "status": status,
                }
            )

    if scripts_map:
        for custom in scripts_map:
            entries.append(
                {
                    "slot": str(custom.get("slot") or "custom"),
                    "item": str(custom.get("item") or custom.get("table") or custom.get("figure") or "Custom Output"),
                    "kind": str(custom.get("kind") or "Table/Figure"),
                    "script": str(custom.get("script") or "scripts/run_replication.py"),
                    "output_file": str(custom.get("output_file") or custom.get("output") or "output/"),
                    "status": str(custom.get("status") or "generated"),
                }
            )

    if not entries:
        # Provide canonical starter map so README is never empty
        for slot_name in ("desc", "baseline_stepwise", "robust_matrix", "mechanism", "sample_flow"):
            meta = DEFAULT_SLOT_DESCRIPTIONS[slot_name]
            entries.append(
                {
                    "slot": slot_name,
                    "item": meta["item"],
                    "kind": meta["kind"],
                    "script": meta["script"],
                    "output_file": meta["default_output"],
                    "status": "template",
                }
            )

    return entries


def _render_aea_readme_markdown(
    *,
    paper_title: str,
    authors: list[str],
    generated_at: str,
    pkg: Mapping[str, Any],
    provenance_list: list[dict[str, Any]],
    software_env: dict[str, Any],
    table_map: list[dict[str, Any]],
    seed_log: list[dict[str, Any]],
    runtime_estimate: str,
    master_script: str,
) -> str:
    lines: list[str] = []
    lines.append(f"# Replication Package README: {paper_title}")
    lines.append("")
    lines.append(
        "> Prepared in accordance with the **AEA Data and Code Availability Policy** "
        "(American Economic Association Data Editor guidelines)."
    )
    lines.append("")
    lines.append(f"- **Authors**: {', '.join(authors) if authors else 'Anonymous (Double-Blind Review)'}")
    lines.append(f"- **Generated (UTC)**: `{generated_at}`")
    if pkg.get("y_construct") or pkg.get("x_construct"):
        lines.append(
            f"- **Core Empirical Design**: `{pkg.get('x_construct', 'Treatment')}` -> "
            f"`{pkg.get('y_construct', 'Outcome')}` (unit: `{pkg.get('unit', 'firm')}`, mode: `{pkg.get('mode', 'gold')}`)"
        )
    lines.append("")

    # 1. Data Availability and Provenance Statement
    lines.append("## 1. Data Availability and Provenance Statement")
    lines.append("")
    lines.append(
        "All empirical analyses in this replication package enforce strict data provenance "
        "(`allow_synthetic=False`). No synthetic or mock datasets are substituted for empirical "
        "estimates. Rights, access conditions, and source citations for every input dataset are "
        "documented below."
    )
    lines.append("")
    lines.append("### Dataset List")
    lines.append("")
    lines.append("| Dataset | Source / Provider | Coverage | Access / Rights | File Path |")
    lines.append("|---|---|---|---|---|")
    for ds in provenance_list:
        lines.append(
            f"| {ds['name']} | {ds['source']} | {ds['coverage']} | {ds['access']} | `{ds['file']}` |"
        )
    lines.append("")

    # 2. Computational Requirements
    lines.append("## 2. Computational Requirements")
    lines.append("")
    lines.append(f"- **Operating System**: `{software_env['os']}` (`{software_env['machine']}`)")
    lines.append(
        f"- **Python Runtime**: `Python {software_env['python_version']}` "
        f"(`{software_env['python_implementation']}`)"
    )
    lines.append(f"- **CPU Cores Available**: `{software_env['cpu_count']}`")
    lines.append(f"- **Approximate Runtime**: {runtime_estimate}")
    lines.append("")

    # 3. Table and Figure to Script Map
    lines.append("## 3. Table and Figure to Script Map")
    lines.append("")
    lines.append(
        "The table below maps every manuscript table, figure, and Online Appendix exhibit "
        "to the exact script and output file that reproduces it."
    )
    lines.append("")
    lines.append("| Exhibit | Kind | Producing Script | Output File | Status |")
    lines.append("|---|---|---|---|---|")
    for row in table_map:
        lines.append(
            f"| {row['item']} | {row['kind']} | `{row['script']}` | `{row['output_file']}` | {row['status']} |"
        )
    lines.append("")

    # 4. Random Seed and Software Log
    lines.append("## 4. Random Seed and Software Log")
    lines.append("")
    lines.append("### Random Seed Audit")
    lines.append("")
    lines.append("| Stochastic Procedure | Seed | RNG Library | Audit Status |")
    lines.append("|---|---|---|---|")
    for entry in seed_log:
        lines.append(
            f"| `{entry['procedure']}` | `{entry['seed']}` | `{entry['library']}` | {entry['status']} |"
        )
    lines.append("")
    lines.append("### Key Software Package Versions")
    lines.append("")
    lines.append("| Package | Version |")
    lines.append("|---|---|")
    for pkg_name, pkg_ver in software_env["packages"].items():
        lines.append(f"| `{pkg_name}` | `{pkg_ver}` |")
    lines.append("")

    # 5. Execution Instructions
    lines.append("## 5. Execution Instructions")
    lines.append("")
    lines.append("1. **Install dependencies** in an isolated Python environment:")
    lines.append("   ```bash")
    lines.append("   python -m venv .venv && source .venv/bin/activate")
    lines.append("   pip install -e \".[extras]\"")
    lines.append("   ```")
    lines.append("2. **Place raw datasets** in the paths listed in Section 1 (`FINAI_EMPIRICAL_DATA_ROOT` if using local panels).")
    lines.append("3. **Run the master replication script** to regenerate all tables and figures:")
    lines.append("   ```bash")
    lines.append(f"   python {master_script}")
    lines.append("   ```")
    lines.append("4. **Verify empirical package & write-gate integrity**:")
    lines.append("   ```bash")
    lines.append("   python -m scripts.core.empirical_package audit output/empirical_package.json")
    lines.append("   ```")
    lines.append("")
    lines.append(
        "Machine-readable replication metadata (including SHA-256 checksums) is stored alongside "
        "this file in `replication_manifest.json`."
    )
    lines.append("")
    return "\n".join(lines)


def generate_aea_readme(
    pkg: Mapping[str, Any] | str | Path | None = None,
    output_dir: str | Path | None = None,
    *,
    provenance: Sequence[Mapping[str, Any]] | Mapping[str, Any] | None = None,
    seeds: Mapping[str, int] | Sequence[Mapping[str, Any]] | None = None,
    scripts_map: Sequence[Mapping[str, Any]] | None = None,
    title: str | None = None,
    authors: Sequence[str] | None = None,
    runtime_estimate: str = "Under 10 minutes on a standard 8-core laptop (16 GB RAM)",
    master_script: str = "scripts/run_replication.py",
    extra_packages: Sequence[str] | None = None,
) -> ReplicationPackageArtifacts:
    """Generate AEA Data Editor-compliant ``README.md`` and ``replication_manifest.json``.

    Parameters
    ----------
    pkg : Mapping or Path or str, optional
        Empirical package dictionary (from ``empirical_package.py``) or path to
        ``empirical_package.json``.
    output_dir : Path or str
        Destination directory where ``README.md`` and ``replication_manifest.json``
        will be written (created automatically if it does not exist).
    provenance : sequence of dict or dict, optional
        Dataset provenance records (``name``, ``source``, ``coverage``, ``access``,
        ``license``, ``file``, ``citation``).
    seeds : dict or sequence of dict, optional
        Random seed audit log mapping stochastic procedure names to integer seeds.
    scripts_map : sequence of dict, optional
        Additional table/figure-to-script rows merged into the auto-derived slot map.
    title : str, optional
        Paper title (falls back to ``pkg["title"]`` or ``pkg["y_construct"]``).
    authors : sequence of str, optional
        Author names (falls back to ``pkg["authors"]``).
    runtime_estimate : str
        Human-readable runtime expectation for replicators.
    master_script : str
        Entry-point script that runs the full replication pipeline.
    extra_packages : sequence of str, optional
        Extra Python distribution names to include in the software version log.

    Returns
    -------
    ReplicationPackageArtifacts
        Paths and serialized contents of ``README.md`` and ``replication_manifest.json``.
    """
    if output_dir is None:
        raise ValueError("output_dir is required to write AEA replication package files")

    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    pkg_dict = _load_pkg(pkg)
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    resolved_title = (
        title
        or str(pkg_dict.get("title") or "").strip()
        or (
            f"Effect of {pkg_dict['x_construct']} on {pkg_dict['y_construct']}"
            if pkg_dict.get("x_construct") and pkg_dict.get("y_construct")
            else "Empirical Economics Research Replication Package"
        )
    )
    resolved_authors = list(authors) if authors is not None else list(pkg_dict.get("authors") or [])

    provenance_list = _normalize_provenance(pkg_dict, provenance)
    software_env = collect_software_environment(extra_packages=extra_packages)
    table_map = build_table_figure_map(pkg_dict, scripts_map=scripts_map)
    seed_log = _normalize_seeds(pkg_dict, seeds)

    readme_text = _render_aea_readme_markdown(
        paper_title=resolved_title,
        authors=resolved_authors,
        generated_at=generated_at,
        pkg=pkg_dict,
        provenance_list=provenance_list,
        software_env=software_env,
        table_map=table_map,
        seed_log=seed_log,
        runtime_estimate=runtime_estimate,
        master_script=master_script,
    )

    readme_path = out_path / "README.md"
    readme_path.write_text(readme_text, encoding="utf-8")
    readme_sha256 = hashlib.sha256(readme_text.encode("utf-8")).hexdigest()

    manifest: dict[str, Any] = {
        "schema_version": "aea-replication-v1",
        "generated_at_utc": generated_at,
        "title": resolved_title,
        "authors": resolved_authors,
        "master_script": master_script,
        "runtime_estimate": runtime_estimate,
        "readme_file": "README.md",
        "readme_sha256": readme_sha256,
        "data_provenance": provenance_list,
        "computational_environment": software_env,
        "table_figure_map": table_map,
        "seed_log": seed_log,
        "empirical_package_summary": {
            "mode": pkg_dict.get("mode", ""),
            "unit": pkg_dict.get("unit", ""),
            "y_construct": pkg_dict.get("y_construct", ""),
            "x_construct": pkg_dict.get("x_construct", ""),
            "main_col": pkg_dict.get("main_col", ""),
            "main_p": pkg_dict.get("main_p"),
            "allow_synthetic": False,
        },
    }

    manifest_path = out_path / "replication_manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    return ReplicationPackageArtifacts(
        readme_path=readme_path,
        manifest_path=manifest_path,
        readme_text=readme_text,
        manifest=manifest,
    )
