"""Structural Causal DAG Engine & Empirical Package DAG Auditor (pure Python).

Implements exact Pearlian graphical causal auditing with zero third-party graph
dependencies:

  1. Exact **d-separation** via the Lauritzen et al. (1990) moralized ancestral
     graph algorithm (``is_d_separated(dag, x, y, z)``).
  2. **Bad-control detector** (post-treatment descendants of treatment,
     mechanism/mediator-as-control, descendants of outcome, treatment/outcome
     leakage into controls).
  3. **Collider bias detector** (conditioning on a common effect or its
     descendant, including classic ``T -> C <- Y`` and M-bias ``U1 -> C <- U2``).
  4. **Backdoor adjustment set finder** (Pearl's backdoor criterion on
     ``G_{\\underline{X}}``).
  5. **Empirical package auditor & Studio SVG payload builder**:
     ``audit_package_dag(package, edges=None)`` and
     ``build_causal_dag_payload(package, edges=None)``.
"""

from __future__ import annotations

import itertools
import re
from collections import deque
from dataclasses import asdict, dataclass, field
from typing import Any, Iterable, Mapping, Sequence

__all__ = [
    "DAGNode",
    "DAGFinding",
    "DAGAuditReport",
    "CausalDAG",
    "CausalDAGAuditor",
    "is_d_separated",
    "satisfies_backdoor",
    "find_backdoor_adjustment_sets",
    "detect_bad_controls",
    "detect_collider_bias",
    "audit_package_dag",
    "build_causal_dag_payload",
]

_POST_CUE_RE = re.compile(
    r"(处理后|政策后|事后|post[-_\s]?treat|after[-_\s]?treat|post[-_\s]?policy|endogenous)",
    re.I,
)
_OUTCOME_CUE_RE = re.compile(
    r"(最终结果|被解释变量|结果变量|outcome\s+descendant|downstream\s+outcome)",
    re.I,
)
_MEDIATOR_CUE_RE = re.compile(
    r"(机制|中介|传导|渠道|mediator|channel|mechanism)",
    re.I,
)
_SELECTION_CUE_RE = re.compile(
    r"(名单|选择|申报|试点|处理|进入|selection|assign|treat|propensity|eligibility)",
    re.I,
)
_MEASURE_AFFIX_RE = re.compile(
    r"(增长率|对数|份额|占比|增速|比重|存量|规模|余额|深度|水平|人均|率)$"
)


def _norm_text(s: str) -> str:
    return re.sub(r"[\s_\-]+", "", (s or "").lower())


def _same_construct(a: str, b: str) -> bool:
    na, nb = _norm_text(a), _norm_text(b)
    if not na or not nb:
        return False
    if na == nb:
        return True
    sa = _MEASURE_AFFIX_RE.sub("", na)
    sb = _MEASURE_AFFIX_RE.sub("", nb)
    min_len = 2 if re.search(r"[\u4e00-\u9fff]", sa) else 4
    return bool(sa and sb and len(sa) >= min_len and sa == sb)


def _as_node_set(nodes: str | Iterable[str] | None) -> set[str]:
    if nodes is None:
        return set()
    if isinstance(nodes, str):
        return {nodes}
    return {str(n) for n in nodes}


# ─────────────────────────────────────────────────────────────────────────────
# DATA STRUCTURES
# ─────────────────────────────────────────────────────────────────────────────


@dataclass
class DAGNode:
    """Node metadata in a structural causal DAG."""

    id: str
    label: str = ""
    role: str = "other"  # treatment | outcome | confounder | mediator | control | collider | instrument | unobserved | other
    timing: str = "unknown"  # pre | post | unknown
    observed: bool = True
    meta: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.label:
            self.label = self.id


@dataclass
class DAGFinding:
    """Structured causal identification finding from DAG auditing."""

    severity: str  # error | warning | info
    code: str
    nodes: list[str]
    message: str
    fix: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class DAGAuditReport:
    """Complete output of ``audit_package_dag``."""

    passed: bool
    summary: str
    treatment: str
    outcome: str
    controls: list[str]
    mediators: list[str]
    findings: list[DAGFinding] = field(default_factory=list)
    bad_controls: list[DAGFinding] = field(default_factory=list)
    colliders: list[DAGFinding] = field(default_factory=list)
    valid_adjustment_sets: list[list[str]] = field(default_factory=list)
    controls_satisfy_backdoor: bool = True
    thinking_questions: list[str] = field(default_factory=list)
    dag: CausalDAG | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "summary": self.summary,
            "treatment": self.treatment,
            "outcome": self.outcome,
            "controls": list(self.controls),
            "mediators": list(self.mediators),
            "findings": [f.to_dict() for f in self.findings],
            "bad_controls": [f.to_dict() for f in self.bad_controls],
            "colliders": [f.to_dict() for f in self.colliders],
            "valid_adjustment_sets": [list(s) for s in self.valid_adjustment_sets],
            "controls_satisfy_backdoor": self.controls_satisfy_backdoor,
            "thinking_questions": list(self.thinking_questions),
        }


