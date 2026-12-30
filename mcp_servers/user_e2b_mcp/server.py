#!/usr/bin/env python3
"""
user-e2b-mcp — 云端代码执行沙箱 MCP 服务器
==========================================
通过 E2B 云端沙箱安全执行 Python 代码，防止恶意代码危害本地系统。

安装依赖：
    pip install e2b-code-interpreter mcp
    # 获取 API Key: https://e2b.dev/dashboard

重要：
    - E2B Python SDK (e2b-code-interpreter) 仅支持 Python 代码执行
    - JavaScript 执行已移除（E2B 不支持）
    - run_code 返回 Execution 对象，输出在 .logs.stdout / .logs.stderr
    - sandbox.run_command() 返回 CommandResult 对象

Usage:
    python server.py
"""

from __future__ import annotations

import ast
import json
import math
import operator
import os
import re
import shlex
import sys
import time
import warnings
from pathlib import Path
from typing import Any

warnings.filterwarnings("ignore")

_SERVER_DIR = Path(__file__).resolve().parent
_PROJECT_ROOT = _SERVER_DIR.parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

try:
    from dotenv import load_dotenv
    env_file = _PROJECT_ROOT / ".env"
    if env_file.exists():
        load_dotenv(env_file, override=False)
except ImportError:
    pass

try:
    from mcp.server import Server, NotificationOptions
    from mcp.server.stdio import stdio_server
    from mcp.types import Tool, TextContent
    from mcp.server.models import InitializationOptions
except ImportError:
    print("ERROR: mcp package required. Run: pip install mcp", file=sys.stderr, flush=True)
    sys.exit(1)

server = Server("user-e2b-mcp")

# ── 配置 ───────────────────────────────────────────────────────────────────────
E2B_API_KEY = ""
TIMEOUT_SECONDS = 30

_PEP508_RE = re.compile(
    r"^[A-Za-z0-9]([A-Za-z0-9._-]*[A-Za-z0-9])?"
    r"(\[[A-Za-z0-9,._-]+\])?"
    r"([<>=!~]=?[A-Za-z0-9.*+!_-]+(,[<>=!~]=?[A-Za-z0-9.*+!_-]+)*)?$"
)

_MAX_AST_NODES = 128
_MAX_EXPR_CHARS = 1024
_MAX_EXPONENT = 1000
_MAX_COLLECTION_LEN = 64

_SAFE_MATH_CONSTS = frozenset({"pi", "e", "tau", "inf", "nan"})
_SAFE_MATH_FUNCS = frozenset({
    "sqrt", "sin", "cos", "tan", "asin", "acos", "atan", "atan2",
    "sinh", "cosh", "tanh", "exp", "expm1", "log", "log2", "log10", "log1p",
    "ceil", "floor", "trunc", "fabs", "factorial", "gcd", "hypot",
    "isfinite", "isinf", "isnan", "degrees", "radians", "pow", "fmod",
    "comb", "perm",
})


def _validate_package_spec(pkg: Any) -> str | None:
    """Return error string if ``pkg`` is not a safe PEP-508 package specifier."""
    if not isinstance(pkg, str) or not pkg.strip() or len(pkg) > 128:
        return f"Invalid package specifier: {pkg!r}"
    if not _PEP508_RE.fullmatch(pkg):
        return f"Invalid package specifier: {pkg!r}"
    return None


def _safe_pow(base: Any, exp: Any) -> Any:
    if isinstance(base, bool) or isinstance(exp, bool) or not isinstance(base, (int, float)) or not isinstance(exp, (int, float)):
        raise ValueError("pow() requires numeric operands")
    if abs(exp) > _MAX_EXPONENT:
        raise ValueError(f"Exponent {exp} exceeds safety cap ({_MAX_EXPONENT})")
    if abs(base) > 1 and exp > 0 and exp * math.log10(abs(base)) > 308:
        raise ValueError("Exponentiation result exceeds numeric safety limit")
    return base ** exp


def _safe_len(obj: Any) -> int:
    if not isinstance(obj, (str, list, tuple)):
        raise ValueError(f"len() does not accept {type(obj).__name__}")
    return len(obj)


