"""
A small, *safe* axiom DSL.

Axioms for other crafts (knitting, weaving, tatting, …) can be declared as data
instead of Python, using a restricted expression language evaluated by a whitelist
AST interpreter. There is no ``eval``/``exec`` and no access to dunder or
callable attributes, so untrusted axiom text cannot escape the sandbox.

Two shapes are supported:

* ``forall: "step"`` -- the ``where`` guard (optional) and ``assert`` expression
  are evaluated for every construction step; the engine quantifies over steps.
* ``forall: "trace"`` -- the ``assert`` expression is evaluated once over the
  whole pattern (aggregates such as ``trace.final_count`` are available).

Example (knitting cast-on axiom)::

    {
      "id": "AX.KNIT.FOUNDATION",
      "title": "First row casts on",
      "description": "The first step must create stitches from nothing.",
      "severity": "error",
      "forall": "step",
      "where": "step.index == 0",
      "assert": "step.prev is None and step.produced > 0"
    }
"""

from __future__ import annotations

import ast
import operator
from dataclasses import dataclass, field
from typing import Any
from collections.abc import Callable

from .types import (
    AxiomResult,
    AxiomSeverity,
    AxiomStatus,
    PatternTrace,
    TraceStep,
)


class DslSecurityError(ValueError):
    """Raised when a DSL expression uses a disallowed construct."""


_ALLOWED_FUNCS: dict[str, Callable[..., Any]] = {
    "min": min,
    "max": max,
    "sum": sum,
    "len": len,
    "abs": abs,
    "round": round,
    "float": float,
    "int": int,
    "bool": bool,
    "all": all,
    "any": any,
}

_BINOPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}

_UNARYOPS = {
    ast.Not: operator.not_,
    ast.USub: operator.neg,
}

_COMPAREOPS = {
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
    ast.Is: operator.is_,
    ast.IsNot: operator.is_not,
    ast.In: lambda a, b: a in b,
    ast.NotIn: lambda a, b: a not in b,
}

# AST node types that are permitted in DSL expressions. Anything else is rejected.
_ALLOWED_NODES = (
    ast.Expression,
    ast.Constant,
    ast.Name,
    ast.Load,
    ast.Store,
    ast.BinOp,
    ast.UnaryOp,
    # Binary operators.
    ast.Add,
    ast.Sub,
    ast.Mult,
    ast.Div,
    ast.FloorDiv,
    ast.Mod,
    ast.Pow,
    # Unary operators.
    ast.USub,
    ast.UAdd,
    ast.Not,
    ast.Invert,
    # Boolean operators.
    ast.BoolOp,
    ast.And,
    ast.Or,
    # Comparison operators.
    ast.Compare,
    ast.Eq,
    ast.NotEq,
    ast.Lt,
    ast.LtE,
    ast.Gt,
    ast.GtE,
    ast.Is,
    ast.IsNot,
    ast.In,
    ast.NotIn,
    ast.Call,
    ast.List,
    ast.Tuple,
    ast.Set,
    ast.Subscript,
    ast.Attribute,
    ast.IfExp,
    ast.GeneratorExp,
    ast.ListComp,
    ast.SetComp,
    ast.comprehension,
    ast.Index,  # present on older Python ASTs
)


def _check_ast(tree: ast.AST) -> None:
    for node in ast.walk(tree):
        if not isinstance(node, _ALLOWED_NODES):
            raise DslSecurityError(
                f"disallowed expression element: {type(node).__name__}"
            )
        if isinstance(node, ast.Attribute) and node.attr.startswith("_"):
            raise DslSecurityError(f"attribute access denied: .{node.attr}")
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name):
                raise DslSecurityError("only direct function calls are allowed")
            if node.func.id not in _ALLOWED_FUNCS:
                raise DslSecurityError(f"call to '{node.func.id}' is not allowed")


def _eval(node: ast.AST, env: dict[str, Any]) -> Any:
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        if node.id not in env:
            raise DslSecurityError(f"unknown name '{node.id}'")
        return env[node.id]
    if isinstance(node, ast.BoolOp):
        vals = [_eval(v, env) for v in node.values]
        if isinstance(node.op, ast.And):
            result = True
            for v in vals:
                result = result and v
            return result
        result = False
        for v in vals:
            result = result or v
        return result
    if isinstance(node, ast.UnaryOp):
        return _UNARYOPS[type(node.op)](_eval(node.operand, env))
    if isinstance(node, ast.BinOp):
        return _BINOPS[type(node.op)](_eval(node.left, env), _eval(node.right, env))
    if isinstance(node, ast.Compare):
        left = _eval(node.left, env)
        for op, comparator in zip(node.ops, node.comparators, strict=True):
            right = _eval(comparator, env)
            if not _COMPAREOPS[type(op)](left, right):
                return False
            left = right
        return True
    if isinstance(node, ast.IfExp):
        return _eval(node.body, env) if _eval(node.test, env) else _eval(node.orelse, env)
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        return type(node)(_eval(e, env) for e in node.elts)
    if isinstance(node, ast.Subscript):
        value = _eval(node.value, env)
        key = _eval(node.slice, env) if hasattr(node, "slice") else _eval(node.idx, env)
        return value[key]
    if isinstance(node, ast.Attribute):
        return getattr(_eval(node.value, env), node.attr)
    if isinstance(node, ast.Call):
        func = _ALLOWED_FUNCS[node.func.id]
        if node.func.id in ("all", "any") and len(node.args) == 1 and isinstance(
            node.args[0], (ast.GeneratorExp, ast.ListComp, ast.SetComp)
        ):
            gen = node.args[0]
            collected = _eval_comprehension(gen, env)
            return func(collected)
        args = [_eval(a, env) for a in node.args]
        kwargs = {kw.arg: _eval(kw.value, env) for kw in node.keywords if kw.arg}
        return func(*args, **kwargs)
    if isinstance(node, (ast.GeneratorExp, ast.ListComp, ast.SetComp)):
        return _eval_comprehension(node, env)
    raise DslSecurityError(f"cannot evaluate node: {type(node).__name__}")