# ─────────────────────────────────────────────────────────────────────────────
# STRUCTURAL CAUSAL DAG
# ─────────────────────────────────────────────────────────────────────────────


class CausalDAG:
    """Pure-Python directed acyclic graph for structural causal inference."""

    def __init__(
        self,
        edges: Iterable[tuple[str, str]] = (),
        nodes: Iterable[str | DAGNode] = (),
    ) -> None:
        self._nodes: dict[str, DAGNode] = {}
        self._children: dict[str, set[str]] = {}
        self._parents: dict[str, set[str]] = {}

        for n in nodes:
            if isinstance(n, DAGNode):
                self.add_node(
                    n.id,
                    label=n.label,
                    role=n.role,
                    timing=n.timing,
                    observed=n.observed,
                    **n.meta,
                )
            else:
                self.add_node(str(n))
        for u, v in edges:
            self.add_edge(str(u), str(v))

    def add_node(
        self,
        node_id: str,
        *,
        label: str | None = None,
        role: str | None = None,
        timing: str | None = None,
        observed: bool | None = None,
        **meta: Any,
    ) -> DAGNode:
        if node_id not in self._nodes:
            self._nodes[node_id] = DAGNode(
                id=node_id,
                label=label or node_id,
                role=role or "other",
                timing=timing or "unknown",
                observed=True if observed is None else bool(observed),
                meta=dict(meta),
            )
            self._children.setdefault(node_id, set())
            self._parents.setdefault(node_id, set())
        else:
            existing = self._nodes[node_id]
            if label is not None:
                existing.label = label
            if role is not None and (existing.role == "other" or role in {"treatment", "outcome", "mediator", "collider"}):
                existing.role = role
            if timing is not None and timing != "unknown":
                existing.timing = timing
            if observed is not None:
                existing.observed = bool(observed)
            if meta:
                existing.meta.update(meta)
        return self._nodes[node_id]

    def add_edge(self, u: str, v: str) -> None:
        if u == v:
            return
        self.add_node(u)
        self.add_node(v)
        self._children[u].add(v)
        self._parents[v].add(u)

    def remove_edge(self, u: str, v: str) -> None:
        if u in self._children:
            self._children[u].discard(v)
        if v in self._parents:
            self._parents[v].discard(u)

    @property
    def nodes(self) -> dict[str, DAGNode]:
        return self._nodes

    def edges(self) -> list[tuple[str, str]]:
        out: list[tuple[str, str]] = []
        for u in sorted(self._children):
            for v in sorted(self._children[u]):
                out.append((u, v))
        return out

    def parents(self, node: str) -> set[str]:
        return set(self._parents.get(node, ()))

    def children(self, node: str) -> set[str]:
        return set(self._children.get(node, ()))

    def ancestors(self, nodes: str | Iterable[str], *, include_self: bool = False) -> set[str]:
        seeds = _as_node_set(nodes)
        visited: set[str] = set()
        q: deque[str] = deque()
        for s in seeds:
            if s in self._nodes:
                if include_self:
                    visited.add(s)
                q.append(s)
        while q:
            cur = q.popleft()
            for p in self._parents.get(cur, ()):
                if p not in visited:
                    visited.add(p)
                    q.append(p)
        return visited

    def descendants(self, nodes: str | Iterable[str], *, include_self: bool = False) -> set[str]:
        seeds = _as_node_set(nodes)
        visited: set[str] = set()
        q: deque[str] = deque()
        for s in seeds:
            if s in self._nodes:
                if include_self:
                    visited.add(s)
                q.append(s)
        while q:
            cur = q.popleft()
            for c in self._children.get(cur, ()):
                if c not in visited:
                    visited.add(c)
                    q.append(c)
        return visited

    def is_dag(self) -> bool:
        """Check acyclicity via Kahn's algorithm."""
        in_deg = {n: len(self._parents[n]) for n in self._nodes}
        q = deque(n for n, d in in_deg.items() if d == 0)
        seen = 0
        while q:
            u = q.popleft()
            seen += 1
            for v in self._children[u]:
                in_deg[v] -= 1
                if in_deg[v] == 0:
                    q.append(v)
        return seen == len(self._nodes)

    def without_outgoing(self, nodes: str | Iterable[str]) -> CausalDAG:
        """Return mutilated graph G_{\\underline{X}} (all outgoing edges from X removed)."""
        cut = _as_node_set(nodes)
        new_edges = [(u, v) for (u, v) in self.edges() if u not in cut]
        return CausalDAG(edges=new_edges, nodes=self._nodes.values())

    def directed_paths(
        self,
        source: str,
        target: str,
        *,
        max_paths: int = 50,
    ) -> list[list[str]]:
        """Find simple directed paths from source to target."""
        if source not in self._nodes or target not in self._nodes:
            return []
        paths: list[list[str]] = []
        stack: list[tuple[str, list[str]]] = [(source, [source])]
        while stack and len(paths) < max_paths:
            cur, path = stack.pop()
            if cur == target and len(path) > 1:
                paths.append(path)
                continue
            for nxt in sorted(self._children.get(cur, ())):
                if nxt not in path:
                    stack.append((nxt, path + [nxt]))
        return paths


