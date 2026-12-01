"""Comprehensive integrity, import, crash-freedom, and mock-governance tests for all 43 MCP servers."""

from __future__ import annotations

import asyncio
import importlib
import inspect
import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import requests
from mcp.types import CallToolRequest, CallToolRequestParams, TextContent

ROOT = Path(__file__).resolve().parent.parent
MCP_DIR = ROOT / "mcp_servers"

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

VALID_DATA_MODES = {
    "live_api",
    "local_curated",
    "keyed_api_or_mock",
    "static_demo_mock",
}


def _discover_server_dirs() -> list[Path]:
    return sorted(
        p for p in MCP_DIR.iterdir()
        if p.is_dir() and p.name.startswith("user_") and (p / "server.py").exists()
    )


SERVER_DIRS = _discover_server_dirs()
SERVER_MODULES = [f"mcp_servers.{d.name}.server" for d in SERVER_DIRS]


def test_exact_43_mcp_servers_discovered() -> None:
    """All 43 MCP user_* server directories must exist on disk."""
    assert len(SERVER_DIRS) == 43, f"Expected 43 MCP servers, found {len(SERVER_DIRS)}"


@pytest.mark.parametrize(
    "module_name",
    SERVER_MODULES,
    ids=[d.name for d in SERVER_DIRS],
)
def test_all_43_servers_import_strictly_without_error(module_name: str) -> None:
    """Every single user_*/server.py must import cleanly without ImportError or SystemExit."""
    mod = importlib.import_module(module_name)
    assert mod is not None
    has_entry = (
        hasattr(mod, "main")
        or hasattr(mod, "create_server")
        or hasattr(mod, "server")
        or hasattr(mod, "mcp")
    )
    assert has_entry, f"{module_name} missing MCP server entrypoint"


def test_zero_f821_and_s110_across_mcp_and_governance() -> None:
    """ruff check --select F821,S110 must pass with 0 errors on mcp_servers/ and mock_data_governance.py."""
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "ruff",
            "check",
            "--select",
            "F821,S110",
            str(MCP_DIR),
            str(ROOT / "scripts" / "core" / "mock_data_governance.py"),
        ],
        capture_output=True,
        text=True,
        timeout=30,
        cwd=str(ROOT),
    )
    assert proc.returncode == 0, (
        f"ruff F821/S110 failed (exit={proc.returncode}):\n{proc.stdout}\n{proc.stderr}"
    )


@pytest.mark.parametrize(
    "server_pkg,tool_name,key_env",
    [
        ("user_chinese_customs", "get_customs_import", "CHINESE_CUSTOMS_API_KEY"),
        ("user_cnrd", "get_cnrd_patent", "CNRDS_API_KEY"),
        ("user_sipo", "search_sipo_patent", "SIPO_API_KEY"),
        ("user_third_party_esg", "get_esg_rating", "SYNTAO_API_KEY"),
    ],
)
def test_keyed_servers_create_server_and_fail_closed_cleanly(
    monkeypatch: pytest.MonkeyPatch,
    server_pkg: str,
    tool_name: str,
    key_env: str,
) -> None:
    """Keyed servers must create_server() cleanly, wire main(), and fail closed as valid list[TextContent]."""
    mod = importlib.import_module(f"mcp_servers.{server_pkg}.server")

    # Verify main() instantiates server = create_server() so stdio startup never hits NameError
    main_src = inspect.getsource(mod.main)
    assert "create_server()" in main_src, f"{server_pkg}.main() does not call create_server()"

    # Clear credentials and enforce default disabled mock mode
    for env_key in (
        key_env,
        "SIPO_USERNAME",
        "CSI_ESG_API_KEY",
        "THIRD_PARTY_ESG_KEY",
    ):
        monkeypatch.delenv(env_key, raising=False)
    for attr in ("API_KEY", "USERNAME", "SYNTAO_KEY", "CSI_KEY", "CUSTOM_KEY"):
        if hasattr(mod, attr):
            monkeypatch.setattr(mod, attr, "")
    monkeypatch.setenv("MCP_MOCK_MODE", "disabled")

    srv = mod.create_server()
    req_handler = srv.request_handlers[CallToolRequest]

    async def _invoke() -> list[TextContent]:
        req = CallToolRequest(
            method="tools/call",
            params=CallToolRequestParams(name=tool_name, arguments={}),
        )
        server_result = await req_handler(req)
        return server_result.root.content

    content = asyncio.run(_invoke())
    assert isinstance(content, list) and len(content) == 1
    assert isinstance(content[0], TextContent)
    payload = json.loads(content[0].text)
    assert payload.get("data_source") == "MOCK_DISABLED"
    assert payload.get("status") == "disabled"