_SAFE_CALLABLES: dict[str, Any] = {
    "abs": abs,
    "min": min,
    "max": max,
    "sum": sum,
    "round": round,
    "pow": _safe_pow,
    "len": _safe_len,
    "int": int,
    "float": float,
    "bool": bool,
}

_BIN_OPS: dict[type[ast.operator], Any] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
}

_CMP_OPS: dict[type[ast.cmpop], Any] = {
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
}


def _safe_ast_eval(expression: str, data: Any = None) -> Any:
    """Evaluate a pure arithmetic/math expression via ``ast.parse(..., mode='eval')``.

    Never invokes ``eval()``; rejects attributes (except ``math.<whitelisted>``),
    subscripts, comprehensions, lambdas, dunder names, and oversized ASTs.
    """
    if not isinstance(expression, str) or not expression.strip():
        raise ValueError("Expression must be a non-empty string")
    if len(expression) > _MAX_EXPR_CHARS:
        raise ValueError(f"Expression too long (max {_MAX_EXPR_CHARS} chars)")

    env: dict[str, Any] = {}
    if data is not None:
        if not isinstance(data, dict):
            raise ValueError("data must be a JSON object / dict")
        for k, v in data.items():
            if not isinstance(k, str) or not k.isidentifier() or k.startswith("_") or "__" in k:
                raise ValueError(f"Disallowed variable identifier: {k!r}")
            if not isinstance(v, (int, float, bool, str)):
                raise ValueError(f"Unsupported data value type for {k!r}: {type(v).__name__}")
            if isinstance(v, str) and len(v) > _MAX_EXPR_CHARS:
                raise ValueError(f"String variable {k!r} exceeds {_MAX_EXPR_CHARS} chars")
            env[k] = v

    tree = ast.parse(expression, mode="eval")
    node_count = sum(1 for _ in ast.walk(tree))
    if node_count > _MAX_AST_NODES:
        raise ValueError(f"Expression AST too complex ({node_count} > {_MAX_AST_NODES} nodes)")

    for n in ast.walk(tree):
        if isinstance(n, ast.Name) and (n.id.startswith("_") or "__" in n.id):
            raise ValueError(f"Disallowed identifier: {n.id!r}")
        if isinstance(n, ast.Attribute) and (n.attr.startswith("_") or "__" in n.attr):
            raise ValueError(f"Disallowed attribute: {n.attr!r}")

    def _eval(node: ast.AST) -> Any:
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if isinstance(node, ast.Constant):
            val = node.value
            if val is None or isinstance(val, (int, float, bool)):
                return val
            if isinstance(val, str) and len(val) <= _MAX_EXPR_CHARS:
                return val
            raise ValueError(f"Disallowed constant type: {type(val).__name__}")
        if isinstance(node, ast.Name):
            if node.id == "True":
                return True
            if node.id == "False":
                return False
            if node.id == "None":
                return None
            if node.id in env:
                return env[node.id]
            raise ValueError(f"Unknown or disallowed variable: {node.id!r}")
        if isinstance(node, ast.Attribute):
            if isinstance(node.value, ast.Name) and node.value.id == "math" and node.attr in _SAFE_MATH_CONSTS:
                return getattr(math, node.attr)
            raise ValueError("Attribute access is not permitted")
        if isinstance(node, ast.UnaryOp):
            operand = _eval(node.operand)
            if isinstance(node.op, ast.UAdd):
                if isinstance(operand, bool) or not isinstance(operand, (int, float)):
                    raise ValueError("Unary '+' requires numeric operand")
                return +operand
            if isinstance(node.op, ast.USub):
                if isinstance(operand, bool) or not isinstance(operand, (int, float)):
                    raise ValueError("Unary '-' requires numeric operand")
                return -operand
            if isinstance(node.op, ast.Not):
                return not operand
            raise ValueError(f"Disallowed unary operator: {type(node.op).__name__}")
        if isinstance(node, ast.BinOp):
            left = _eval(node.left)
            right = _eval(node.right)
            if isinstance(node.op, ast.Pow):
                return _safe_pow(left, right)
            fn = _BIN_OPS.get(type(node.op))
            if fn is None:
                raise ValueError(f"Disallowed binary operator: {type(node.op).__name__}")
            if isinstance(left, (str, list, tuple)) or isinstance(right, (str, list, tuple)):
                raise ValueError("Arithmetic operators accept numeric operands only")
            return fn(left, right)
        if isinstance(node, ast.BoolOp):
            if isinstance(node.op, ast.And):
                res: Any = True
                for val_node in node.values:
                    res = _eval(val_node)
                    if not res:
                        return res
                return res
            if isinstance(node.op, ast.Or):
                res = False
                for val_node in node.values:
                    res = _eval(val_node)
                    if res:
                        return res
                return res
            raise ValueError(f"Disallowed boolean operator: {type(node.op).__name__}")
        if isinstance(node, ast.Compare):
            left = _eval(node.left)
            for op, comp in zip(node.ops, node.comparators):
                cmp_fn = _CMP_OPS.get(type(op))
                if cmp_fn is None:
                    raise ValueError(f"Disallowed comparison operator: {type(op).__name__}")
                right = _eval(comp)
                if not cmp_fn(left, right):
                    return False
                left = right
            return True
        if isinstance(node, ast.IfExp):
            return _eval(node.body) if _eval(node.test) else _eval(node.orelse)
        if isinstance(node, (ast.List, ast.Tuple)):
            if len(node.elts) > _MAX_COLLECTION_LEN:
                raise ValueError(f"Collection literal exceeds {_MAX_COLLECTION_LEN} items")
            items = [_eval(e) for e in node.elts]
            return tuple(items) if isinstance(node, ast.Tuple) else items
        if isinstance(node, ast.Call):
            if node.keywords:
                raise ValueError("Keyword arguments are not permitted in safe_eval")
            if any(isinstance(a, ast.Starred) for a in node.args):
                raise ValueError("Starred arguments are not permitted in safe_eval")
            args = [_eval(a) for a in node.args]
            if isinstance(node.func, ast.Name) and node.func.id in _SAFE_CALLABLES:
                return _SAFE_CALLABLES[node.func.id](*args)
            if (
                isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "math"
                and node.func.attr in _SAFE_MATH_FUNCS
            ):
                fname = node.func.attr
                if fname == "pow":
                    if len(args) != 2:
                        raise ValueError("math.pow expects 2 arguments")
                    return float(_safe_pow(args[0], args[1]))
                if fname == "factorial":
                    if len(args) != 1 or isinstance(args[0], bool) or not isinstance(args[0], int) or args[0] < 0 or args[0] > 170:
                        raise ValueError("math.factorial argument must be an integer in [0, 170]")
                return getattr(math, fname)(*args)
            raise ValueError("Function call is not in safe_eval whitelist")
        raise ValueError(f"Disallowed syntax: {type(node).__name__}")

    return _eval(tree)