# ─────────────────────────────────────────────────────────────────────────────
# EXACT D-SEPARATION & BACKDOOR CRITERION
# ─────────────────────────────────────────────────────────────────────────────


def is_d_separated(
    dag: CausalDAG,
    x: str | Iterable[str],
    y: str | Iterable[str],
    z: str | Iterable[str] | None = None,
) -> bool:
    """Exact d-separation test X _|_ Y | Z using Lauritzen's moralized ancestral graph.

    Algorithm (Lauritzen, Dawid, Larsen & Leimer 1990):
      1. Form the ancestral set A = Ancestors(X U Y U Z) (inclusive).
      2. Build the induced subgraph G_A on A.
      3. Moralize G_A: make all edges undirected and connect every pair of
         co-parents (p1, p2) sharing a common child w in A.
      4. Delete all nodes in Z from the moral graph.
      5. X and Y are d-separated given Z iff no path connects (X \\ Z) to (Y \\ Z).
    """
    X = _as_node_set(x) & set(dag.nodes)
    Y = _as_node_set(y) & set(dag.nodes)
    Z = _as_node_set(z) & set(dag.nodes)

    X_rem = X - Z
    Y_rem = Y - Z
    if not X_rem or not Y_rem:
        return True
    if X_rem & Y_rem:
        return False

    anc = dag.ancestors(X | Y | Z, include_self=True)

    # Build undirected moralized graph on anc
    adj: dict[str, set[str]] = {n: set() for n in anc}
    for u in anc:
        for v in dag.children(u):
            if v in anc:
                adj[u].add(v)
                adj[v].add(u)
    # Marry co-parents of every node w in anc
    for w in anc:
        pa = [p for p in dag.parents(w) if p in anc]
        for i in range(len(pa)):
            for j in range(i + 1, len(pa)):
                adj[pa[i]].add(pa[j])
                adj[pa[j]].add(pa[i])

    # BFS from X_rem avoiding Z
    visited = set(X_rem)
    q = deque(X_rem)
    while q:
        cur = q.popleft()
        if cur in Y_rem:
            return False
        for nxt in adj.get(cur, ()):
            if nxt not in Z and nxt not in visited:
                if nxt in Y_rem:
                    return False
                visited.add(nxt)
                q.append(nxt)
    return True


def satisfies_backdoor(
    dag: CausalDAG,
    treatment: str,
    outcome: str,
    adjustment_set: Iterable[str],
) -> bool:
    """Check Pearl's Backdoor Criterion for adjustment_set relative to (treatment, outcome)."""
    Z = _as_node_set(adjustment_set)
    if treatment in Z or outcome in Z:
        return False
    desc_t = dag.descendants(treatment, include_self=False)
    if Z & desc_t:
        return False
    mutilated = dag.without_outgoing(treatment)
    return is_d_separated(mutilated, treatment, outcome, Z)


