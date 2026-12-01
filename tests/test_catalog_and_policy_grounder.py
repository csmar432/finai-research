"""Tests for EmpiricalCatalog, ProxyLaunderingAuditor, PolicyGrounder,
topic_integrity integration, and universal_data_fetcher data-integrity fixes.
"""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

from scripts.core.empirical_catalog import (
    CATALOG_FILENAME,
    EmpiricalCatalog,
    ProxyLaunderingAuditor,
)
from scripts.core.empirical_data_root import resolve_empirical_data_root
from scripts.core.policy_grounder import PolicyGrounder
from scripts.core.topic_integrity import assess_topic_integrity
import scripts.universal_data_fetcher as udf


# ─── 1. EmpiricalCatalog & SHA-256 caching ────────────────────────────────────


class TestEmpiricalCatalog:
    def test_profile_firm_city_customs_bond_and_cache(self, tmp_path: Path):
        (tmp_path / "cnrds_firm_green_patent.csv").write_text(
            "stkcd,year,green_inv_apply,green_um_apply\n"
            "000001.SZ,2015,12,5\n"
            "600519.SH,2020,25,10\n",
            encoding="utf-8",
        )
        (tmp_path / "city_green_patent.csv").write_text(
            "city_code,city_name,year,green_pat_total\n"
            "110000,Beijing,2016,500\n"
            "310000,Shanghai,2019,620\n",
            encoding="utf-8",
        )
        (tmp_path / "china_customs_hs6.csv").write_text(
            "hs6_code,year,export_val,import_val\n"
            "854231,2018,1200000,800000\n"
            "854232,2021,1500000,900000\n",
            encoding="utf-8",
        )
        (tmp_path / "corp_bond_spreads.csv").write_text(
            "isin,trade_date,credit_spread,ytm\n"
            "CNE100000012,2020-03-15,1.45,4.20\n"
            "CNE100000020,2022-06-20,1.80,4.55\n",
            encoding="utf-8",
        )

        catalog = EmpiricalCatalog(tmp_path)
        profiles = catalog.scan()
        assert len(profiles) == 4
        assert (tmp_path / CATALOG_FILENAME).is_file()

        by_name = {p.filename: p for p in profiles}
        firm_p = by_name["cnrds_firm_green_patent.csv"]
        assert firm_p.entity_granularity == "firm_a_share"
        assert firm_p.time_grain == "annual"
        assert firm_p.time_span == (2015, 2020)
        assert "green_patent" in firm_p.construct_tags
        assert "cnrds" in firm_p.construct_tags

        city_p = by_name["city_green_patent.csv"]
        assert city_p.entity_granularity == "city"
        assert city_p.time_span == (2016, 2019)
        assert "green_patent" in city_p.construct_tags

        customs_p = by_name["china_customs_hs6.csv"]
        assert customs_p.entity_granularity == "customs_hs6"
        assert "customs" in customs_p.construct_tags

        bond_p = by_name["corp_bond_spreads.csv"]
        assert bond_p.entity_granularity == "bond_isin"
        assert bond_p.time_grain == "daily"
        assert "bond_spread" in bond_p.construct_tags

        # Verify cache reuse on unchanged files
        catalog2 = EmpiricalCatalog(tmp_path)
        with patch.object(catalog2, "profile_file", wraps=catalog2.profile_file) as spy:
            catalog2.scan()
            assert spy.call_count == 0

        # Mutate one file -> SHA-256 changes -> only mutated file re-profiled
        (tmp_path / "city_green_patent.csv").write_text(
            "city_code,city_name,year,green_pat_total\n"
            "110000,Beijing,2014,400\n"
            "310000,Shanghai,2022,900\n",
            encoding="utf-8",
        )
        catalog3 = EmpiricalCatalog(tmp_path)
        with patch.object(catalog3, "profile_file", wraps=catalog3.profile_file) as spy3:
            res3 = catalog3.scan()
            assert spy3.call_count == 1
        updated_city = {p.filename: p for p in res3}["city_green_patent.csv"]
        assert updated_city.time_span == (2014, 2022)

    def test_column_schema_overrides_deceptive_filename(self, tmp_path: Path):
        deceptive = tmp_path / "firm_green_patent.csv"
        deceptive.write_text(
            "city_code,city_name,year,green_pat_apply\n"
            "440100,Guangzhou,2018,320\n",
            encoding="utf-8",
        )
        catalog = EmpiricalCatalog(tmp_path)
        prof = catalog.profile_file(deceptive)
        assert prof.entity_granularity == "city"


