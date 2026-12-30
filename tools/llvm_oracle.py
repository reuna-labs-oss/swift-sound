"""Scalar integer semantics for the differential tests. Deliberately independent of soundlib.

See https://releases.llvm.org/21.1.0/docs/LangRef.html (binary operations, bitwise
operations and saturating arithmetic). Operands and defined results are unsigned
bit patterns. None denotes poison, never a numerical answer from the machine.
"""

import itertools
import operator
import random

OPERATIONS = (
    *(f"{op} {flag}" for op in ("add", "sub", "mul", "shl") for flag in ("nsw", "nuw", "nuw nsw")),
    "shl",
    "lshr",
    "lshr exact",
    "ashr",
    "ashr exact",
    "sadd.sat",
    "uadd.sat",
    "ssub.sat",
    "usub.sat",
)
ARITHMETIC = {"add": operator.add, "sub": operator.sub, "mul": operator.mul, "shl": operator.lshift}


def result(operation, width, a, b):
    modulus = 1 << width
    half = modulus // 2

    def signed(x):
        return x if x < half else x - modulus

    op, *flags = operation.split()
    if op.endswith(".sat"):
        f = ARITHMETIC[op[1:4]]
        if op[0] == "s":
            value = f(signed(a), signed(b))
            return min(half - 1, max(-half, value)) % modulus
        return min(modulus - 1, max(0, f(a, b)))

    if op in ("shl", "lshr", "ashr") and b >= width:
        return None
    if op in ("lshr", "ashr"):
        # Arithmetic right shift rounds toward negative infinity.
        quotient, remainder = divmod(signed(a) if op == "ashr" else a, 2**b)
        return None if "exact" in flags and remainder else quotient % modulus

    f = ARITHMETIC[op]
    value = f(a, b)
    if "nuw" in flags and not 0 <= value < modulus:
        return None
    if "nsw" in flags and not -half <= f(signed(a), b if op == "shl" else signed(b)) < half:
        return None
    return value % modulus


def operands(width):
    if width <= 8:
        return list(itertools.product(range(1 << width), repeat=2))
    mask = (1 << width) - 1
    edges = {width - 1, width, width + 1, mask, mask - 1}
    for i in (0, 1, width // 2, width - 1):
        edges.update([(1 << i) - 1, 1 << i, (1 << i) + 1])
    pairs = set(itertools.product(edges, repeat=2))
    rng = random.Random(width)  # noqa: S311 - fixed, reproducible test data
    for _ in range(256):
        a = rng.getrandbits(width)
        pairs.add((a, rng.getrandbits(width)))
        # Uniform full-width shift counts would almost always be poison.
        pairs.add((a, rng.randrange(width)))
    return sorted(pairs)


def defined_cases():
    """(function, first input, second input, expected answer) for defined.ll."""
    for i in range(1, 17):
        yield "offset", i, 0, 4 * (i - 1)
    for byte, lane in itertools.product(range(256), range(4)):
        yield "broadcast", byte, lane, byte
    for b in (0, 1):
        yield "bit", b, 0, b
    for x in (0, 1, 2**63, 2**64 - 1):
        yield "ignored", 0, x, x