def find_backdoor_adjustment_sets(
    dag: CausalDAG,
    treatment: str,
    outcome: str,
    observed: Iterable[str] | None = None,
    *,
    max_sets: int = 10,
) -> list[list[str]]:
    """Find minimal valid backdoor adjustment sets among observed non-descendants of treatment."""
    if treatment not in dag.nodes or outcome not in dag.nodes:
        return []

    if observed is None:
        obs_set = {nid for nid, node in dag.nodes.items() if node.observed}
    else:
        obs_set = _as_node_set(observed) & set(dag.nodes)

    desc_t = dag.descendants(treatment, include_self=True)
    candidates = sorted(obs_set - desc_t - {outcome})
    mutilated = dag.without_outgoing(treatment)

    # Empty set valid?
    if is_d_separated(mutilated, treatment, outcome, set()):
        return [[]]

    found: list[frozenset[str]] = []

    # Exact minimal-set search for moderate candidate counts (<= 14)
    if len(candidates) <= 14:
        for k in range(1, len(candidates) + 1):
            for combo in itertools.combinations(candidates, k):
                cset = frozenset(combo)
                if any(prev.issubset(cset) for prev in found):
                    continue
                if is_d_separated(mutilated, treatment, outcome, cset):
                    found.append(cset)
                    if len(found) >= max_sets:
                        return [sorted(s) for s in found]
        return [sorted(s) for s in found]

    # Larger graphs: check canonical backdoor sets (parents of T, ancestors of T/Y)
    pa_t = sorted(dag.parents(treatment) & set(candidates))
    if pa_t and is_d_separated(mutilated, treatment, outcome, pa_t):
        found.append(frozenset(pa_t))
    anc_ty = sorted((dag.ancestors({treatment, outcome}) & set(candidates)))
    if anc_ty and is_d_separated(mutilated, treatment, outcome, anc_ty):
        if not any(prev.issubset(frozenset(anc_ty)) for prev in found):
            found.append(frozenset(anc_ty))
    return [sorted(s) for s in found[:max_sets]]


# ─────────────────────────────────────────────────────────────────────────────
# BAD-CONTROL & COLLIDER BIAS DETECTORS
# ─────────────────────────────────────────────────────────────────────────────


def detect_bad_controls(
    dag: CausalDAG,
    treatment: str,
    outcome: str,
    controls: Sequence[str],
    mediators: Sequence[str] = (),
) -> list[DAGFinding]:
    """Detect post-treatment controls, mediators-as-control, and outcome descendants."""
    findings: list[DAGFinding] = []
    desc_t = dag.descendants(treatment, include_self=False)
    desc_y = dag.descendants(outcome, include_self=False)
    med_set = set(mediators)

    # Nodes lying on any directed path from treatment to outcome (structural mediators)
    on_causal_path: set[str] = set()
    for path in dag.directed_paths(treatment, outcome):
        for mid in path[1:-1]:
            on_causal_path.add(mid)

    for ctrl in controls:
        node = dag.nodes.get(ctrl)
        if ctrl == treatment or _same_construct(ctrl, treatment):
            findings.append(
                DAGFinding(
                    severity="error",
                    code="treatment_as_control",
                    nodes=[ctrl, treatment],
                    message=f"Control '{ctrl}' duplicates treatment '{treatment}'.",
                    fix=f"Remove '{ctrl}' from the control battery.",
                )
            )
            continue

        if ctrl == outcome or _same_construct(ctrl, outcome):
            findings.append(
                DAGFinding(
                    severity="error",
                    code="outcome_as_control",
                    nodes=[ctrl, outcome],
                    message=f"Control '{ctrl}' is the same construct as outcome '{outcome}'.",
                    fix=f"Remove '{ctrl}' from controls; never regress Y on a rescaled copy of Y.",
                )
            )
            continue

        if ctrl in on_causal_path or ctrl in med_set or any(_same_construct(ctrl, m) for m in med_set):
            findings.append(
                DAGFinding(
                    severity="error",
                    code="mechanism_as_control",
                    nodes=[treatment, ctrl, outcome],
                    message=(
                        f"Over-control / bad control: '{ctrl}' is a mechanism/mediator on the causal path "
                        f"{treatment} -> {ctrl} -> {outcome}. Conditioning on it blocks the causal effect."
                    ),
                    fix=f"Remove '{ctrl}' from baseline controls and test it as a mechanism channel (T -> M).",
                )
            )
            continue

        if ctrl in desc_y:
            findings.append(
                DAGFinding(
                    severity="error",
                    code="outcome_descendant_control",
                    nodes=[outcome, ctrl],
                    message=(
                        f"Bad control: '{ctrl}' is a descendant of outcome '{outcome}' "
                        f"(conditioning induces endogenous selection bias)."
                    ),
                    fix=f"Drop '{ctrl}' from controls; only pre-treatment variables may enter the control battery.",
                )
            )
            continue

        is_post_timing = bool(node is not None and node.timing == "post")
        if ctrl in desc_t or is_post_timing:
            findings.append(
                DAGFinding(
                    severity="error",
                    code="post_treatment_control",
                    nodes=[treatment, ctrl],
                    message=(
                        f"Bad control: '{ctrl}' is a post-treatment variable (affected by '{treatment}')."
                    ),
                    fix=f"Drop '{ctrl}' or replace it with its pre-treatment baseline value interacted with time FE.",
                )
            )

    return findings


