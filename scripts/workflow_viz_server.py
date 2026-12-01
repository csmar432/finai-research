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
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

# ── 项目路径 ─────────────────────────────────────────────────────────────────
PROJECT_ROOT = Path(__file__).parent.parent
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
    """Built-in Unified Studio Hub HTML (offline, zero external CDN)."""
    out_dir = Path(output_dir) if output_dir is not None else _active_output_dir()
    out_str = _html.escape(str(out_dir))
    has_emp = (out_dir / "empirical_explorer.html").exists() or EMPIRICAL_HTML_FILE.exists()
    has_trace = (out_dir / "trace_index.json").exists()
    emp_badge = "Ready" if has_emp else "Pending"
    trace_badge = "Ready" if has_trace else "No trace_index.json"

    page = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>FinAI Unified Studio Hub</title>
<!-- Built-in Studio Hub fallback when workflow_demo.html is not found -->
<style>
  :root {{ --bg:#f6f8fa; --card:#fff; --ink:#1a1d20; --muted:#5c636a; --border:#dce1e6; --navy:#1b365d; --burgundy:#8c1d40; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","Noto Sans CJK SC",sans-serif; background:var(--bg); color:var(--ink); }}
  header {{ background:var(--navy); color:#fff; padding:1.15rem 2rem; border-bottom:3px solid var(--burgundy); display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:0.8rem; }}
  header h1 {{ margin:0; font-size:1.3rem; }}
  header .meta {{ font-size:0.84rem; opacity:0.86; }}
  .wrap {{ max-width:1180px; margin:0 auto; padding:1.5rem 2rem 3rem; }}
  .nav-grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(280px,1fr)); gap:1rem; margin-bottom:1.5rem; }}
  .card {{ background:var(--card); border:1px solid var(--border); border-radius:8px; padding:1rem 1.15rem; }}
  .card h3 {{ margin:0 0 0.4rem 0; font-size:1rem; color:var(--navy); }}
  .card p {{ margin:0 0 0.8rem 0; font-size:0.86rem; color:var(--muted); }}
  .btn {{ display:inline-block; background:var(--navy); color:#fff; text-decoration:none; padding:0.42rem 0.85rem; border-radius:5px; font-size:0.84rem; border:none; cursor:pointer; }}
  .btn-accent {{ background:var(--burgundy); }}
  .badge {{ display:inline-block; padding:0.12rem 0.5rem; border-radius:999px; font-size:0.72rem; font-weight:600; background:#eef1f4; color:#333; margin-left:0.4rem; }}
  .dag-box {{ background:var(--card); border:1px solid var(--border); border-radius:8px; padding:1rem; margin-bottom:1.25rem; }}
  .node-row {{ display:flex; gap:0.75rem; flex-wrap:wrap; margin-top:0.75rem; }}
  .node-pill {{ border:1px solid var(--border); border-left:4px solid var(--navy); border-radius:6px; padding:0.55rem 0.8rem; min-width:165px; background:#fafbfc; font-size:0.83rem; }}
  .queue-bar {{ display:flex; gap:0.6rem; flex-wrap:wrap; margin-top:0.6rem; }}
  .queue-bar input {{ flex:1; min-width:240px; padding:0.45rem 0.65rem; border:1px solid var(--border); border-radius:5px; font-size:0.88rem; }}
</style>
</head>
<body>
<header>
  <div>
    <h1>FinAI Unified Studio Hub</h1>
    <div class="meta">Output Dir: <code>{out_str}</code> · Live SSE DAG · Empirical Lab Studio v2 · Traceability</div>
  </div>
  <div><span id="sse-status" class="badge">Connecting SSE…</span></div>
</header>
<div class="wrap">
  <div class="nav-grid">
    <div class="card">
      <h3>Empirical Lab Studio v2 <span class="badge">{emp_badge}</span></h3>
      <p>Multi-estimator Event Study, HonestDiD/Oster sensitivity scrubber, Specification Curve, Gold Tables &amp; Package Editor.</p>
      <a class="btn" href="/empirical">Open /empirical</a>
    </div>
    <div class="card">
      <h3>Paper Traceability <span class="badge">{trace_badge}</span></h3>
      <p>Audit manuscript claims, table cells, and numeric anchors linked to verified empirical artifacts.</p>
      <a class="btn btn-accent" href="/trace">Open /trace</a>
    </div>
    <div class="card">
      <h3>Live Pipeline Queue</h3>
      <p>Enqueue a research topic for the decoupled Agent Runner or inspect <code>/wf_data</code> &amp; <code>/status</code>.</p>
      <div class="queue-bar">
        <input id="topic-input" placeholder="Enter research topic..."/>
        <button class="btn" onclick="enqueueTopic()">Queue</button>
      </div>
      <div id="queue-msg" style="font-size:0.8rem;color:var(--muted);margin-top:0.4rem;"></div>
    </div>
  </div>

  <div class="dag-box">
    <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;">
      <h3 style="margin:0;color:var(--navy);">Live Workflow DAG (<span id="dag-topic">Idle</span>)</h3>
      <span style="font-size:0.82rem;color:var(--muted);">Stream: <code>/wf_stream</code> · Snapshot: <a href="/wf_data">/wf_data</a></span>
    </div>
    <div id="dag-nodes" class="node-row"></div>
  </div>
</div>
<script>
function renderDag(data) {{
  const topic = (data.meta && data.meta.topic) ? data.meta.topic : 'Idle';
  document.getElementById('dag-topic').textContent = topic;
  const box = document.getElementById('dag-nodes');
  const nodes = Array.isArray(data.nodes) ? data.nodes : [];
  if (!nodes.length) {{ box.innerHTML = '<span style="color:#666;">No workflow nodes yet.</span>'; return; }}
  box.innerHTML = nodes.map(n => `
    <div class="node-pill" style="border-left-color:${{n.color || '#1b365d'}}">
      <strong>${{n.label || n.id}}</strong><br/>
      <span style="color:#555;">Status: ${{n.status || 'pending'}}</span>
    </div>
  `).join('');
}}
fetch('/wf_data').then(r => r.json()).then(renderDag).catch(() => {{}});
if (typeof EventSource !== 'undefined') {{
  const es = new EventSource('/wf_stream');
  es.onopen = () => {{ document.getElementById('sse-status').textContent = 'SSE Connected'; }};
  es.onmessage = e => {{ try {{ renderDag(JSON.parse(e.data)); }} catch(_) {{}} }};
  es.onerror = () => {{ document.getElementById('sse-status').textContent = 'SSE Reconnecting'; }};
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
        target = Path(OUTPUT_DIR) / "empirical_explorer.html"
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
            figs = collect_figure_assets(target.parent / "figures")
            rendered = render_empirical_explorer_html(
                pkg, figures=figs, gold_tables_md=gold_md, trace_index=trace_data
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
                claims = list(raw.get("claims") or raw.get("entries") or [])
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
<html lang="en"><head><meta charset="utf-8"/><title>FinAI Paper Traceability</title>
<style>
  body {{ margin:0; font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif; background:#f6f8fa; color:#1a1d20; }}
  header {{ background:#1b365d; color:#fff; padding:1rem 2rem; border-bottom:3px solid #8c1d40; display:flex; justify-content:space-between; align-items:center; }}
  header a {{ color:#fff; text-decoration:none; font-size:0.86rem; }}
  .wrap {{ max-width:1100px; margin:1.5rem auto; padding:0 1.5rem; }}
  table {{ width:100%; border-collapse:collapse; background:#fff; border:1px solid #dce1e6; }}
  th, td {{ padding:0.55rem 0.75rem; border-bottom:1px solid #dce1e6; text-align:left; font-size:0.86rem; }}
  th {{ background:#f1f4f8; }}
</style></head>
<body>
<header><strong>FinAI Paper Traceability</strong><div><a href="/">Studio Hub</a> · <a href="/empirical">Empirical Lab</a></div></header>
<div class="wrap">{body_tbl}</div>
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
        if not self._running or self._server is None:
            try:
                with socket.create_connection(("localhost", self.port), timeout=1):
                    return True
            except Exception:
                return False
        return True

    def start(self, open_browser: bool = True) -> bool:
        if self.is_running():
            print(f"  可视化服务已运行于 {self.url}")
            return True

        try:
            self._server = ThreadingHTTPServer(("localhost", self.port), WFHandler)
        except OSError as exc:
            if "Address already in use" in str(exc) or exc.errno == 48:
                print(f"  端口 {self.port} 已被占用，请先关闭占用进程或指定 --port")
                try:
                    import subprocess
                    result = subprocess.run(
                        ["lsof", "-i", f":{self.port}"],
                        capture_output=True, text=True, timeout=5
                    )
                    if result.stdout.strip():
                        print(f"  占用进程:\n{result.stdout.strip()}")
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

    server.start(open_browser=not args.no_browser)

    print("\n  按 Ctrl+C 停止服务\n")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\n  停止服务...")
        server.stop()
        print("  已停止")


if __name__ == "__main__":
    main()