# ── 工具定义 ───────────────────────────────────────────────────────────────

TOOLS = [
    Tool(
        name="e2b_run",
        description="在云端沙箱中执行 Python 代码（完全隔离的安全执行环境）。\n\n"
                    "功能：超时控制、包安装、stdout/stderr 捕获。\n"
                    "注意：需要 E2B_API_KEY（从 https://e2b.dev 获取）。\n"
                    "注意：E2B 仅支持 Python，不支持 JavaScript。",
        inputSchema={
            "type": "object",
            "properties": {
                "code": {"type": "string", "description": "要执行的 Python 代码"},
                "timeout": {"type": "integer", "description": "超时秒数（默认30）", "default": 30},
                "packages": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "执行前安装的包列表，如 ['numpy', 'pandas']",
                },
                "network": {"type": "boolean", "description": "允许网络访问", "default": True},
            },
            "required": ["code"],
        },
    ),
    Tool(
        name="e2b_install",
        description="在沙箱中预安装 Python 包（后续 e2b_run 可用）。",
        inputSchema={
            "type": "object",
            "properties": {
                "packages": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "要安装的包名列表",
                },
                "timeout": {"type": "integer", "description": "超时秒数（默认60）", "default": 60},
            },
            "required": ["packages"],
        },
    ),
    Tool(
        name="e2b_status",
        description="检查 E2B 沙箱服务状态和配额。",
        inputSchema={"type": "object", "properties": {}},
    ),
    Tool(
        name="e2b_safe_eval",
        description="安全的数学/表达式求值（不需要 E2B，本地执行）。",
        inputSchema={
            "type": "object",
            "properties": {
                "expression": {"type": "string", "description": "数学表达式或简单 Python 表达式"},
                "data": {"type": "object", "description": "变量上下文"},
            },
            "required": ["expression"],
        },
    ),
]