def detect_collider_bias(
    dag: CausalDAG,
    treatment: str,
    outcome: str,
    controls: Sequence[str],
) -> list[DAGFinding]:
    """Detect collider bias from conditioning on a common effect or its descendant.

    Checks two structural signatures:
      1. **Common-effect collider**: a control ``c`` (or an ancestor of ``c``) has
         in-degree >= 2 and is a descendant of both ``treatment`` and ``outcome``
         (e.g. ``T -> C <- Y`` or ``T -> C <- Y, C -> D``).
      2. **M-bias / backdoor-opening collider**: conditioning on ``c`` opens a
         non-causal path between ``treatment`` and ``outcome`` in ``G_{\\underline{X}}``
         that was closed without ``c`` (e.g. ``U1 -> T, U1 -> M, U2 -> M, U2 -> Y``).
    """
    findings: list[DAGFinding] = []
    mutilated = dag.without_outgoing(treatment)
    desc_t = dag.descendants(treatment, include_self=True)
    desc_y = dag.descendants(outcome, include_self=True)
    ctrl_set = set(controls)

    # Identify all structural colliders (nodes with >= 2 parents)
    all_colliders = {n for n in dag.nodes if len(dag.parents(n)) >= 2}

    for ctrl in controls:
        if ctrl not in dag.nodes or ctrl in {treatment, outcome}:
            continue
        anc_incl = dag.ancestors(ctrl, include_self=True)
        # 1. Common effect of T and Y (or descendant thereof)
        common_effect_colliders = [
            col
            for col in (anc_incl & all_colliders)
            if (col in desc_t and col in desc_y)
        ]
        if common_effect_colliders:
            col = sorted(common_effect_colliders)[0]
            kind = "collider" if col == ctrl else f"descendant of collider '{col}'"
            findings.append(
                DAGFinding(
                    severity="error",
                    code="collider_bias_common_effect",
                    nodes=sorted({treatment, outcome, col, ctrl}),
                    message=(
                        f"Collider bias: conditioning on '{ctrl}' ({kind}) opens a spurious "
                        f"association between '{treatment}' and '{outcome}'."
                    ),
                    fix=f"Do NOT condition on '{ctrl}'; drop it from controls and sample selection.",
                )
            )
            continue

        # 2. M-bias / path-opening collider in G_{\underline{X}}
        # Check if ctrl (or its collider ancestor) opens a path in G_{\underline{X}}
        # relative to the remaining controls (and relative to empty set).
        other_ctrls = ctrl_set - {ctrl}
        opens_from_empty = (
            is_d_separated(mutilated, treatment, outcome, set())
            and not is_d_separated(mutilated, treatment, outcome, {ctrl})
        )
        opens_from_others = (
            is_d_separated(mutilated, treatment, outcome, other_ctrls)
            and not is_d_separated(mutilated, treatment, outcome, ctrl_set)
        )
        if opens_from_empty or opens_from_others:
            collider_ancs = sorted(anc_incl & all_colliders)
            col_label = collider_ancs[0] if collider_ancs else ctrl
            findings.append(
                DAGFinding(
                    severity="error",
                    code="collider_bias_m_bias",
                    nodes=sorted({treatment, outcome, col_label, ctrl}),
                    message=(
                        f"Collider / M-bias: conditioning on '{ctrl}' unblocks collider '{col_label}' "
                        f"and opens a non-causal backdoor path between '{treatment}' and '{outcome}'."
                    ),
                    fix=f"Remove '{ctrl}' from the control set (or additionally condition on one of its parent confounders if observed).",
                )
            )

    return findings


# ─────────────────────────────────────────────────────────────────────────────
# EMPIRICAL PACKAGE DAG AUDITOR & STUDIO SVG PAYLOAD
# ─────────────────────────────────────────────────────────────────────────────


