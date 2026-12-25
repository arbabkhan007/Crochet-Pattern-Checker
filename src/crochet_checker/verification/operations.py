"""Authoritative stitch-operation semantics registry.

This is the SINGLE authoritative definition of how each supported crochet
operation affects stitch counts. The canonical engine, the independent
reference verifier, the axiom checks, and the fixtures all ultimately rely on
the semantics documented here. There is no legacy fallback: an operation not in
this registry is UNSUPPORTED and must never silently pass validation.

Semantics are defined precisely (consume / produce / net) so they can be treated
as mathematical axioms rather than assumptions (spec A1-A4, A9).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class OpClass(str, Enum):
    STITCH = "stitch"          # ordinary 1->1 stitch
    INCREASE = "increase"      # net +1
    DECREASE = "decrease"      # net -1
    POST = "post"              # front/back post; 1->1
    CHAIN = "chain"            # foundation/standing/turning chain
    SLIP = "slip"              # join; 1->1
    MAGIC_RING = "magic_ring"  # round initializer producing N
    SKIP = "skip"              # pass over N stitches of prior round
    MULTI_INTO = "multi_into"  # K stitches worked into 1 source stitch
    MULTI_ACROSS = "multi_across"  # K stitches worked across M source stitches
    COLOR = "color"            # color change; 1->1 attribute
    ASSERT_REMAIN = "assert_remain"  # declarative remaining-stitch assertion
    STRUCTURAL = "structural"  # repeat / group; expanded by parser


@dataclass
class OperationSpec:
    name: str
    op_class: OpClass
    consume: int
    produce: int
    net: int
    valid_contexts: list[str] = field(default_factory=lambda: ["round", "row", "spiral", "short_row"])
    supported_notation: list[str] = field(default_factory=list)
    unsupported_contexts: list[str] = field(default_factory=list)
    error_conditions: list[str] = field(default_factory=list)
    description: str = ""

    def is_leaf(self) -> bool:
        return self.op_class != OpClass.STRUCTURAL


# --- Authoritative registry -------------------------------------------------

_REGISTRY: dict[str, OperationSpec] = {}
_ALIASES: dict[str, str] = {}


def _register(spec: OperationSpec, *aliases: str) -> None:
    _REGISTRY[spec.name] = spec
    for a in aliases:
        _ALIASES[a] = spec.name


_register(
    OperationSpec(
        "sc", OpClass.STITCH, consume=1, produce=1, net=0,
        supported_notation=["sc", "single crochet", "single crochet (xN)"],
        description="Single crochet: one stitch worked into one stitch.",
    ),
    "single crochet", "single-crochet",
)
_register(
    OperationSpec(
        "hdc", OpClass.STITCH, consume=1, produce=1, net=0,
        supported_notation=["hdc", "half double crochet"],
        description="Half double crochet: one stitch into one stitch.",
    ),
    "half double crochet",
)
_register(
    OperationSpec(
        "dc", OpClass.STITCH, consume=1, produce=1, net=0,
        supported_notation=["dc", "double crochet"],
        description="Double crochet: one stitch into one stitch.",
    ),
    "double crochet",
)
_register(
    OperationSpec(
        "tr", OpClass.STITCH, consume=1, produce=1, net=0,
        supported_notation=["tr", "treble crochet", "triple crochet"],
        description="Treble crochet: one stitch into one stitch.",
    ),
    "treble crochet", "triple crochet",
)
_register(
    OperationSpec(
        "inc", OpClass.INCREASE, consume=1, produce=2, net=+1,
        supported_notation=["inc", "increase", "2 sc in next st", "sc inc"],
        description="Increase: one source stitch consumed, two produced (net +1).",
    ),
    "increase", "2sc in next st", "scinc",
)
_register(
    OperationSpec(
        "dec", OpClass.DECREASE, consume=2, produce=1, net=-1,
        supported_notation=["dec", "decrease", "sc2tog", "2tog"],
        description="Decrease: two source stitches consumed, one produced (net -1).",
    ),
    "decrease", "sc2tog", "2tog", "dc2tog", "hdc2tog",
)
_register(
    OperationSpec(
        "invdec", OpClass.DECREASE, consume=2, produce=1, net=-1,
        supported_notation=["invdec", "invisible decrease", "invis dec"],
        description="Invisible decrease: two source stitches consumed, one produced (net -1).",
        unsupported_contexts=["when invisibility is required but stitch count must stay identical"],
    ),
    "invisible decrease", "invisdec",
)
_register(
    OperationSpec(
        "fpdc", OpClass.POST, consume=1, produce=1, net=0,
        supported_notation=["fpdc", "front post double crochet", "fp tr"],
        description="Front-post stitch: worked around a post of a prior round; one stitch in current round.",
    ),
    "front post double crochet", "fp tr",
)
_register(
    OperationSpec(
        "bpdc", OpClass.POST, consume=1, produce=1, net=0,
        supported_notation=["bpdc", "back post double crochet", "bp tr"],
        description="Back-post stitch: worked around a post of a prior round; one stitch in current round.",
    ),
    "back post double crochet", "bp tr",
)
_register(
    OperationSpec(
        "ch", OpClass.CHAIN, consume=0, produce=1, net=+1,
        supported_notation=["ch", "chain", "turning chain", "tch"],
        description="Chain stitch: a new stitch produced (foundation/standing/turning).",
    ),
    "chain", "turning chain", "tch",
)
_register(
    OperationSpec(
        "sl", OpClass.SLIP, consume=1, produce=1, net=0,
        supported_notation=["sl", "sl st", "slip stitch", "join"],
        description="Slip stitch: joins / closes; one stitch position consumed, one join produced.",
    ),
    "sl st", "slip stitch", "join",
)
_register(
    OperationSpec(
        "mr", OpClass.MAGIC_RING, consume=0, produce=0, net=0,
        valid_contexts=["round_start"],
        supported_notation=["mr N", "magic ring N", "magic circle N"],
        unsupported_contexts=["mid-round", "row"],
        error_conditions=["if N < 1", "if used other than as the first step of round 1"],
        description="Magic ring: round initializer. Produces the declared N foundation stitches; "
                    "the actual produced count is supplied as an argument, not inferred.",
    ),
    "magic ring", "magic circle",
)
_register(
    OperationSpec(
        "skip", OpClass.SKIP, consume=1, produce=0, net=-1,
        supported_notation=["skip N", "sk N", "skip next N sts"],
        error_conditions=["if N < 1 (must skip a positive number of stitches)"],
        description="Skip: pass over N stitches of the prior round without working them. "
                    "Reports ACTUAL skipped stitches, not merely requested ones.",
    ),
    "sk",
)
_register(
    OperationSpec(
        "multi_into", OpClass.MULTI_INTO, consume=1, produce=1, net=0,
        supported_notation=["K sts in one stitch", "bobble", "popcorn", "cluster in one st"],
        error_conditions=["if produced count K < 1"],
        description="Multiple stitches worked into ONE source stitch (e.g. 3dc in next st, bobble). "
                    "Consumes 1 source stitch, produces K. Net = K-1. The K value is supplied as an argument.",
    ),
    "bobble", "popcorn", "cluster",
)
_register(
    OperationSpec(
        "multi_across", OpClass.MULTI_ACROSS, consume=1, produce=1, net=0,
        supported_notation=["K sts across M sts", "shell over M sts", "V-stitch over M sts"],
        error_conditions=["if consumed M < 1", "if produced K < 1"],
        description="Multiple stitches worked across MULTIPLE source stitches (e.g. shell of (dc,ch,dc) "
                    "over 3 sts). Consumes M source stitches, produces K. Both M and K supplied as arguments.",
    ),
    "shell", "v-stitch",
)
_register(
    OperationSpec(
        "cc", OpClass.COLOR, consume=1, produce=1, net=0,
        supported_notation=["cc", "color change", "change to", "mc"],
        description="Color change: the worked stitch carries a new color; count unchanged (1->1).",
    ),
    "color change", "change to", "mc",
)
_register(
    OperationSpec(
        "rem", OpClass.ASSERT_REMAIN, consume=0, produce=0, net=0,
        supported_notation=["rem N", "remaining N", "N sts remain"],
        description="Declarative remaining-stitch assertion: at this point the available working "
                    "count MUST equal N (Axiom A5 / A6). No stitches are consumed or produced.",
    ),
    "remaining", "sts remain",
)
_register(
    OperationSpec(
        "rep", OpClass.STRUCTURAL, consume=0, produce=0, net=0,
        supported_notation=["*N", "( ... ) * N", "[ ... ] * N"],
        description="Repeat: structural wrapper expanded by the parser (Axiom A4).",
    ),
    "repeat",
)
_register(
    OperationSpec(
        "group", OpClass.STRUCTURAL, consume=0, produce=0, net=0,
        supported_notation=["( ... )", "[ ... ]", "{ ... }"],
        description="Parenthesized / bracketed / braced group: structural wrapper expanded by the parser.",
    ),
)


def normalize_name(name: str) -> Optional[str]:
    key = name.strip().lower()
    if key in _REGISTRY:
        return key
    if key in _ALIASES:
        return _ALIASES[key]
    return None


def get_operation(name: str) -> Optional[OperationSpec]:
    norm = normalize_name(name)
    return _REGISTRY[norm] if norm else None


def is_supported(name: str) -> bool:
    return normalize_name(name) is not None


def list_supported() -> list[str]:
    return sorted(_REGISTRY.keys())


def registry_snapshot() -> dict[str, dict]:
    return {
        name: {
            "name": spec.name,
            "op_class": spec.op_class.value,
            "consume": spec.consume,
            "produce": spec.produce,
            "net": spec.net,
            "valid_contexts": spec.valid_contexts,
            "supported_notation": spec.supported_notation,
            "unsupported_contexts": spec.unsupported_contexts,
            "error_conditions": spec.error_conditions,
            "description": spec.description,
        }
        for name, spec in _REGISTRY.items()
    }