# ── 工具处理器 ─────────────────────────────────────────────────────────────

async def handle_e2b_run(args: dict) -> list[TextContent]:
    code = args.get("code", "")
    timeout = args.get("timeout", TIMEOUT_SECONDS)
    packages = args.get("packages", [])
    args.get("network", True)

    if packages:
        for pkg in packages:
            if err := _validate_package_spec(pkg):
                return [TextContent(type="text", text=json.dumps({
                    "success": False,
                    "error": err,
                }, ensure_ascii=False))]

    if not E2B_API_KEY:
        return [TextContent(type="text", text=json.dumps({
            "success": False,
            "error": "E2B_API_KEY not set. Get one at https://e2b.dev/dashboard",
            "code_preview": code[:200] if code else "",
        }, ensure_ascii=False))]

    try:
        from e2b_code_interpreter import Sandbox
    except ImportError:
        return [TextContent(type="text", text=json.dumps({
            "success": False,
            "error": "e2b-code-interpreter not installed. Run: pip install e2b-code-interpreter",
        }, ensure_ascii=False))]

    try:
        async with Sandbox.create(api_key=E2B_API_KEY, timeout=timeout) as sandbox:
            # 预安装包
            if packages:
                for pkg in packages:
                    cmd_result = await sandbox.run_command(f"pip install -- {shlex.quote(pkg)}", timeout=60)
                    if cmd_result.exit_code != 0:
                        return [TextContent(type="text", text=json.dumps({
                            "success": False,
                            "error": f"Failed to install {pkg}: {cmd_result.stdout}",
                            "stderr": cmd_result.stderr,
                        }, ensure_ascii=False))]

            # 执行代码
            start = time.time()
            execution = await sandbox.run_code(code, timeout=timeout)
            elapsed = time.time() - start

            # 提取输出（E2B Execution.logs 是列表）
            logs = execution.logs if hasattr(execution, 'logs') else []
            stdout_parts = []
            stderr_parts = []
            for log in logs:
                if hasattr(log, 'is_stderr') and log.is_stderr:
                    stderr_parts.append(str(log.text) if hasattr(log, 'text') else str(log))
                else:
                    stdout_parts.append(str(log.text) if hasattr(log, 'text') else str(log))

            stdout = "\n".join(stdout_parts)
            stderr = "\n".join(stderr_parts)

            # 检查是否有错误
            has_error = (
                hasattr(execution, 'error') and execution.error is not None
            ) or execution.exit_code != 0

            return [TextContent(type="text", text=json.dumps({
                "success": not has_error,
                "stdout": stdout,
                "stderr": stderr,
                "exit_code": execution.exit_code if hasattr(execution, 'exit_code') else 1,
                "error": str(execution.error) if has_error and hasattr(execution, 'error') else None,
                "elapsed_seconds": round(elapsed, 2),
                "sandbox": "e2b-code-interpreter",
            }, ensure_ascii=False, indent=2))]

    except Exception as e:
        return [TextContent(type="text", text=json.dumps({
            "success": False,
            "error": str(e),
            "error_type": type(e).__name__,
        }, ensure_ascii=False))]