def _eval_comprehension(node: ast.AST, env: dict[str, Any]) -> list[Any]:
    comp = node.generators[0]
    target_name = comp.target.id  # type: ignore[attr-defined]
    iterable = _eval(comp.iter, env)
    out: list[Any] = []
    for item in iterable:
        env[target_name] = item
        if all(_eval(iff, env) for iff in comp.ifs):
            out.append(_eval(node.elt, env))
    return out


def safe_eval(expression: str, env: dict[str, Any]) -> Any:
    tree = ast.parse(expression, mode="eval")
    _check_ast(tree)
    return _eval(tree.body, env)


class TraceView:
    """Read-only aggregate view of a trace for trace-level DSL axioms."""

    def __init__(self, trace: PatternTrace) -> None:
        self._t = trace

    @property
    def craft(self) -> str:
        return self._t.craft

    @property
    def num_pieces(self) -> int:
        return len(self._t.pieces)

    @property
    def num_steps(self) -> int:
        return self._t.num_steps

    @property
    def min_count(self) -> int:
        return self._t.min_count()

    @property
    def max_count(self) -> int:
        return self._t.max_count()

    @property
    def final_count(self) -> int:
        return self._t.final_count()

    @property
    def foundation_count(self) -> int:
        return self._t.foundation_count()

    @property
    def total_increases(self) -> int:
        return self._t.total_increases()

    @property
    def total_decreases(self) -> int:
        return self._t.total_decreases()

    @property
    def steps(self) -> list[TraceStep]:
        return self._t.all_steps

    @property
    def pieces(self) -> list:
        return self._t.pieces


@dataclass
class DslAxiom:
    """An axiom declared in the safe DSL rather than in Python."""

    id: str
    title: str
    description: str
    severity: AxiomSeverity
    forall: str  # "step" | "trace"
    assert_expr: str
    where: str | None = None
    _assert_ast: ast.Expression | None = field(default=None, repr=False)
    _where_ast: ast.Expression | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        self._assert_ast = ast.parse(self.assert_expr, mode="eval")  # noqa: S307
        _check_ast(self._assert_ast)
        if self.where:
            self._where_ast = ast.parse(self.where, mode="eval")  # noqa: S307
            _check_ast(self._where_ast)

    def check(self, trace: PatternTrace) -> list[AxiomResult]:
        if self.forall == "trace":
            return self._check_trace(trace)
        return self._check_steps(trace)

    def _check_trace(self, trace: PatternTrace) -> list[AxiomResult]:
        try:
            ok = bool(safe_eval(self.assert_expr, {"trace": TraceView(trace)}))
        except DslSecurityError as exc:
            return [
                AxiomResult(
                    self.id, self.title, self.severity.value,
                    AxiomStatus.INCONCLUSIVE.value, self.description,
                    [f"DSL error: {exc}"],
                )
            ]
        status = AxiomStatus.PROVED.value if ok else AxiomStatus.FAILED.value
        detail = (
            f"trace-level assertion held: {self.assert_expr}"
            if ok
            else f"trace-level assertion failed: {self.assert_expr}"
        )
        return [
            AxiomResult(
                self.id, self.title, self.severity.value, status,
                self.description, [detail],
            )
        ]

    def _check_steps(self, trace: PatternTrace) -> list[AxiomResult]:
        failures: list[str] = []
        proofs: list[str] = []
        for piece in trace.pieces:
            for step in piece.steps:
                try:
                    if self._where_ast is not None and not bool(
                        safe_eval(self.where, {"step": step})  # type: ignore[arg-type]
                    ):
                        continue
                    ok = bool(safe_eval(self.assert_expr, {"step": step}))
                except DslSecurityError as exc:
                    return [
                        AxiomResult(
                            self.id, self.title, self.severity.value,
                            AxiomStatus.INCONCLUSIVE.value, self.description,
                            [f"DSL error at {step.label}: {exc}"],
                        )
                    ]
                except Exception as exc:  # divide-by-None, comparison with None, …
                    failures.append(f"{step.label}: {self.assert_expr} -> {exc}")
                    continue
                if ok:
                    proofs.append(f"{step.label}: {self.assert_expr} -> true")
                else:
                    failures.append(f"{step.label}: {self.assert_expr} -> false")
        if failures:
            return [
                AxiomResult(
                    self.id, self.title, self.severity.value,
                    AxiomStatus.FAILED.value, self.description, failures,
                )
            ]
        return [
            AxiomResult(
                self.id, self.title, self.severity.value,
                AxiomStatus.PROVED.value, self.description,
                (proofs[:6] + ([f"... and {len(proofs) - 6} more steps"] if len(proofs) > 6 else [])),
            )
        ]


def load_axiom_set_dict(specs: list[dict]) -> list[DslAxiom]:
    """Build :class:`DslAxiom` objects from a list of dict specifications."""
    out: list[DslAxiom] = []
    for spec in specs:
        out.append(
            DslAxiom(
                id=spec["id"],
                title=spec.get("title", spec["id"]),
                description=spec.get("description", ""),
                severity=AxiomSeverity(spec.get("severity", "error")),
                forall=spec.get("forall", "step"),
                assert_expr=spec["assert"],
                where=spec.get("where"),
            )
        )
    return out