@pytest.mark.parametrize(
    "server_pkg,tool_name,key_env,sample_args",
    [
        ("user_chinese_customs", "get_customs_import", "CHINESE_CUSTOMS_API_KEY", {"hs_code": "847130"}),
        ("user_cnrd", "get_cnrd_patent", "CNRDS_API_KEY", {"keyword": "绿色创新"}),
        ("user_sipo", "search_sipo_patent", "SIPO_API_KEY", {"keyword": "区块链"}),
        ("user_third_party_esg", "get_esg_rating", "SYNTAO_API_KEY", {"stock_code": "000001.SZ", "provider": "syntao"}),
    ],
)
def test_keyed_servers_execute_live_path_when_key_set_and_mock_disabled(
    monkeypatch: pytest.MonkeyPatch,
    server_pkg: str,
    tool_name: str,
    key_env: str,
    sample_args: dict,
) -> None:
    """When API key is configured, MCP_MOCK_MODE=disabled must NOT block live authenticated requests."""
    import httpx

    mod = importlib.import_module(f"mcp_servers.{server_pkg}.server")
    monkeypatch.setenv("MCP_MOCK_MODE", "disabled")
    monkeypatch.setenv(key_env, "test-live-api-key")

    called_urls: list[str] = []

    class DummyResponse:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {"status": "ok", "_mock": False, "items": [{"id": 1}]}

    class DummyAsyncClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        async def __aenter__(self) -> DummyAsyncClient:
            return self

        async def __aexit__(self, *exc) -> None:
            return None

        async def get(self, url: str, **kwargs) -> DummyResponse:
            called_urls.append(url)
            return DummyResponse()

    monkeypatch.setattr(httpx, "AsyncClient", DummyAsyncClient)

    srv = mod.create_server()
    req_handler = srv.request_handlers[CallToolRequest]

    async def _invoke() -> list[TextContent]:
        req = CallToolRequest(
            method="tools/call",
            params=CallToolRequestParams(name=tool_name, arguments=sample_args),
        )
        server_result = await req_handler(req)
        return server_result.root.content

    content = asyncio.run(_invoke())
    assert len(called_urls) == 1, f"Expected live HTTP call for {server_pkg}, got {called_urls}"
    payload = json.loads(content[0].text)
    assert payload.get("status") == "ok"
    assert payload.get("_mock") is False