async def handle_e2b_install(args: dict) -> list[TextContent]:
    packages = args.get("packages", [])
    timeout = args.get("timeout", 60)

    for pkg in packages:
        if err := _validate_package_spec(pkg):
            return [TextContent(type="text", text=json.dumps({
                "success": False,
                "error": err,
            }, ensure_ascii=False))]

    if not E2B_API_KEY:
        return [TextContent(type="text", text=json.dumps({
            "success": False,
            "error": "E2B_API_KEY not set",
        }, ensure_ascii=False))]

    try:
        from e2b_code_interpreter import Sandbox
    except ImportError:
        return [TextContent(type="text", text=json.dumps({
            "success": False,
            "error": "e2b-code-interpreter not installed. Run: pip install e2b-code-interpreter",
        }, ensure_ascii=False))]

    try:
        async with Sandbox.create(api_key=E2B_API_KEY, timeout=timeout) as sandbox:
            results = []
            for pkg in packages:
                cmd_result = await sandbox.run_command(f"pip install -- {shlex.quote(pkg)}", timeout=timeout)
                results.append({
                    "package": pkg,
                    "success": cmd_result.exit_code == 0,
                    "stdout": cmd_result.stdout,
                    "stderr": cmd_result.stderr,
                })

            all_success = all(r["success"] for r in results)
            return [TextContent(type="text", text=json.dumps({
                "success": all_success,
                "packages": results,
                "message": f"Installed {sum(r['success'] for r in results)}/{len(results)} packages",
            }, ensure_ascii=False, indent=2))]

    except Exception as e:
        return [TextContent(type="text", text=json.dumps({
            "success": False,
            "error": str(e),
        }, ensure_ascii=False))]


async def handle_e2b_status(args: dict) -> list[TextContent]:
    if not E2B_API_KEY:
        return [TextContent(type="text", text=json.dumps({
            "configured": False,
            "message": "E2B_API_KEY not set. Get one at https://e2b.dev/dashboard",
        }, ensure_ascii=False))]

    return [TextContent(type="text", text=json.dumps({
        "configured": True,
        "message": "E2B configured. API key found.",
        "note": "Check https://e2b.dev/dashboard for quota info",
    }, ensure_ascii=False))]


async def handle_e2b_safe_eval(args: dict) -> list[TextContent]:
    """安全的本地表达式求值（纯 AST 求值，严禁 eval()）。"""
    expression = args.get("expression", "")
    data = args.get("data", {})
    if not isinstance(expression, str) or len(expression) > _MAX_EXPR_CHARS:
        return [TextContent(type="text", text=json.dumps({
            "error": f"Expression invalid or too long (max {_MAX_EXPR_CHARS} chars)",
        }))]

    try:
        result = _safe_ast_eval(expression, data)
        return [TextContent(type="text", text=json.dumps({
            "expression": expression,
            "result": result,
            "type": type(result).__name__,
        }))]
    except Exception as e:
        return [TextContent(type="text", text=json.dumps({
            "error": str(e),
            "expression": expression,
        }))]


TOOL_HANDLERS = {
    "e2b_run": handle_e2b_run,
    "e2b_install": handle_e2b_install,
    "e2b_status": handle_e2b_status,
    "e2b_safe_eval": handle_e2b_safe_eval,
}


# ── MCP Server Entry ────────────────────────────────────────────────────────

@server.list_tools()
async def list_tools() -> list[Tool]:
    return TOOLS


@server.call_tool()
async def call_tool(name: str, arguments: dict) -> list[TextContent]:
    handler = TOOL_HANDLERS.get(name)
    if not handler:
        return [TextContent(type="text", text=json.dumps({"error": f"Unknown tool: {name}"}))]
    try:
        return await handler(arguments)
    except Exception as e:
        return [TextContent(type="text", text=json.dumps({"error": str(e), "tool": name}))]


async def main():
    global E2B_API_KEY
    E2B_API_KEY = os.environ.get("E2B_API_KEY", "")

    key_status = "configured" if E2B_API_KEY else "NOT CONFIGURED"
    print(f"user-e2b-mcp starting... E2B: {key_status} (get key at https://e2b.dev/dashboard)", file=sys.stderr, flush=True)
    async with stdio_server() as (read_stream, write_stream):
        await server.run(
            read_stream, write_stream,
            InitializationOptions(
                server_name="user-e2b-mcp",
                server_version="1.1.0",
                capabilities=server.get_capabilities(
                    notification_options=NotificationOptions(),
                    experimental_capabilities={},
                ),
            ),
        )


if __name__ == "__main__":
    import asyncio
    asyncio.run(main())
