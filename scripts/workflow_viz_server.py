#!/usr/bin/env python3
"""
工作流可视化 HTTP 服务 & Unified Studio Hub (端口 8502)
=======================================================
提供：
  GET  /              → 返回 workflow_demo.html 或内置 Unified Studio Hub HTML
  GET  /empirical     → 返回 --output-dir 对应的 empirical_explorer.html
  GET  /trace         → 返回 Paper Traceability 视图 (或 JSON)
  GET  /wf_data       → 返回当前工作流状态 JSON
  POST /wf_push       → 接收并保存工作流状态 JSON
  POST /start_pipeline → 将研究主题写入队列（由独立 Agent Runner 消费）
  GET  /wf_stream     → SSE 实时流

使用方法：
  python scripts/workflow_viz_server.py --output-dir output/ --port 8502
"""

from __future__ import annotations

import argparse
import html as _html
import json
import socket
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

# ── 项目路径 ─────────────────────────────────────────────────────────────────
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
HTML_FILE = PROJECT_ROOT / "workflow_demo.html"
EMPIRICAL_HTML_FILE = PROJECT_ROOT / "output" / "empirical_explorer.html"
OUTPUT_DIR: Path | None = None
CACHE_FILE = PROJECT_ROOT / ".cache" / "wf_canvas_data.json"
QUEUE_FILE = PROJECT_ROOT / ".cache" / "research_queue.json"


