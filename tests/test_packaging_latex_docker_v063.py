"""Fast offline regression tests for v0.6.3 packaging, LaTeX, Docker, and config fixes."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
import yaml

try:
    import tomllib
except ImportError:  # pragma: no cover - Python 3.10
    import tomli as tomllib  # type: ignore[no-redef]

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


# ── 1. Packaging & Wheel Inclusion Tests ─────────────────────────────────────


class TestWheelAndPackagingManifests:
    def test_pyproject_metadata_python310_to_313_and_dependabot_ranges(self) -> None:
        data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        proj = data["project"]

        assert "Programming Language :: Python :: 3.13" in proj["classifiers"]
        assert any("tomli" in dep and "3.11" in dep for dep in proj["dependencies"]), (
            "tomli backport must be in core dependencies for Python 3.10 finai setup-ide"
        )

        opt = proj["optional-dependencies"]
        assert "plotly>=5.21.0,<8.0" in opt["extras"]
        assert "fastmcp>=0.1.0,<5.0" in opt["extras"]

        all_spec = " ".join(opt["all"])
        assert "extras" in all_spec and "web" in all_spec

        sdist_inc = data["tool"]["hatch"]["build"]["targets"]["sdist"]["include"]
        assert "examples" in sdist_inc

        req_txt = (ROOT / "requirements.txt").read_text(encoding="utf-8")
        assert "plotly>=5.21.0,<8.0" in req_txt
        assert "fastmcp>=0.1.0,<5.0" in req_txt

    def test_hatchling_wheel_includes_policy_registry_ssot_directions_and_templates(
        self, tmp_path: Path
    ) -> None:
        required_entries = {
            "scripts/data/policy_registry/canonical_policies.json",
            "scripts/PROJECT_NUMBERS.json",
            "scripts/research_directions/directions.yaml",
            "templates/latex/aer.tex",
            "templates/latex/ctex_article.tex",
            "templates/latex/guanli_shijie.tex",
            "templates/latex/jingji_yanjiu.tex",
            "templates/latex/jinrong_yanjiu.tex",
            "config/mcp_profiles.json",
        }
        for rel in required_entries:
            assert (ROOT / rel).is_file(), f"Required source file missing on disk: {rel}"

        data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        wheel_cfg = data["tool"]["hatch"]["build"]["targets"]["wheel"]
        packages = wheel_cfg["packages"]
        excludes = wheel_cfg["exclude"]
        force_inc = wheel_cfg["force-include"]

        assert "scripts" in packages
        for root_only in ("/tests", "/docs", "/papers", "/output", "/data", "/projects", "/canvases", "/.github"):
            assert root_only in excludes, f"Root directory exclusion must be anchored with '/': {root_only}"
        # Bare 'data' without leading '/' would exclude scripts/data/policy_registry/canonical_policies.json!
        assert "data" not in excludes, "Unanchored 'data' in wheel.exclude drops scripts/data/** from built wheels"

        def _is_excluded_by_wheel_rules(rel_posix: str) -> bool:
            import fnmatch

            for pat in excludes:
                if pat.startswith("/"):
                    prefix = pat.lstrip("/")
                    if rel_posix == prefix or rel_posix.startswith(prefix + "/"):
                        return True
                elif pat.startswith("**/"):
                    sub = pat[3:]
                    if fnmatch.fnmatch(rel_posix, pat) or fnmatch.fnmatch(Path(rel_posix).name, sub):
                        return True
                else:
                    # Unanchored gitignore-style segment match in Hatchling pathspec
                    parts = rel_posix.split("/")
                    if pat in parts or fnmatch.fnmatch(rel_posix, pat):
                        return True
            return False

        def _is_shipped_in_wheel(rel_posix: str) -> bool:
            in_pkg = any(rel_posix == pkg or rel_posix.startswith(pkg + "/") for pkg in packages)
            in_force = any(rel_posix == src or rel_posix.startswith(src + "/") for src in force_inc)
            return (in_pkg or in_force) and not _is_excluded_by_wheel_rules(rel_posix)

        for rel in required_entries:
            assert _is_shipped_in_wheel(rel), f"{rel} would be excluded from wheel by pyproject.toml rules"
        for blocked in ("tests/test_docker_healthcheck.py", "docs/BENCHMARK.md", "data/sample/test.csv", "output/foo.json"):
            assert not _is_shipped_in_wheel(blocked), f"Root-excluded path {blocked} would leak into wheel"

        # If hatchling or uv is available, also build a real .whl and verify zip members!
        wheel_path: Path | None = None
        try:
            from hatchling.builders.wheel import WheelBuilder  # type: ignore[import-not-found]

            builder = WheelBuilder(str(ROOT))
            wheel_path = Path(builder.build(directory=str(tmp_path), versions=["standard"]))
        except ModuleNotFoundError:
            import shutil

            uv_bin = shutil.which("uv")
            if uv_bin:
                res = subprocess.run(
                    [uv_bin, "build", "--wheel", "--out-dir", str(tmp_path)],
                    cwd=str(ROOT),
                    capture_output=True,
                    text=True,
                    timeout=60,
                )
                if res.returncode == 0:
                    wheels = list(tmp_path.glob("*.whl"))
                    if wheels:
                        wheel_path = wheels[0]

        if wheel_path is None:
            return

        assert wheel_path.is_file()

        with zipfile.ZipFile(wheel_path) as zf:
            names = set(zf.namelist())

        missing = required_entries - names
        assert not missing, f"Built wheel is missing required data/template files: {sorted(missing)}"
        leaked = [n for n in names if n.startswith(("tests/", "docs/", "papers/", "output/"))]
        assert not leaked, f"Root-excluded directories leaked into wheel: {leaked[:10]}"

    def test_devcontainer_copies_force_included_dirs_without_error_masking(self) -> None:
        text = (ROOT / ".devcontainer" / "Dockerfile").read_text(encoding="utf-8")
        assert "2>/dev/null" not in text
        install_pos = text.index('pip install --no-cache-dir -e ".[all]"')
        for required_copy in ("README.md", "config/", "templates/", "knowledge/", "mcp_servers/", "scripts/"):
            assert required_copy in text[:install_pos], (
                f".devcontainer/Dockerfile must COPY {required_copy} before pip install -e .[all]"
            )


# ── 2. LaTeX Templates, Journal Manager, check_bib & Case-Study Scripts ──────


def _strip_latex_comments(text: str) -> str:
    return "\n".join(re.sub(r"(?<!\\)%.*$", "", line) for line in text.splitlines())


class TestLatexTemplatesAndBibChecks:
    LATEX_FILES = (
        "aer.tex",
        "ctex_article.tex",
        "guanli_shijie.tex",
        "jingji_yanjiu.tex",
        "jinrong_yanjiu.tex",
    )

    @pytest.mark.parametrize("filename", LATEX_FILES)
    def test_template_syntax_braces_control_chars_and_conventions(self, filename: str) -> None:
        from scripts.core.latex_lint import LatexLintChecker, Severity

        path = ROOT / "templates" / "latex" / filename
        assert path.is_file()
        raw = path.read_bytes()

        bad_ctrl = [b for b in raw if b < 32 and b not in (9, 10, 13)]
        assert not bad_ctrl, f"{filename} contains ASCII control chars: {bad_ctrl}"

        text = raw.decode("utf-8")
        body = _strip_latex_comments(text)

        assert r"\begin{document}" in body and r"\end{document}" in body
        after_end = body.split(r"\end{document}", 1)[1].strip()
        assert after_end == "", f"{filename} has trailing tokens after \\end{{document}}: {after_end!r}"

        # Balanced unescaped braces
        unbraced = re.sub(r"\\[{}]", "", body)
        depth = 0
        for ch in unbraced:
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                assert depth >= 0, f"{filename} has an unmatched closing '}}'"
        assert depth == 0, f"{filename} has unbalanced braces (net depth={depth})"

        # No text-mode \***, \**, \* significance stars
        assert r"\***" not in body and r"\**" not in body and r" \*" not in body

        # No invalid ctexart options or doubled \section{一、 numbering
        assert "aaffiliation=" not in body and "lang=cn" not in body
        assert not re.search(r"\\section\{[一二三四五六七八九十]+、", body)

        # No undefined \keywords or \titleformat without definition/package
        if r"\keywords{" in body:
            assert r"\newcommand{\keywords}" in body or r"\providecommand{\keywords}" in body
        if r"\titleformat" in body:
            assert "titlesec" in body

        # Zero Baron-Kenny post-treatment bad-control mediation claims (AGENTS.md Convention #5)
        assert "中介比例" not in body
        assert "间接效应" not in body

        # Zero ERRORs in LatexLintChecker
        issues = LatexLintChecker(path).check_all()
        errors = [i for i in issues if i.severity == Severity.ERROR]
        assert errors == [], f"{filename} failed LatexLintChecker: {errors}"

    def test_jfe_template_uses_standard_article_documentclass(self) -> None:
        from scripts.journal_template import get_template

        jfe = get_template("JFE")
        assert jfe is not None
        assert r"\documentclass[12pt]{article}" in jfe.latex_code
        assert "../../templates/journals/jfe" not in jfe.latex_code

    def test_check_bib_recognizes_citealp_and_citealt_variants(self) -> None:
        from scripts.check_bib import extract_cite_keys

        sample = r"""
        As shown by \citealp{smith2020, jones2021} and \citealt[p.~4]{wang2022},
        see also \Citealp{chen2023} and \Citealt{liu2024}.
        """
        assert extract_cite_keys(sample) == {
            "smith2020",
            "jones2021",
            "wang2022",
            "chen2023",
            "liu2024",
        }

    def test_case_studies_scripts_clean_of_hardcoded_paths_and_undefined_mc(self) -> None:
        stage_src = (ROOT / "examples" / "case_studies" / "stage_data.py").read_text(encoding="utf-8")
        assert "/Users/" not in stage_src
        assert "FINAI_EMPIRICAL_DATA_ROOT" in stage_src

        tables_src = (ROOT / "examples" / "case_studies" / "make_tables.py").read_text(encoding="utf-8")
        assert r"\mc{" not in tables_src
        assert r"\multicolumn" in tables_src


# ── 3. Docker, Legal-Risk Opt-In, Healthchecks & MCP Profiles ────────────────


class TestDockerComposeAndProfilesV063:
    def test_docker_compose_legal_risk_disabled_and_valid_healthchecks(self) -> None:
        compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
        services = compose["services"]

        assert "mcp_cnki" not in services, "mcp_cnki must be disabled/commented out by default"
        assert "mcp_wanfang" not in services, "mcp_wanfang must be disabled/commented out by default"

        raw_compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
        assert "LEGAL_CONSENT.md" in raw_compose

        for name, svc in services.items():
            hc = svc.get("healthcheck")
            assert hc is not None, f"Service {name} is missing a healthcheck block"
            assert "timeout" in hc and "retries" in hc
            test_cmd = " ".join(str(x) for x in hc.get("test", []))
            assert "kill -0" not in test_cmd and "sys.exit(0)" not in test_cmd

            if name == "sse_api":
                assert "http://localhost:8501/health" in test_cmd
                assert "mcp_healthcheck.py" not in test_cmd
            elif name == "llm_gateway":
                assert "http://localhost:8000/health" in test_cmd
            elif name == "dashboard":
                assert "http://localhost:8050/_stcore/health" in test_cmd
            elif name.startswith("mcp_"):
                assert "/app/mcp_healthcheck.py" in test_cmd
                build = svc["build"]
                ctx = ROOT / build["context"]
                df_path = ctx / build.get("dockerfile", "Dockerfile")
                assert df_path.is_file(), f"Missing Dockerfile for {name}: {df_path}"
                assert (ctx / "mcp_healthcheck.py").is_file(), (
                    f"Build context {ctx} for {name} does not contain mcp_healthcheck.py"
                )
                df_text = df_path.read_text(encoding="utf-8")
                assert "mcp_healthcheck.py" in df_text
                assert "kill -0" not in df_text

    def test_service_dockerfiles_install_web_dependencies(self) -> None:
        dash = (ROOT / "docker" / "Dockerfile.dashboard").read_text(encoding="utf-8")
        assert ".[web]" in dash and "plotly>=5.21.0,<8.0" in dash

        sse = (ROOT / "docker" / "Dockerfile.sse").read_text(encoding="utf-8")
        assert ".[web]" in sse
        assert '"scripts.core.sse_app:app"' in sse and '"8501"' in sse

        gw = (ROOT / "docker" / "Dockerfile.gateway").read_text(encoding="utf-8")
        assert ".[web]" in gw

    def test_ci_verify_docker_check_passes(self) -> None:
        res = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "ci_verify.py"), "--docker-check"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert res.returncode == 0, f"ci_verify.py --docker-check failed:\n{res.stderr}\n{res.stdout}"

    def test_mcp_profiles_harmonized_counts(self) -> None:
        profiles = json.loads((ROOT / "config" / "mcp_profiles.json").read_text(encoding="utf-8"))
        assert profiles["minimal"]["expected_servers"] == 5
        assert profiles["academic"]["expected_servers"] == 15
        assert profiles["quant"]["expected_servers"] == 29
        assert profiles["full"]["expected_servers"] == 40