# ─── 2. ProxyLaunderingAuditor & topic_integrity integration ──────────────────


class TestProxyLaunderingAuditor:
    def test_rejects_city_green_patent_for_firm_request(self, tmp_path: Path):
        f = tmp_path / "city_green_patent.csv"
        f.write_text("city_code,year,green_patent\n110000,2019,100\n", encoding="utf-8")
        prof = EmpiricalCatalog(tmp_path).profile_file(f)

        auditor = ProxyLaunderingAuditor()
        decision = auditor.audit("firm_a_share", "green_patent", prof)
        assert not decision.allowed
        assert decision.laundering_type == "granularity_mismatch"

    def test_rejects_plain_patent_for_green_patent(self, tmp_path: Path):
        f = tmp_path / "firm_patents.csv"
        f.write_text("stkcd,year,patent_apply\n000001.SZ,2019,40\n", encoding="utf-8")
        prof = EmpiricalCatalog(tmp_path).profile_file(f)

        decision = ProxyLaunderingAuditor().audit("firm_a_share", "green_patent", prof)
        assert not decision.allowed
        assert decision.laundering_type == "construct_mismatch"

    def test_rejects_forbidden_proxy_constructs(self, tmp_path: Path):
        # Interest coverage substituting for bond spread at bond level
        f = tmp_path / "bond_icr_proxy.csv"
        f.write_text("isin,year,interest_coverage\nCNE100000012,2020,3.5\n", encoding="utf-8")
        prof = EmpiricalCatalog(tmp_path).profile_file(f)

        decision = ProxyLaunderingAuditor().audit("bond_isin", "bond_spread", prof)
        assert not decision.allowed
        assert decision.laundering_type == "forbidden_proxy"

    def test_rejects_unknown_schema_fail_closed(self, tmp_path: Path):
        f = tmp_path / "misc_data.csv"
        f.write_text("x,y\n1,2\n", encoding="utf-8")
        prof = EmpiricalCatalog(tmp_path).profile_file(f)

        decision = ProxyLaunderingAuditor().audit("firm_a_share", "green_patent", prof)
        assert not decision.allowed
        assert decision.laundering_type == "unknown_schema"

    def test_topic_integrity_blocks_city_patent_proxy_laundering(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setenv("FINAI_EMPIRICAL_DATA_ROOT", str(tmp_path))
        (tmp_path / "city_green_patent.csv").write_text(
            "city_code,city_name,year,green_patent\n110000,Beijing,2018,412\n",
            encoding="utf-8",
        )
        topic = "研究低碳城市试点对企业级绿色专利的因果影响"
        report = assess_topic_integrity(topic, data_root=resolve_empirical_data_root())
        assert "firm_green_patents" in report.hard_gaps
        assert "firm_green_patents" not in report.satisfied
        assert not report.ok_for_causal_empirics
        assert "firm_green_patents" in report.rejected_candidates
        assert any("granularity" in w.lower() for w in report.proxy_warnings)

    def test_topic_integrity_accepts_verified_firm_green_patent(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setenv("FINAI_EMPIRICAL_DATA_ROOT", str(tmp_path))
        (tmp_path / "cnrds_firm_green_patent.csv").write_text(
            "stkcd,year,green_inv_apply\n000001.SZ,2018,15\n",
            encoding="utf-8",
        )
        topic = "研究低碳城市试点对企业级绿色专利的因果影响"
        report = assess_topic_integrity(topic, data_root=resolve_empirical_data_root())
        assert "firm_green_patents" in report.satisfied
        assert "firm_green_patents" not in report.hard_gaps
        assert report.ok_for_causal_empirics


# ─── 3. PolicyGrounder & canonical_policies.json ─────────────────────────────


class TestPolicyGrounder:
    def test_bilingual_lookup_and_adoption_year_validation(self):
        grounder = PolicyGrounder()

        # Valid Chinese & US policies
        ok_lcc = grounder.validate_adoption_years("低碳城市试点", [2010, 2012, 2017])
        assert ok_lcc.valid
        assert ok_lcc.policy_id == "low_carbon_city_pilots"

        ok_ets = grounder.validate_adoption_years("national_carbon_ets", 2021)
        assert ok_ets.valid

        ok_sox = grounder.validate_adoption_years("Sarbanes-Oxley", 2002)
        assert ok_sox.valid

        ok_c2d = grounder.validate_adoption_years("撤县设区", [2004, 2011, 2018])
        assert ok_c2d.valid

        # Reject miscoded National ETS = 2019
        bad_ets = grounder.validate_adoption_years("全国碳市场", 2019)
        assert not bad_ets.valid
        assert bad_ets.invalid_years == (2019,)
        assert bad_ets.canonical_years == (2021,)
        assert "2021" in bad_ets.reason

        # Reject miscoded Low-Carbon City = 2015
        bad_lcc = grounder.validate_adoption_years("low_carbon_city_pilots", [2010, 2015])
        assert not bad_lcc.valid
        assert bad_lcc.invalid_years == (2015,)

    def test_confounder_overlap_detection_and_exclusive_specs(self):
        grounder = PolicyGrounder()
        overlaps = grounder.detect_confounder_overlaps("low_carbon_city_pilots", 2008, 2020)
        ids = {o.confounder_id for o in overlaps}
        assert "carbon_ets_pilots" in ids
        assert "smart_city_pilots" in ids
        assert "broadband_china" in ids
        assert "green_finance_reform_pilots" in ids
        # US policies must not leak into CN overlap detection
        assert "us_sarbanes_oxley_2002" not in ids

        specs = grounder.generate_exclusive_robustness_specs("low_carbon_city_pilots", 2008, 2020)
        assert len(specs) == len(overlaps)
        ets_spec = next(s for s in specs if s.confounder_id == "carbon_ets_pilots")
        assert ets_spec.spec_id.startswith("exclusive_")
        assert ets_spec.control_variable == "did_carbon_ets_pilots"
        assert ets_spec.exclude_condition == "did_carbon_ets_pilots == 0"
        assert ets_spec.overlap_years == (2013, 2020)
        assert ets_spec.doi

    def test_emit_doi_cited_latex_measure_dict(self):
        grounder = PolicyGrounder()
        latex = grounder.emit_latex_measure_dict(
            ["sa_index", "ww_index", "kz_index", "tobins_q", "wipo_green_ipc", "tfp_op", "tfp_lp"],
            lang="zh",
            include_table_wrapper=True,
        )
        assert r"\begin{tabular}" in latex
        assert "10.1093/rfs/hhq009" in latex  # Hadlock & Pierce SA
        assert "10.1093/rfs/hhj012" in latex  # Whited & Wu WW
        assert "10.1162/003355397555163" in latex  # Kaplan & Zingales KZ
        assert "10.2307/3665623" in latex  # Chung & Pruitt Tobin's Q
        assert "10.1257/000282802760015658" in latex  # Popp WIPO green
        assert "10.2307/2171831" in latex  # Olley & Pakes
        assert "10.1111/1467-937X.00246" in latex  # Levinsohn & Petrin


# ─── 4. universal_data_fetcher.py data-integrity fixes ───────────────────────


class TestUniversalDataFetcherFixes:
    def test_ppi_not_mapped_to_cpi_in_worldbank_http(self):
        fetcher = udf.MacroDataFetcher("macro")
        ok, data, err = fetcher.try_http(indicator="ppi")
        assert not ok
        assert data is None
        assert "proxy" in err.lower() or "no direct indicator" in err.lower()

    def test_macro_http_uses_imported_urllib_request(self):
        fetcher = udf.MacroDataFetcher("macro")
        payload = json.dumps([{"page": 1}, [{"date": "2022", "value": 1.8e13}]]).encode("utf-8")
        mock_resp = MagicMock()
        mock_resp.read.return_value = payload
        mock_resp.__enter__.return_value = mock_resp
        mock_resp.__exit__.return_value = False

        with patch("scripts.universal_data_fetcher.urllib.request.urlopen", return_value=mock_resp):
            ok, df, err = fetcher.try_http(indicator="gdp")
        assert ok
        assert err == ""
        assert isinstance(df, pd.DataFrame)
        assert len(df) == 1

    def test_astock_http_rejects_kline_prices_as_financials(self):
        fetcher = udf.AStockFinancialFetcher("a_stock_financial")
        kline_resp = MagicMock()
        kline_resp.status_code = 200
        kline_resp.json.return_value = {"data": {"klines": ["2020-01-02,10.0,10.5"]}}

        with patch.object(udf._SHARED_SESSION, "get", return_value=kline_resp):
            ok, data, err = fetcher.try_http(ts_code="000001.SZ")
        assert not ok
        assert data is None
        assert "kline" in err.lower()

    def test_astock_http_accepts_financial_report_json_with_ts_code(self):
        fetcher = udf.AStockFinancialFetcher("a_stock_financial")
        fin_resp = MagicMock()
        fin_resp.status_code = 200
        fin_resp.json.return_value = {
            "result": {"data": [{"SECURITY_CODE": "000001", "REPORT_DATE": "2023-12-31", "TOTAL_OPERATE_INCOME": 1e10}]}
        }

        with patch.object(udf._SHARED_SESSION, "get", return_value=fin_resp):
            ok, df, err = fetcher.try_http(ts_code="000001.SZ")
        assert ok
        assert err == ""
        assert isinstance(df, pd.DataFrame)
        assert df.iloc[0]["stock_code"] == "000001.SZ"

    def test_patent_http_rejects_html_login_captcha_page(self):
        fetcher = udf.PatentDataFetcher("patent")
        html_resp = MagicMock()
        html_resp.status_code = 200
        html_resp.headers = {"Content-Type": "text/html; charset=utf-8"}
        html_resp.text = "<html><body><h1>请先登录并完成验证码安全验证</h1><form><input name='captcha'/></form></body></html>"

        with (
            patch.object(udf._SHARED_SESSION, "post", return_value=html_resp),
            patch("scripts.universal_data_fetcher.urllib.request.urlopen", side_effect=OSError("offline")),
        ):
            ok, data, err = fetcher.try_http(company_name="华为技术有限公司")
        assert not ok
        assert data is None
        assert "failed" in err.lower()

    def test_no_duplicate_688072_in_known_entity_list(self):
        codes = [row["stock_code"] for row in udf.KNOWN_ENTITY_LIST if row.get("stock_code")]
        assert codes.count("688072.SH") == 1
        ymtc = next(r for r in udf.KNOWN_ENTITY_LIST if r["bis_name"] == "YMTC")
        piotech = next(r for r in udf.KNOWN_ENTITY_LIST if r["bis_name"] == "Piotech")
        assert ymtc["stock_code"] == ""
        assert piotech["stock_code"] == "688072.SH"

    def test_baostock_code_format_and_ts_code_resolution(self):
        assert udf.AStockFinancialFetcher._resolve_stock_code(ts_code="600519.SH") == "600519.SH"
        assert udf.AStockFinancialFetcher._resolve_stock_code(stock="000001.SZ") == "000001.SZ"
        assert udf.AStockFinancialFetcher._to_baostock_code("600519.SH") == "sh.600519"
        assert udf.AStockFinancialFetcher._to_baostock_code("000001.SZ") == "sz.000001"