def _build_dag_from_package(
    package: Mapping[str, Any],
    edges: Iterable[tuple[str, str]] | None = None,
) -> tuple[CausalDAG, str, str, list[str], list[str]]:
    """Construct a structural CausalDAG from empirical_package.json + optional explicit edges."""
    treatment = str(package.get("x_construct") or "").strip() or "Treatment (T)"
    outcome = str(package.get("y_construct") or "").strip() or "Outcome (Y)"

    dag = CausalDAG()
    dag.add_node(treatment, label=treatment, role="treatment", timing="pre")
    dag.add_node(outcome, label=outcome, role="outcome", timing="post")

    explicit_edges = list(edges or [])
    if not explicit_edges and isinstance(package.get("causal_dag"), Mapping):
        raw_edges = package["causal_dag"].get("edges") or []
        for item in raw_edges:
            if isinstance(item, (list, tuple)) and len(item) >= 2:
                explicit_edges.append((str(item[0]), str(item[1])))
            elif isinstance(item, Mapping) and item.get("source") and item.get("target"):
                explicit_edges.append((str(item["source"]), str(item["target"])))

    # Add mechanism channels
    mediators: list[str] = []
    for raw_m in package.get("mechanism_channels") or []:
        m_name = (
            str(raw_m.get("name") or raw_m.get("construct") or raw_m.get("var") or "").strip()
            if isinstance(raw_m, Mapping)
            else str(raw_m).strip()
        )
        if not m_name:
            continue
        mediators.append(m_name)
        dag.add_node(m_name, label=m_name, role="mediator", timing="post")
        if not explicit_edges:
            dag.add_edge(treatment, m_name)
            dag.add_edge(m_name, outcome)

    # Always connect T -> Y unless explicit edges already define the graph
    if not explicit_edges:
        dag.add_edge(treatment, outcome)
    else:
        for u, v in explicit_edges:
            dag.add_edge(u, v)

    # Extract controls from variable_jobs and battery
    controls: list[str] = []
    seen_controls: set[str] = set()
    for item in package.get("variable_jobs") or []:
        if not isinstance(item, Mapping):
            continue
        name = str(item.get("var") or item.get("name") or "").strip()
        if not name or name in seen_controls:
            continue
        seen_controls.add(name)
        controls.append(name)
        job = str(item.get("job") or "")
        basis = str(item.get("basis") or "")
        timing = str(item.get("timing") or "").strip().lower() or "unknown"
        role = str(item.get("role") or "").strip().lower() or "control"
        combined_text = f"{job} {basis}"

        if timing == "unknown":
            if _POST_CUE_RE.search(combined_text) or _OUTCOME_CUE_RE.search(combined_text):
                timing = "post"
            elif _SELECTION_CUE_RE.search(combined_text) or "事前" in combined_text or "pre" in combined_text.lower():
                timing = "pre"

        dag.add_node(
            name,
            label=name,
            role=role,
            timing=timing,
            job=job,
            basis=basis,
        )

        if not explicit_edges:
            # Infer structural edges from variable_jobs semantics
            if any(_same_construct(name, m) for m in mediators) or _MEDIATOR_CUE_RE.search(job):
                dag.add_edge(treatment, name)
                dag.add_edge(name, outcome)
            elif _OUTCOME_CUE_RE.search(combined_text):
                dag.add_edge(outcome, name)
            elif timing == "post" or _POST_CUE_RE.search(combined_text):
                dag.add_edge(treatment, name)
            elif _SELECTION_CUE_RE.search(combined_text):
                dag.add_edge(name, treatment)
                dag.add_edge(name, outcome)
            else:
                # Default pre-treatment precision / Y-environment control
                dag.add_edge(name, outcome)

    for raw_b in package.get("battery") or []:
        b_name = str(raw_b).strip()
        if b_name and b_name not in seen_controls:
            seen_controls.add(b_name)
            controls.append(b_name)
            dag.add_node(b_name, label=b_name, role="control", timing="unknown")
            if not explicit_edges:
                dag.add_edge(b_name, outcome)

    # Mark unobserved nodes if declared in package.causal_dag.unobserved
    if isinstance(package.get("causal_dag"), Mapping):
        for u_node in package["causal_dag"].get("unobserved") or []:
            u_id = str(u_node).strip()
            if u_id:
                dag.add_node(u_id, role="unobserved", observed=False)

    return dag, treatment, outcome, controls, mediators