def test_imf_data_executes_http_when_mock_disabled_and_handles_bad_year_range(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """imf_data must run real SDMX-JSON HTTP calls under MCP_MOCK_MODE=disabled and log bad year_range cleanly."""
    mod = importlib.import_module("mcp_servers.user_imf_data.server")
    monkeypatch.setenv("MCP_MOCK_MODE", "disabled")

    called_urls: list[str] = []

    def fake_get(url: str, timeout: int = 20, **kwargs):
        called_urls.append(url)
        resp = MagicMock()
        resp.raise_for_status.return_value = None
        resp.json.return_value = {
            "CompactData": {
                "DataSet": {
                    "Series": {
                        "Obs": [
                            {"@TIME_PERIOD": "2022", "@OBS_VALUE": "2.1"},
                            {"@TIME_PERIOD": "2023", "@OBS_VALUE": "2.5"},
                        ]
                    }
                }
            }
        }
        return resp

    monkeypatch.setattr(mod._SESSION, "get", fake_get)

    content = asyncio.run(
        mod.handle_weo({"country_code": "USA", "indicator": "gdp_growth", "year_range": "invalid"})
    )
    assert len(called_urls) == 1
    assert "CompactData/IFS/US.NGDP_RPCH" in called_urls[0]
    payload = json.loads(content[0].text)
    assert payload["_mock"] is False
    assert len(payload["data"]) == 2


def test_oecd_data_executes_http_when_mock_disabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """oecd_data must run real QNA SDMX-JSON HTTP calls under MCP_MOCK_MODE=disabled."""
    mod = importlib.import_module("mcp_servers.user_oecd_data.server")
    monkeypatch.setenv("MCP_MOCK_MODE", "disabled")

    called_urls: list[str] = []

    def fake_get(url: str, timeout: int = 20, **kwargs):
        called_urls.append(url)
        resp = MagicMock()
        resp.raise_for_status.return_value = None
        resp.json.return_value = {
            "dataSets": [
                {
                    "observations": {
                        "2022:0": [[25400000000000.0]],
                        "2023:0": [[27360000000000.0]],
                    }
                }
            ]
        }
        return resp

    monkeypatch.setattr(mod._SESSION, "get", fake_get)

    content = asyncio.run(
        mod.handle_gdp({"country_code": "USA", "indicator": "gdp", "year_range": "2020-2025"})
    )
    assert len(called_urls) == 1
    assert "QNA/USA.GDPV.GP.Q/all" in called_urls[0]
    payload = json.loads(content[0].text)
    assert payload["_mock"] is False
    assert len(payload["data"]) == 2


def test_cryptocompare_has_working_session(monkeypatch: pytest.MonkeyPatch) -> None:
    """cryptocompare must define _SESSION as requests.Session and execute tool handlers without NameError."""
    mod = importlib.import_module("mcp_servers.user_cryptocompare.server")
    assert hasattr(mod, "_SESSION")
    assert isinstance(mod._SESSION, requests.Session)
    assert "User-Agent" in mod._SESSION.headers

    def fake_get(url: str, params: dict | None = None, timeout: int = 10):
        resp = MagicMock()
        resp.raise_for_status.return_value = None
        resp.json.return_value = {"USD": 68500.0, "CNY": 495000.0}
        return resp

    monkeypatch.setattr(mod._SESSION, "get", fake_get)
    content = asyncio.run(mod.handle_get_price({"symbol": "btc"}))
    payload = json.loads(content[0].text)
    assert payload["symbol"] == "BTC"
    assert payload["prices"]["USD"] == 68500.0


def test_province_stats_invoke_handles_non_json_without_name_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """user_province_stats._invoke must log malformed JSON cleanly without undefined 'log' NameError."""
    mod = importlib.import_module("mcp_servers.user_province_stats.server")

    async def _raw_text_handler(_kwargs: dict) -> list[TextContent]:
        return [TextContent(type="text", text="non-json-plain-text")]

    monkeypatch.setitem(mod.TOOL_HANDLERS, "_probe_non_json", _raw_text_handler)
    res = mod._invoke("_probe_non_json", {})
    assert res == {"result": "non-json-plain-text"}


def test_yfinance_missing_package_fails_closed_by_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When yfinance is missing, call_tool must fail closed under MCP_MOCK_MODE=disabled."""
    mod = importlib.import_module("mcp_servers.user_yfinance.server")
    monkeypatch.setattr(mod, "_YFINANCE_AVAILABLE", False)
    monkeypatch.setattr(mod, "yf", None)
    monkeypatch.setenv("MCP_MOCK_MODE", "disabled")

    blocked = asyncio.run(mod.call_tool("get_yf_quote", {"ticker": "AAPL"}))
    blocked_payload = json.loads(blocked[0].text)
    assert blocked_payload["data_source"] == "MOCK_DISABLED"

    monkeypatch.setenv("MCP_MOCK_MODE", "allow")
    allowed = asyncio.run(mod.call_tool("get_yf_quote", {"ticker": "AAPL"}))
    allowed_payload = json.loads(allowed[0].text)
    assert allowed_payload["data_source"] == "MOCK"
    assert allowed_payload["is_empirical"] is False


@pytest.mark.parametrize(
    "module_name,call_fn",
    [
        (
            "mcp_servers.user_financial.server",
            lambda m: m.handle_china({"indicator": "gdp"}),
        ),
        (
            "mcp_servers.user_eastmoney_reports.server",
            lambda m: m.call_tool("get_research_report", {"ts_code": "000001.SZ"}),
        ),
        (
            "mcp_servers.user_enhanced_finance.server",
            lambda m: m.call_tool("get_forex_spot", {}),
        ),
        (
            "mcp_servers.user_hubei_stats.server",
            lambda m: m.call_tool("get_china_gdp", {}),
        ),
        (
            "mcp_servers.user_macro_ceic.server",
            lambda m: m.handle_macro_china({"indicator": "gdp"}),
        ),
        (
            "mcp_servers.user_wind.server",
            lambda m: m.handle_bond_yield({}),
        ),
    ],
)
def test_optional_akshare_servers_return_actionable_extras_message(
    monkeypatch: pytest.MonkeyPatch,
    module_name: str,
    call_fn,
) -> None:
    """Servers with optional akshare must return actionable [extras] install guidance when ak is None."""
    mod = importlib.import_module(module_name)
    monkeypatch.setattr(mod, "ak", None)
    content = asyncio.run(call_fn(mod))
    text = content[0].text
    assert "finai-research-workflow[extras]" in text


@pytest.mark.parametrize(
    "module_name,handler_attr",
    [
        ("mcp_servers.user_cnki.server", "handle_search_cnki_papers"),
        ("mcp_servers.user_wanfang.server", "handle_search_wanfang_papers"),
    ],
)
def test_optional_bs4_servers_return_actionable_extras_message(
    monkeypatch: pytest.MonkeyPatch,
    module_name: str,
    handler_attr: str,
) -> None:
    """CNKI and Wanfang servers must return actionable [extras] install guidance when bs4 is None."""
    mod = importlib.import_module(module_name)
    monkeypatch.setattr(mod, "BeautifulSoup", None)
    res = asyncio.run(getattr(mod, handler_attr)({"query": "绿色创新"}))
    assert "finai-research-workflow[extras]" in res[0]["text"]


def test_server_metadata_data_modes_and_profiles_governance(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SERVER_METADATA.json, mock_data_governance.py, and mcp_profiles.json must be complete and aligned."""
    from scripts.core.mock_data_governance import MockDataPolicy, MockDataRegistry

    root_meta_path = MCP_DIR / "SERVER_METADATA.json"
    assert root_meta_path.exists()
    root_meta = json.loads(root_meta_path.read_text(encoding="utf-8"))
    assert root_meta["total_servers"] == 43
    assert len(root_meta["servers"]) == 43

    for d in SERVER_DIRS:
        per_meta = json.loads((d / "SERVER_METADATA.json").read_text(encoding="utf-8"))
        for required_key in ("name", "version", "is_mock", "requires_api_key", "data_mode"):
            assert required_key in per_meta, f"{d.name}/SERVER_METADATA.json missing {required_key}"
        assert per_meta["data_mode"] in VALID_DATA_MODES

    monkeypatch.setenv("MCP_MOCK_MODE", "disabled")
    reg = MockDataRegistry()
    assert reg.policy == MockDataPolicy.DENY
    assert reg.is_pure_mock_source("user-nber-wp")
    assert reg.is_pure_mock_source("user_bea_data")
    assert reg.is_hybrid_mock_source("user-chinese-customs")
    assert reg.is_hybrid_mock_source("user_yfinance")
    assert not reg.is_mock_source("user-imf-data")
    assert not reg.is_mock_source("user-oecd-data")
    assert reg.get_authorization_details("nonexistent") is None

    profiles = json.loads((ROOT / "config" / "mcp_profiles.json").read_text(encoding="utf-8"))
    academic_servers = profiles["academic"]["servers"]
    quant_servers = profiles["quant"]["servers"]

    assert "nber-wp" not in academic_servers
    for required_live in (
        "arxiv",
        "openalex",
        "semantic-scholar",
        "imf-data",
        "oecd-data",
        "wb-data",
        "fed-data",
    ):
        assert required_live in academic_servers
    assert profiles["academic"]["expected_servers"] == len(academic_servers)

    assert "pdf-excel" not in quant_servers
    assert profiles["quant"]["expected_servers"] == len(quant_servers)