# ── 队列操作 ────────────────────────────────────────────────────────────────
def read_queue() -> list[dict]:
    """读取研究队列。"""
    if not QUEUE_FILE.exists():
        return []
    try:
        with open(QUEUE_FILE, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except Exception:
        return []


def write_queue(items: list[dict]) -> None:
    """写入研究队列。"""
    QUEUE_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(QUEUE_FILE, "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=2)


def pop_queue() -> dict | None:
    """弹出队首研究任务。"""
    items = read_queue()
    if not items:
        return None
    item = items.pop(0)
    write_queue(items)
    return item


def push_queue(item: dict) -> None:
    """追加研究任务到队列。"""
    items = read_queue()
    items.append(item)
    write_queue(items)


# ── 默认空状态 ─────────────────────────────────────────────────────────────
DEFAULT_NODES = [
    {
        "id": "input", "label": "用户请求", "type": "input", "shape": "stadium",
        "color": "#3b82f6", "status": "待执行",
        "duration_ms": 0, "tokens_used": 0, "model": "",
        "input_preview": "等待工作流启动...", "output_preview": "",
        "error": "", "iterations": 0, "tools_called": [], "citations": [],
        "feedback": "", "is_paused": False, "has_gate": False,
        "metadata": {"stage": "input", "agent_role": "", "agent_goal": "",
                     "allowed_tools": [], "max_iterations": 0, "temperature": 0.0},
    },
]
DEFAULT_DATA = {
    "nodes": DEFAULT_NODES,
    "edges": [],
    "meta": {
        "topic": "",
        "start_time": time.time(),
        "hitl_paused_at": None,
        "total_stages": 0,
        "total_gates": 0,
        "pipeline_name": "",
        "trace_summary": {},
    },
}

# 全局状态（线程安全）
_state_lock = threading.Lock()
_current_data: dict = dict(DEFAULT_DATA)
_server_start_time: float = time.time()


def load_data() -> dict:
    """加载当前工作流状态（优先从文件，其次默认）。"""
    if CACHE_FILE.exists():
        try:
            with open(CACHE_FILE, encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict) and "nodes" in data:
                return data
        except Exception:
            pass
    with _state_lock:
        return dict(_current_data)


def save_data(data: dict) -> None:
    """保存工作流状态。"""
    with _state_lock:
        global _current_data
        _current_data = dict(data)
    CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(CACHE_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _active_output_dir() -> Path:
    if OUTPUT_DIR is not None:
        return Path(OUTPUT_DIR)
    return EMPIRICAL_HTML_FILE.parent


def render_studio_hub_html(output_dir: Path | None = None) -> bytes:
    """Built-in Unified Studio Hub HTML (offline, zero external CDN, Light/Dark theme)."""
    out_dir = Path(output_dir) if output_dir is not None else _active_output_dir()
    out_str = _html.escape(str(out_dir))
    has_emp = (
        (out_dir / "empirical_explorer.html").exists()
        or (out_dir / "empirical_package.json").exists()
        or EMPIRICAL_HTML_FILE.exists()
    )
    has_trace = (out_dir / "trace_index.json").exists()
    emp_badge = "Ready" if has_emp else "Pending"
    emp_badge_cls = "badge-ok" if has_emp else "badge-warn"
    trace_badge = "Ready" if has_trace else "No trace_index.json"
    trace_badge_cls = "badge-ok" if has_trace else "badge-neutral"

    page = f"""<!DOCTYPE html>
<html lang="en" data-theme="light">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>FinAI Unified Studio Hub</title>
<!-- Built-in Studio Hub fallback when workflow_demo.html is not found -->
<script>
(function() {{
  try {{
    var saved = localStorage.getItem('finai-studio-theme');
    var pref = (window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches) ? 'dark' : 'light';
    document.documentElement.setAttribute('data-theme', saved === 'dark' || saved === 'light' ? saved : pref);
  }} catch (_) {{}}
}})();
</script>
<style>
  :root,
  [data-theme="light"] {{
    --bg: #f8f7f4;
    --bg-elevated: #ffffff;
    --bg-subtle: #f1efe9;
    --bg-hover: #ebe8e0;
    --ink: #181a1f;
    --muted: #5a6270;
    --border: #e2dfd7;
    --border-strong: #cfc9bc;
    --navy: #162f54;
    --navy-soft: rgba(22, 47, 84, 0.08);
    --burgundy: #8c1d40;
    --teal: #0f766e;
    --ok-bg: #e4f3ea;
    --ok-ink: #116634;
    --ok-border: #b8dfc6;
    --warn-bg: #fef4db;
    --warn-ink: #8f4f00;
    --warn-border: #f3d794;
    --neutral-bg: #eceae3;
    --neutral-ink: #3c424d;
    --cmd-bg: rgba(248, 247, 244, 0.92);
    --btn-ink: #ffffff;
    --shadow-sm: 0 1px 2px rgba(20, 24, 31, 0.04);
    --shadow-md: 0 6px 18px rgba(20, 24, 31, 0.07), 0 1px 3px rgba(20, 24, 31, 0.04);
    --font-serif: "Iowan Old Style", "Palatino Linotype", Palatino, Georgia, "Songti SC", "STSong", "Noto Serif CJK SC", serif;
    --font-sans: -apple-system, BlinkMacSystemFont, "SF Pro Text", "Segoe UI", "PingFang SC", "Noto Sans CJK SC", sans-serif;
    --font-mono: ui-monospace, "SF Mono", SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  }}
  [data-theme="dark"] {{
    --bg: #0d1117;
    --bg-elevated: #151b23;
    --bg-subtle: #1c2430;
    --bg-hover: #232d3b;
    --ink: #edf2f7;
    --muted: #94a3b8;
    --border: #263140;
    --border-strong: #37465b;
    --navy: #7db4ff;
    --navy-soft: rgba(125, 180, 255, 0.13);
    --burgundy: #f47292;
    --teal: #2dd4bf;
    --ok-bg: rgba(34, 197, 94, 0.14);
    --ok-ink: #4ade80;
    --ok-border: rgba(74, 222, 128, 0.3);
    --warn-bg: rgba(245, 158, 11, 0.15);
    --warn-ink: #fbbf24;
    --warn-border: rgba(251, 191, 36, 0.3);
    --neutral-bg: #222b38;
    --neutral-ink: #cbd5e1;
    --cmd-bg: rgba(13, 17, 23, 0.90);
    --btn-ink: #0d1117;
    --shadow-sm: 0 1px 2px rgba(0, 0, 0, 0.35);
    --shadow-md: 0 6px 18px rgba(0, 0, 0, 0.42);
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    font-family: var(--font-sans);
    background: var(--bg);
    color: var(--ink);
    line-height: 1.55;
    -webkit-font-smoothing: antialiased;
    transition: background-color 0.2s ease, color 0.2s ease;
  }}
  h1, h2, h3 {{ font-family: var(--font-serif); letter-spacing: -0.01em; }}
  a {{ color: var(--navy); }}
  code {{
    font-family: var(--font-mono);
    font-size: 0.84em;
    background: var(--bg-subtle);
    padding: 0.1rem 0.36rem;
    border-radius: 4px;
    border: 1px solid var(--border);
  }}
  header.cmd-bar {{
    position: sticky;
    top: 0;
    z-index: 50;
    background: var(--cmd-bg);
    backdrop-filter: blur(12px);
    -webkit-backdrop-filter: blur(12px);
    border-bottom: 1px solid var(--border);
    box-shadow: var(--shadow-sm);
  }}
  .cmd-inner {{
    max-width: 1240px;
    margin: 0 auto;
    padding: 0.9rem 1.75rem;
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.85rem;
  }}
  .brand-row {{ display: flex; align-items: center; gap: 0.6rem; flex-wrap: wrap; }}
  .project-badge {{
    font-family: var(--font-mono);
    font-size: 0.7rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    padding: 0.18rem 0.55rem;
    border-radius: 999px;
    background: var(--navy-soft);
    color: var(--navy);
    border: 1px solid var(--border-strong);
  }}
  header.cmd-bar h1 {{ margin: 0; font-size: 1.28rem; font-weight: 700; color: var(--ink); }}
  header.cmd-bar .meta {{ font-size: 0.82rem; color: var(--muted); margin-top: 0.2rem; }}
  .cmd-actions {{ display: flex; align-items: center; gap: 0.55rem; flex-wrap: wrap; }}
  .sse-pill {{
    display: inline-flex;
    align-items: center;
    gap: 0.42rem;
    padding: 0.3rem 0.72rem;
    border-radius: 999px;
    font-size: 0.76rem;
    font-weight: 600;
    background: var(--warn-bg);
    color: var(--warn-ink);
    border: 1px solid var(--warn-border);
  }}
  .sse-pill.connected {{
    background: var(--ok-bg);
    color: var(--ok-ink);
    border-color: var(--ok-border);
  }}
  .sse-dot {{
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: currentColor;
    animation: ssePulse 2s infinite;
  }}
  @keyframes ssePulse {{
    0%, 100% {{ opacity: 1; transform: scale(1); }}
    50% {{ opacity: 0.45; transform: scale(0.85); }}
  }}
  .icon-btn {{
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
    background: var(--bg-elevated);
    color: var(--ink);
    border: 1px solid var(--border-strong);
    border-radius: 8px;
    padding: 0.34rem 0.72rem;
    font-size: 0.8rem;
    font-weight: 500;
    cursor: pointer;
    box-shadow: var(--shadow-sm);
  }}
  .icon-btn:hover {{ background: var(--bg-hover); border-color: var(--navy); }}
  .wrap {{ max-width: 1240px; margin: 0 auto; padding: 1.5rem 1.75rem 3.5rem; }}
  .bento-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
    gap: 1.05rem;
    margin-bottom: 1.4rem;
  }}
  .card {{
    background: var(--bg-elevated);
    border: 1px solid var(--border);
    border-radius: 13px;
    padding: 1.15rem 1.25rem;
    box-shadow: var(--shadow-sm);
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    transition: transform 0.15s ease, box-shadow 0.15s ease, border-color 0.15s ease;
  }}
  .card:hover {{ transform: translateY(-1px); box-shadow: var(--shadow-md); border-color: var(--border-strong); }}
  .card-head {{ display: flex; justify-content: space-between; align-items: center; gap: 0.5rem; margin-bottom: 0.45rem; }}
  .card h3 {{ margin: 0; font-size: 1.04rem; color: var(--navy); }}
  .card p {{ margin: 0 0 0.95rem 0; font-size: 0.85rem; color: var(--muted); }}
  .card-actions {{ display: flex; align-items: center; gap: 0.55rem; flex-wrap: wrap; }}
  .btn {{
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
    background: var(--navy);
    color: var(--btn-ink);
    text-decoration: none;
    padding: 0.44rem 0.9rem;
    border-radius: 8px;
    font-size: 0.82rem;
    font-weight: 600;
    border: 1px solid transparent;
    cursor: pointer;
    transition: opacity 0.15s ease;
  }}
  .btn:hover {{ opacity: 0.9; }}
  .btn-accent {{ background: var(--burgundy); color: #ffffff; }}
  .btn-ghost {{ background: var(--bg-subtle); color: var(--ink); border-color: var(--border-strong); }}
  .badge {{
    display: inline-block;
    padding: 0.14rem 0.54rem;
    border-radius: 999px;
    font-size: 0.71rem;
    font-weight: 600;
    border: 1px solid transparent;
  }}
  .badge-ok {{ background: var(--ok-bg); color: var(--ok-ink); border-color: var(--ok-border); }}
  .badge-warn {{ background: var(--warn-bg); color: var(--warn-ink); border-color: var(--warn-border); }}
  .badge-neutral {{ background: var(--neutral-bg); color: var(--neutral-ink); border-color: var(--border); }}
  .dag-box {{
    background: var(--bg-elevated);
    border: 1px solid var(--border);
    border-radius: 13px;
    padding: 1.15rem 1.25rem;
    box-shadow: var(--shadow-sm);
  }}
  .dag-head {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.6rem;
    padding-bottom: 0.75rem;
    border-bottom: 1px solid var(--border);
  }}
  .dag-head h3 {{ margin: 0; font-size: 1.06rem; color: var(--navy); }}
  .node-row {{
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
    gap: 0.8rem;
    margin-top: 0.95rem;
  }}
  .node-pill {{
    border: 1px solid var(--border);
    border-left: 4px solid var(--navy);
    border-radius: 9px;
    padding: 0.7rem 0.85rem;
    background: var(--bg-subtle);
    font-size: 0.83rem;
  }}
  .node-pill .n-meta {{
    font-family: var(--font-mono);
    font-size: 0.74rem;
    color: var(--muted);
    margin-top: 0.25rem;
  }}
  .queue-bar {{ display: flex; gap: 0.5rem; flex-wrap: wrap; }}
  .queue-bar input {{
    flex: 1;
    min-width: 190px;
    padding: 0.44rem 0.65rem;
    background: var(--bg-subtle);
    color: var(--ink);
    border: 1px solid var(--border-strong);
    border-radius: 8px;
    font-size: 0.84rem;
  }}
  @media (max-width: 640px) {{
    .cmd-inner, .wrap {{ padding-left: 1rem; padding-right: 1rem; }}
  }}
</style>
</head>
<body>
<header class="cmd-bar">
  <div class="cmd-inner">
    <div>
      <div class="brand-row">
        <span class="project-badge">FinAI Studio v2.5</span>
        <h1>FinAI Unified Studio Hub</h1>
      </div>
      <div class="meta">Output Dir: <code>{out_str}</code> · Live SSE DAG · Empirical Lab Studio · Traceability</div>
    </div>
    <div class="cmd-actions">
      <span id="sse-status" class="sse-pill"><span class="sse-dot"></span><span id="sse-label">Connecting SSE…</span></span>
      <button id="theme-toggle" class="icon-btn" type="button" onclick="toggleTheme()" aria-label="Toggle Light/Dark Theme">
        <span id="theme-icon">&#9790;</span> <span id="theme-label">Dark</span>
      </button>
    </div>
  </div>
</header>
<div class="wrap">
  <div class="bento-grid">
    <div class="card">
      <div>
        <div class="card-head">
          <h3>Empirical Lab Studio v2.5</h3>
          <span class="badge {emp_badge_cls}">{emp_badge}</span>
        </div>
        <p>Multi-estimator Event Study, HonestDiD/Oster sensitivity scrubber, Specification Curve, Causal DAG, Gold Tables &amp; Package Editor.</p>
      </div>
      <div class="card-actions">
        <a class="btn" href="/empirical">Open /empirical</a>
      </div>
    </div>
    <div class="card">
      <div>
        <div class="card-head">
          <h3>Paper Traceability</h3>
          <span class="badge {trace_badge_cls}">{trace_badge}</span>
        </div>
        <p>Audit manuscript claims, table cells, and numeric anchors linked to verified empirical artifacts.</p>
      </div>
      <div class="card-actions">
        <a class="btn btn-accent" href="/trace">Open /trace</a>
        <a class="btn btn-ghost" href="/trace?format=json">JSON</a>
      </div>
    </div>
    <div class="card">
      <div>
        <div class="card-head">
          <h3>Live Pipeline Queue</h3>
          <span class="badge badge-neutral">SSE / API</span>
        </div>
        <p>Enqueue a research topic for the decoupled Agent Runner or inspect <code>/wf_data</code> &amp; <code>/status</code>.</p>
      </div>
      <div>
        <div class="queue-bar">
          <input id="topic-input" placeholder="Enter research topic..."/>
          <button class="btn" type="button" onclick="enqueueTopic()">Queue</button>
        </div>
        <div id="queue-msg" style="font-size:0.79rem;color:var(--muted);margin-top:0.4rem;"></div>
      </div>
    </div>
  </div>

  <div class="dag-box">
    <div class="dag-head">
      <h3>Live Workflow DAG (<span id="dag-topic">Idle</span>)</h3>
      <span style="font-size:0.82rem;color:var(--muted);">Stream: <code>/wf_stream</code> · Snapshot: <a href="/wf_data">/wf_data</a> · <a href="/status">/status</a></span>
    </div>
    <div id="dag-nodes" class="node-row"></div>
  </div>
</div>
<script>
function escHtml(s) {{
  return String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}}
function syncThemeButton() {{
  const theme = document.documentElement.getAttribute('data-theme') || 'light';
  const icon = document.getElementById('theme-icon');
  const label = document.getElementById('theme-label');
  if (icon) icon.innerHTML = theme === 'dark' ? '&#9728;' : '&#9790;';
  if (label) label.textContent = theme === 'dark' ? 'Light' : 'Dark';
}}
function toggleTheme() {{
  const cur = document.documentElement.getAttribute('data-theme') || 'light';
  const next = cur === 'dark' ? 'light' : 'dark';
  document.documentElement.setAttribute('data-theme', next);
  try {{ localStorage.setItem('finai-studio-theme', next); }} catch (_) {{}}
  syncThemeButton();
}}
function renderDag(data) {{
  const topic = (data.meta && data.meta.topic) ? data.meta.topic : 'Idle';
  document.getElementById('dag-topic').textContent = topic;
  const box = document.getElementById('dag-nodes');
  const nodes = Array.isArray(data.nodes) ? data.nodes : [];
  if (!nodes.length) {{
    box.innerHTML = '<span style="color:var(--muted);font-style:italic;font-size:0.86rem;">No workflow nodes yet.</span>';
    return;
  }}
  box.innerHTML = nodes.map(n => {{
    const dur = n.duration_ms ? `${{n.duration_ms}} ms` : '';
    const tok = n.tokens_used ? `${{n.tokens_used}} tok` : '';
    const extra = [dur, tok].filter(Boolean).join(' · ');
    return `
      <div class="node-pill" style="border-left-color:${{escHtml(n.color || 'var(--navy)')}}">
        <strong>${{escHtml(n.label || n.id)}}</strong>
        <div class="n-meta">Status: ${{escHtml(n.status || 'pending')}}${{extra ? ' · ' + escHtml(extra) : ''}}</div>
      </div>`;
  }}).join('');
}}
syncThemeButton();
fetch('/wf_data').then(r => r.json()).then(renderDag).catch(() => {{}});
if (typeof EventSource !== 'undefined') {{
  const es = new EventSource('/wf_stream');
  const pill = document.getElementById('sse-status');
  const lbl = document.getElementById('sse-label');
  es.onopen = () => {{
    if (pill) pill.classList.add('connected');
    if (lbl) lbl.textContent = 'SSE Connected';
  }};
  es.onmessage = e => {{ try {{ renderDag(JSON.parse(e.data)); }} catch(_) {{}} }};
  es.onerror = () => {{
    if (pill) pill.classList.remove('connected');
    if (lbl) lbl.textContent = 'SSE Reconnecting';
  }};
}}
function enqueueTopic() {{
  const val = document.getElementById('topic-input').value.trim();
  if (!val) return;
  fetch('/start_pipeline', {{ method:'POST', headers:{{'Content-Type':'application/json'}}, body:JSON.stringify({{topic:val}}) }})
    .then(r => r.json())
    .then(d => {{ document.getElementById('queue-msg').textContent = d.ok ? ('Queued #' + d.task_id) : (d.error || 'Error'); }})
    .catch(err => {{ document.getElementById('queue-msg').textContent = String(err); }});
}}
</script>
</body>
</html>"""
    return page.encode("utf-8")


def get_html() -> bytes:
    """读取 HTML 文件内容；缺失时返回内置 Unified Studio Hub HTML。"""
    if HTML_FILE.exists():
        return HTML_FILE.read_bytes()
    return render_studio_hub_html()


def get_empirical_html(html_path: Path | None = None) -> tuple[bytes, int]:
    """读取实证结果交互浏览器 HTML（empirical_explorer.html）。"""
    if html_path is not None:
        target = Path(html_path)
    elif OUTPUT_DIR is not None:
        candidate = Path(OUTPUT_DIR) / "empirical_explorer.html"
        if candidate.exists() or (Path(OUTPUT_DIR) / "empirical_package.json").exists():
            target = candidate
        else:
            target = EMPIRICAL_HTML_FILE
    else:
        target = EMPIRICAL_HTML_FILE

    if target.exists():
        return target.read_bytes(), 200

    # If empirical_package.json exists in the same output_dir, render on the fly
    pkg_candidate = target.parent / "empirical_package.json"
    if pkg_candidate.exists():
        try:
            from scripts.core.empirical_explorer_html import (
                collect_figure_assets,
                render_empirical_explorer_html,
            )

            pkg = json.loads(pkg_candidate.read_text(encoding="utf-8"))
            gold_md_path = target.parent / "GOLD_TABLES.md"
            gold_md = gold_md_path.read_text(encoding="utf-8") if gold_md_path.exists() else ""
            trace_path = target.parent / "trace_index.json"
            trace_data = (
                json.loads(trace_path.read_text(encoding="utf-8"))
                if trace_path.exists()
                else None
            )
            dag_data = None
            for dag_name in ("causal_dag_payload.json", "causal_dag.json"):
                dag_path = target.parent / dag_name
                if dag_path.exists():
                    dag_data = json.loads(dag_path.read_text(encoding="utf-8"))
                    break
            rr_path = target.parent / "rr_workbench.json"
            rr_data = (
                json.loads(rr_path.read_text(encoding="utf-8"))
                if rr_path.exists()
                else None
            )
            figs = collect_figure_assets(target.parent / "figures")
            rendered = render_empirical_explorer_html(
                pkg,
                figures=figs,
                gold_tables_md=gold_md,
                trace_index=trace_data,
                causal_dag_payload=dag_data,
                rr_workbench_payload=rr_data,
            )
            return rendered.encode("utf-8"), 200
        except Exception:
            pass

    fallback = (
        "<html><head><meta charset='utf-8'><title>Empirical Explorer</title></head>"
        "<body style='font-family:sans-serif;padding:2rem;'>"
        "<h1>Empirical Explorer Not Generated Yet</h1>"
        "<p>Run <code>finai lab --panel data.csv --topic '...'</code> or "
        "<code>python -m scripts.core.empirical_explorer_html</code> to build "
        "<code>empirical_explorer.html</code>.</p>"
        "<p><a href='/'>← Back to Studio Hub</a></p>"
        "</body></html>"
    ).encode("utf-8")
    return fallback, 404


def get_trace_html(output_dir: Path | None = None) -> tuple[bytes, int]:
    """Render built-in Paper Traceability view from ``<output_dir>/trace_index.json``."""
    out_dir = Path(output_dir) if output_dir is not None else _active_output_dir()
    trace_path = out_dir / "trace_index.json"
    claims: list[dict] = []
    if trace_path.exists():
        try:
            raw = json.loads(trace_path.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                claims = [c for c in raw if isinstance(c, dict)]
            elif isinstance(raw, dict):
                if raw.get("claims") or raw.get("entries"):
                    claims = [c for c in (raw.get("claims") or raw.get("entries") or []) if isinstance(c, dict)]
                else:
                    for m in raw.get("macros") or []:
                        if isinstance(m, dict):
                            claims.append({
                                "section": m.get("section") or "Manuscript",
                                "claim": f"{m.get('raw') or m.get('key')} -> {m.get('formatted', 'UNBOUND')}",
                                "table_ref": m.get("table_ref") or m.get("source") or "—",
                                "verified": m.get("bound", True) is not False,
                            })
                    for t in raw.get("table_refs") or []:
                        if isinstance(t, dict):
                            claims.append({
                                "section": t.get("section") or "Manuscript",
                                "claim": t.get("snippet") or t.get("raw") or f"Table {t.get('label', '')}",
                                "table_ref": t.get("resolved_slot") or t.get("slot") or t.get("label") or "—",
                                "verified": t.get("resolved", True) is not False,
                            })
                    for f in raw.get("figure_refs") or []:
                        if isinstance(f, dict):
                            fig_obj = f.get("figure") if isinstance(f.get("figure"), dict) else {}
                            claims.append({
                                "section": f.get("section") or "Manuscript",
                                "claim": f.get("snippet") or f.get("raw") or f"Figure {f.get('label', '')}",
                                "figure_ref": fig_obj.get("path") or fig_obj.get("id") or f.get("figure_path") or f.get("label") or "—",
                                "verified": f.get("resolved", True) is not False,
                            })
                    for n in raw.get("inline_numbers") or []:
                        if isinstance(n, dict):
                            claims.append({
                                "section": n.get("section") or "Manuscript",
                                "claim": f"{n.get('kind', 'number')}: {n.get('raw', n.get('value'))}",
                                "source": n.get("matched_key") or "inline",
                                "verified": n.get("status") not in ("drifted", "unbound"),
                            })
                    for oc in raw.get("causal_overclaims") or []:
                        if isinstance(oc, dict):
                            claims.append({
                                "section": oc.get("section") or "Manuscript",
                                "claim": oc.get("snippet") or oc.get("phrase") or "Causal overclaim",
                                "source": oc.get("reason") or oc.get("pattern") or "overclaim",
                                "verified": False,
                            })
                    for af in raw.get("audit_findings") or []:
                        if isinstance(af, dict):
                            claims.append({
                                "section": af.get("location") or af.get("section") or "Manuscript",
                                "claim": af.get("message") or af.get("code") or "Audit finding",
                                "source": af.get("code") or "audit",
                                "verified": af.get("severity") != "error",
                            })
        except Exception:
            claims = []

    rows_html = []
    for c in claims:
        sec = _html.escape(str(c.get("section") or c.get("location") or "Manuscript"))
        txt = _html.escape(str(c.get("claim") or c.get("text") or c))
        ref = _html.escape(str(c.get("table_ref") or c.get("figure_ref") or c.get("source") or "—"))
        status = "Verified" if c.get("verified", True) else "Unverified"
        rows_html.append(f"<tr><td>{sec}</td><td>{txt}</td><td><code>{ref}</code></td><td>{status}</td></tr>")

    body_tbl = (
        f"<table><thead><tr><th>Section</th><th>Claim</th><th>Ref</th><th>Status</th></tr></thead>"
        f"<tbody>{''.join(rows_html)}</tbody></table>"
        if rows_html
        else f"<p style='color:#666;'>No <code>trace_index.json</code> found in <code>{_html.escape(str(out_dir))}</code>.</p>"
    )
    page = f"""<!DOCTYPE html>
<html lang="en" data-theme="light"><head><meta charset="utf-8"/><meta name="viewport" content="width=device-width, initial-scale=1"/><title>FinAI Paper Traceability</title>
<script>
(function() {{
  try {{
    var saved = localStorage.getItem('finai-studio-theme');
    var pref = (window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches) ? 'dark' : 'light';
    document.documentElement.setAttribute('data-theme', saved === 'dark' || saved === 'light' ? saved : pref);
  }} catch (_) {{}}
}})();
</script>
<style>
  :root, [data-theme="light"] {{
    --bg:#f8f7f4; --card:#ffffff; --subtle:#f1efe9; --ink:#181a1f; --muted:#5a6270;
    --border:#e2dfd7; --navy:#162f54; --cmd-bg:rgba(248,247,244,0.92);
  }}
  [data-theme="dark"] {{
    --bg:#0d1117; --card:#151b23; --subtle:#1c2430; --ink:#edf2f7; --muted:#94a3b8;
    --border:#263140; --navy:#7db4ff; --cmd-bg:rgba(13,17,23,0.90);
  }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","Noto Sans CJK SC",sans-serif; background:var(--bg); color:var(--ink); line-height:1.55; }}
  header {{ position:sticky; top:0; background:var(--cmd-bg); backdrop-filter:blur(10px); border-bottom:1px solid var(--border); padding:0.9rem 2rem; display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:0.8rem; }}
  header strong {{ font-family:"Iowan Old Style",Georgia,serif; font-size:1.12rem; color:var(--ink); }}
  header a {{ color:var(--navy); text-decoration:none; font-size:0.86rem; font-weight:600; }}
  .wrap {{ max-width:1160px; margin:1.5rem auto; padding:0 1.5rem 3rem; }}
  .card {{ background:var(--card); border:1px solid var(--border); border-radius:12px; overflow:hidden; }}
  table {{ width:100%; border-collapse:collapse; }}
  th, td {{ padding:0.62rem 0.85rem; border-bottom:1px solid var(--border); text-align:left; font-size:0.85rem; }}
  th {{ background:var(--subtle); font-weight:600; }}
  code {{ font-family:ui-monospace,SFMono-Regular,Menlo,monospace; background:var(--subtle); padding:0.1rem 0.32rem; border-radius:4px; }}
</style></head>
<body>
<header><strong>FinAI Paper Traceability</strong><div><a href="/">Studio Hub</a> · <a href="/empirical">Empirical Lab</a> · <a href="/trace?format=json">JSON</a></div></header>
<div class="wrap"><div class="card">{body_tbl}</div></div>
</body></html>"""
    return page.encode("utf-8"), 200


# ── HTTP Handler ──────────────────────────────────────────────────────────────


class WFHandler(BaseHTTPRequestHandler):

    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args) -> None:
        pass

    def send_json(self, data: dict, status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", len(body))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def send_html(self, content: bytes, status: int = 200) -> None:
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", len(content))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(content)

    def do_OPTIONS(self) -> None:
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        if path in ("/", "/index.html", "/workflow_demo.html"):
            self.send_html(get_html())

        elif path in ("/empirical", "/empirical_explorer.html"):
            body, status_code = get_empirical_html()
            self.send_html(body, status=status_code)

        elif path in ("/trace", "/traceability"):
            if qs.get("format") == ["json"] or "application/json" in (self.headers.get("Accept") or ""):
                tp = _active_output_dir() / "trace_index.json"
                if tp.exists():
                    try:
                        self.send_json(json.loads(tp.read_text(encoding="utf-8")))
                        return
                    except Exception:
                        pass
                self.send_json({"claims": [], "output_dir": str(_active_output_dir())})
            else:
                body, status_code = get_trace_html()
                self.send_html(body, status=status_code)

        elif path == "/wf_data":
            self.send_json(load_data())

        elif path == "/wf_stream":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("X-Accel-Buffering", "no")
            self.end_headers()
            last_data = ""
            try:
                while True:
                    current_data = json.dumps(load_data(), ensure_ascii=False)
                    if current_data != last_data:
                        payload = f"data: {current_data}\n\n"
                        self.wfile.write(payload.encode("utf-8"))
                        self.wfile.flush()
                        last_data = current_data
                    time.sleep(1)
            except (BrokenPipeError, ConnectionResetError):
                pass
            return

        elif path == "/status":
            uptime = time.time() - _server_start_time
            pending = read_queue()
            self.send_json({
                "status": "running",
                "uptime_seconds": round(uptime, 1),
                "data_loaded": CACHE_FILE.exists(),
                "queue_depth": len(pending),
                "output_dir": str(_active_output_dir()),
            })

        elif path == "/queue_depth":
            self.send_json({"queue_depth": len(read_queue())})

        else:
            self.send_html(b"<h1>404 Not Found</h1>", 404)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/wf_push":
            try:
                content_length = int(self.headers.get("Content-Length", 0))
                body = self.rfile.read(content_length)
                data = json.loads(body.decode("utf-8"))
                save_data(data)
                self.send_json({"ok": True, "nodes_count": len(data.get("nodes", []))})
            except json.JSONDecodeError as e:
                self.send_json({"error": f"Invalid JSON: {e}"}, 400)
            except Exception as e:
                self.send_json({"error": str(e)}, 500)

        elif path == "/start_pipeline":
            try:
                content_length = int(self.headers.get("Content-Length", 0))
                body = self.rfile.read(content_length)
                req = json.loads(body.decode("utf-8"))
                topic = req.get("topic", "").strip()
                if not topic:
                    self.send_json({"error": "topic is required"}, 400)
                    return

                task_id = int(time.time())
                task = {
                    "id": task_id,
                    "topic": topic,
                    "enqueued_at": time.time(),
                    "status": "queued",
                }
                push_queue(task)

                self.send_json({
                    "ok": True,
                    "message": "已加入研究队列",
                    "task_id": task_id,
                    "topic": topic,
                    "queue_depth": len(read_queue()),
                })
            except Exception as e:
                self.send_json({"error": str(e)}, 500)

        elif path == "/gate_approved":
            try:
                content_length = int(self.headers.get("Content-Length", 0))
                body = self.rfile.read(content_length)
                payload = json.loads(body.decode("utf-8")) if body else {}
                stage_name = str(payload.get("stage") or "")
                gate_file = PROJECT_ROOT / ".cache" / "wf_gate_approved.json"
                gate_file.parent.mkdir(parents=True, exist_ok=True)
                gate_file.write_text(
                    json.dumps(payload, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
                cur = load_data()
                nodes = cur.get("nodes", [])
                if isinstance(nodes, list) and stage_name:
                    changed = False
                    for node in nodes:
                        if isinstance(node, dict) and node.get("id") in (stage_name, f"gate_{stage_name}"):
                            node["status"] = "已通过" if node.get("type") == "gate" else "已完成"
                            node["is_paused"] = False
                            changed = True
                    if changed:
                        if isinstance(cur.get("meta"), dict) and cur["meta"].get("hitl_paused_at") == stage_name:
                            cur["meta"]["hitl_paused_at"] = None
                        save_data(cur)
                self.send_json({"ok": True, "stage": stage_name})
            except json.JSONDecodeError as e:
                self.send_json({"error": f"Invalid JSON: {e}"}, 400)
            except Exception as e:
                self.send_json({"error": str(e)}, 500)

        elif path == "/clear_queue":
            write_queue([])
            save_data(dict(DEFAULT_DATA))
            self.send_json({"ok": True})

        else:
            self.send_html(b"<h1>404 Not Found</h1>", 404)


# ── Server ──────────────────────────────────────────────────────────────────


class VisualizationServer:
    """工作流可视化 HTTP 服务 & Studio Hub。"""

    PORT = 8502
    BASE_URL = f"http://localhost:{PORT}"

    def __init__(self, output_dir: str | Path | None = None, port: int | None = None):
        self._server: HTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._running = False
        self.port = int(port) if port is not None else self.PORT
        self.output_dir = Path(output_dir) if output_dir is not None else None
        if self.output_dir is not None:
            global OUTPUT_DIR
            OUTPUT_DIR = self.output_dir

    def is_running(self) -> bool:
        if self._running and self._server is not None:
            return True
        try:
            import urllib.request

            with urllib.request.urlopen(f"http://localhost:{self.port}/status", timeout=1) as resp:
                return resp.status == 200
        except Exception:
            return False

    def start(self, open_browser: bool = True) -> bool:
        if self._running and self._server is not None:
            print(f"  可视化服务已运行于 {self.url}")
            return True

        try:
            self._server = ThreadingHTTPServer(("localhost", self.port), WFHandler)
        except OSError as exc:
            if "Address already in use" in str(exc) or exc.errno in (48, 98):
                print(f"  ❌ 端口 {self.port} 已被占用，请先关闭占用进程或指定 --port", file=sys.stderr)
                try:
                    import subprocess
                    result = subprocess.run(
                        ["lsof", "-i", f":{self.port}"],
                        capture_output=True, text=True, timeout=5
                    )
                    if result.stdout.strip():
                        print(f"  占用进程:\n{result.stdout.strip()}", file=sys.stderr)
                except Exception:
                    pass
                return False
            raise

        self._running = True
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

        print(f"  可视化服务已启动于 {self.url}")
        if open_browser:
            time.sleep(0.5)
            webbrowser.open(self.url)
            print(f"  浏览器已打开: {self.url}")

        return True

    def _serve(self) -> None:
        try:
            while self._running:
                self._server.handle_request()
        except Exception:
            pass

    def stop(self) -> None:
        self._running = False
        if self._server:
            self._server.shutdown()
            self._server = None

    @property
    def url(self) -> str:
        if self.port == self.PORT:
            return self.BASE_URL
        return f"http://localhost:{self.port}"


# ── CLI 入口 ────────────────────────────────────────────────────────────────


def main(argv: list[str] | None = None):
    parser = argparse.ArgumentParser(description="FinAI Unified Studio Hub HTTP Server")
    parser.add_argument("--output-dir", type=str, default=None, help="Output directory containing empirical_explorer.html & trace_index.json")
    parser.add_argument("--port", type=int, default=VisualizationServer.PORT, help="HTTP port (default 8502)")
    parser.add_argument("--no-browser", action="store_true", help="Do not auto-open browser")
    args = parser.parse_args(argv)

    global OUTPUT_DIR
    prev_output_dir = OUTPUT_DIR
    if args.output_dir:
        OUTPUT_DIR = Path(args.output_dir)

    server = VisualizationServer(output_dir=args.output_dir, port=args.port)
    print("=" * 50)
    print("  FinAI Unified Studio Hub")
    print(f"  端口: {server.port}")
    print(f"  预览: {server.url}")
    if args.output_dir:
        print(f"  输出目录: {args.output_dir}")
    print("=" * 50)

    if not server.start(open_browser=not args.no_browser):
        OUTPUT_DIR = prev_output_dir
        return 1

    print("\n  按 Ctrl+C 停止服务\n")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\n  停止服务...")
        server.stop()
        print("  已停止")
    return 0


if __name__ == "__main__":
    sys.exit(main())