def audit_package_dag(
    package: Mapping[str, Any],
    edges: Iterable[tuple[str, str]] | None = None,
) -> DAGAuditReport:
    """Audit an ``empirical_package.json`` object for structural causal DAG threats."""
    dag, treatment, outcome, controls, mediators = _build_dag_from_package(package, edges=edges)
    findings: list[DAGFinding] = []

    if not dag.is_dag():
        findings.append(
            DAGFinding(
                severity="error",
                code="cyclic_graph",
                nodes=list(dag.nodes.keys()),
                message="Causal graph contains a directed cycle (not a valid DAG).",
                fix="Break feedback loops by separating pre-treatment (t-1) and post-treatment (t) time indices.",
            )
        )

    bad_controls = detect_bad_controls(dag, treatment, outcome, controls, mediators=mediators)
    colliders = detect_collider_bias(dag, treatment, outcome, controls)
    findings.extend(bad_controls)
    findings.extend(colliders)

    # Check if controls satisfy backdoor criterion
    ctrl_satisfies = satisfies_backdoor(dag, treatment, outcome, controls)
    valid_sets = find_backdoor_adjustment_sets(dag, treatment, outcome)

    if not ctrl_satisfies and not bad_controls and not colliders:
        rec = f" Suggested minimal adjustment set: {valid_sets[0]}." if valid_sets else ""
        findings.append(
            DAGFinding(
                severity="warning",
                code="open_backdoor_path",
                nodes=[treatment, outcome],
                message=f"Current control set does not block all backdoor paths between '{treatment}' and '{outcome}'.{rec}",
                fix="Condition on a valid backdoor adjustment set of pre-treatment confounders.",
            )
        )

    # Check for controls lacking explicit jobs
    jobs_map = {
        str(item.get("var") or item.get("name") or "").strip(): str(item.get("job") or "").strip()
        for item in (package.get("variable_jobs") or [])
        if isinstance(item, Mapping)
    }
    for c in controls:
        if c not in jobs_map or len(jobs_map[c]) < 4:
            findings.append(
                DAGFinding(
                    severity="warning",
                    code="missing_control_job",
                    nodes=[c],
                    message=f"Control '{c}' has no explicit causal job linking it to treatment selection or pre-treatment Y.",
                    fix=f"Document '{c}' in variable_jobs (blocking selection or pre-treatment Y environment) or drop it.",
                )
            )

    n_errors = sum(1 for f in findings if f.severity == "error")
    n_warnings = sum(1 for f in findings if f.severity == "warning")
    passed = n_errors == 0

    questions = [
        f"每个控制变量是否严格在「{treatment}」发生之前测定？若为处理后变量，应移出控制电池。",
        f"控制变量中是否混入了「{treatment} → M → {outcome}」的机制渠道？机制变量应单列 T→M 表。",
        f"是否存在同时受「{treatment}」与「{outcome}」（或未观测混杂）影响的碰撞变量（Collider）被误控或用于样本筛选？",
        f"当前控制集是否构成满足后门准则（Backdoor Criterion）的最小调整集？",
    ]

    summary = (
        f"Causal DAG audit {'PASSED' if passed else 'FAILED'}: "
        f"{len(dag.nodes)} nodes, {len(dag.edges())} edges, "
        f"{n_errors} error(s) (bad_controls={len(bad_controls)}, colliders={len(colliders)}), "
        f"{n_warnings} warning(s)."
    )

    return DAGAuditReport(
        passed=passed,
        summary=summary,
        treatment=treatment,
        outcome=outcome,
        controls=controls,
        mediators=mediators,
        findings=findings,
        bad_controls=bad_controls,
        colliders=colliders,
        valid_adjustment_sets=valid_sets,
        controls_satisfy_backdoor=ctrl_satisfies,
        thinking_questions=questions,
        dag=dag,
    )


def build_causal_dag_payload(
    package: Mapping[str, Any],
    edges: Iterable[tuple[str, str]] | None = None,
) -> dict[str, Any]:
    """Build a Studio SVG-ready JSON payload (nodes, directed edges, threat annotations, thinking questions)."""
    report = audit_package_dag(package, edges=edges)
    dag = report.dag
    assert dag is not None

    # Map node -> threat codes
    node_threats: dict[str, list[str]] = {nid: [] for nid in dag.nodes}
    bad_ctrl_nodes: set[str] = set()
    collider_nodes: set[str] = set()
    for f in report.findings:
        for n in f.nodes:
            if n in node_threats and f.code not in node_threats[n]:
                node_threats[n].append(f.code)
        if f.code in {"post_treatment_control", "mechanism_as_control", "outcome_descendant_control"}:
            bad_ctrl_nodes.update(set(f.nodes) - {report.treatment, report.outcome})
        if f.code.startswith("collider_bias"):
            collider_nodes.update(set(f.nodes) - {report.treatment, report.outcome})

    # Assign clean horizontal layers for left-to-right SVG rendering:
    # 0 = confounders / unobserved / pre-treatment controls
    # 1 = treatment
    # 2 = mediators / post-treatment / colliders
    # 3 = outcome / outcome descendants
    layer_buckets: dict[int, list[str]] = {0: [], 1: [], 2: [], 3: []}
    for nid, node in dag.nodes.items():
        if nid == report.treatment:
            layer = 1
        elif nid == report.outcome:
            layer = 3
        elif nid in collider_nodes or nid in bad_ctrl_nodes or node.role == "mediator":
            layer = 2
        elif node.role in {"unobserved", "confounder", "control", "instrument"}:
            layer = 0
        else:
            layer = 2
        layer_buckets[layer].append(nid)

    nodes_payload: list[dict[str, Any]] = []
    for layer, nids in layer_buckets.items():
        for order, nid in enumerate(sorted(nids)):
            node = dag.nodes[nid]
            status = "ok"
            if nid in collider_nodes:
                status = "collider_threat"
            elif nid in bad_ctrl_nodes:
                status = "bad_control"
            elif node_threats.get(nid):
                status = "warning"
            nodes_payload.append(
                {
                    "id": nid,
                    "label": node.label,
                    "role": node.role,
                    "timing": node.timing,
                    "observed": node.observed,
                    "status": status,
                    "x_layer": layer,
                    "y_order": order,
                    "threats": node_threats.get(nid, []),
                }
            )

    edges_payload: list[dict[str, Any]] = []
    for u, v in dag.edges():
        kind = "causal"
        style = "solid"
        threat: str | None = None
        if v in collider_nodes or u in collider_nodes:
            kind = "collider"
            style = "dashed"
            threat = "collider_bias"
        elif u in bad_ctrl_nodes or v in bad_ctrl_nodes:
            kind = "bad_control"
            style = "dashed"
            threat = "bad_control"
        elif u == report.treatment and v in report.mediators:
            kind = "mechanism"
        elif u in report.mediators and v == report.outcome:
            kind = "mechanism"
        elif not dag.nodes[u].observed or not dag.nodes[v].observed:
            kind = "confounding"
            style = "dotted"
        elif v == report.treatment or (u in report.controls and v == report.outcome):
            kind = "confounding"

        edges_payload.append(
            {
                "source": u,
                "target": v,
                "kind": kind,
                "style": style,
                "threat": threat,
            }
        )

    n_errors = sum(1 for f in report.findings if f.severity == "error")
    n_warnings = sum(1 for f in report.findings if f.severity == "warning")

    return {
        "treatment": report.treatment,
        "outcome": report.outcome,
        "nodes": nodes_payload,
        "edges": edges_payload,
        "threat_annotations": [f.to_dict() for f in report.findings],
        "thinking_questions": list(report.thinking_questions),
        "backdoor": {
            "controls_satisfy_backdoor": report.controls_satisfy_backdoor,
            "current_controls": list(report.controls),
            "minimal_adjustment_sets": [list(s) for s in report.valid_adjustment_sets],
        },
        "summary": {
            "passed": report.passed,
            "message": report.summary,
            "n_nodes": len(nodes_payload),
            "n_edges": len(edges_payload),
            "n_errors": n_errors,
            "n_warnings": n_warnings,
        },
    }


class CausalDAGAuditor:
    """High-level object-oriented facade over FinAI's structural Causal DAG engine."""

    def audit(
        self,
        package: Mapping[str, Any],
        edges: Iterable[tuple[str, str]] | None = None,
    ) -> DAGAuditReport:
        """Audit an ``empirical_package`` dict for bad controls, colliders, and backdoor validity."""
        return audit_package_dag(package, edges=edges)

    def build_payload(
        self,
        package: Mapping[str, Any],
        edges: Iterable[tuple[str, str]] | None = None,
    ) -> dict[str, Any]:
        """Build Studio's interactive SVG DAG visualization payload."""
        return build_causal_dag_payload(package, edges=edges)

    @staticmethod
    def is_d_separated(
        dag: CausalDAG,
        x: str,
        y: str,
        z: Iterable[str] = (),
    ) -> bool:
        """Check exact Lauritzen et al. (1990) d-separation on ``dag``."""
        return is_d_separated(dag, x, y, z)

    @staticmethod
    def find_backdoor_sets(
        dag: CausalDAG,
        treatment: str,
        outcome: str,
    ) -> list[tuple[str, ...]]:
        """Enumerate minimal backdoor adjustment sets for ``(treatment, outcome)``."""
        return find_backdoor_adjustment_sets(dag, treatment, outcome)
