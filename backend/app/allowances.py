"""Allowed minutes, worked out from a saved version's basic minutes and its settings (SPEC AC4).

This is the one place that works them out: the page's table and math view read them from here, and so will any
export. The sequence file has no field for allowed minutes, so none is ever stored. ALB-SAM keeps a byte-identical
copy of this file, checked against format/CHECKSUMS.sha256, so a step gives the same allowed minutes in both apps;
it imports nothing but the standard library.

The allowance is add-on (the owner's decision of Dec 25, SPEC › Expectations):

    allowance factor = 1 + (personal and fatigue % / 100) + (machine delay % / 100)   on a machine step
    allowance factor = 1 + (personal and fatigue % / 100)                             on any other step
    allowed minutes  = basic minutes × allowance factor

The arithmetic is decimal and exact: nothing is rounded, and a step that would need rounding raises instead of
showing a figure that is not the product. So 0.5 basic minutes on a machine step at 15% and 5% gives exactly 0.6.
The same rule works basic minutes back from allowed minutes (a starter step's SMV, which holds its allowances):
basic minutes = allowed minutes ÷ allowance factor, exact as a fraction, which the caller rounds by its own rule.
Each figure goes out as decimal text with every digit of the exact value, no trailing zeros and never an exponent.
Machine run time (unattended machine minutes) is passed through beside basic minutes and is not part of the
formula: the SPEC gives no rule for it here. A step whose time basis is per bundle keeps its minutes per bundle and
is left out of the per-piece total; spreading them over the pieces of a bundle is ALB-SAM's job.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from decimal import Decimal, Inexact, Rounded, localcontext
from fractions import Fraction
from typing import Any

# Enough digits for any two numbers the format allows (finite floats, written in at most 17 significant digits, the
# smallest near 1e-324), multiplied and summed over 10,000 steps, so no result is ever rounded.
_DIGITS = 2000


class NoRule(ValueError):
    """The settings name an allowance form this rule does not cover: no figure is given for it."""


@contextmanager
def exact_arithmetic() -> Iterator[None]:
    """Decimal arithmetic that never rounds: a result that would need rounding raises instead."""
    with localcontext() as context:
        context.prec = _DIGITS
        context.traps[Inexact] = True
        context.traps[Rounded] = True
        yield


def exact(number: int | float) -> Decimal:
    """A number from the file as the decimal it was written as."""
    # A float's repr is the shortest text that reads back as the same number: the number as the file wrote it.
    return Decimal(repr(number)) if isinstance(number, float) else Decimal(number)


def text(number: Decimal) -> str:
    """The exact value as plain decimal text: every digit, no trailing zeros, never an exponent ("0.0000001175")."""
    shown = format(number, "f")
    if "." in shown:
        shown = shown.rstrip("0").rstrip(".")
    return "0" if shown == "-0" else shown


def machine_delay_applies(operation: dict[str, Any]) -> bool:
    """Machine delay counts on a machine step only."""
    return operation["kind"] == "machine_held"


def allowance_factor(operation: dict[str, Any], settings: dict[str, Any]) -> Decimal:
    """One step's allowance factor: 1 + personal and fatigue, + machine delay on a machine step; exact."""
    if settings.get("allowance_form") != "add-on":
        raise NoRule(f"no rule applies to the allowance form {settings.get('allowance_form')!r}")
    with exact_arithmetic():
        factor = 1 + exact(settings["personal_fatigue_percent"]) / 100
        if machine_delay_applies(operation):
            factor += exact(settings["machine_delay_percent"]) / 100
    return factor


def allowed_minutes(operation: dict[str, Any], settings: dict[str, Any]) -> Decimal:
    """One step's allowed minutes: basic minutes × allowance factor, exact."""
    factor = allowance_factor(operation, settings)
    with exact_arithmetic():
        return exact(operation["basic_time_min"]) * factor


def basic_from_allowed(allowed: int | float, operation: dict[str, Any], settings: dict[str, Any]) -> Fraction:
    """One step's basic minutes worked back from its allowed minutes: allowed minutes ÷ allowance factor, exact. The
    quotient need not have a decimal that ends, so it is a fraction, never rounded here."""
    return Fraction(exact(allowed)) / Fraction(allowance_factor(operation, settings))


def minutes(data: dict[str, Any]) -> dict[str, Any]:
    """Basic and allowed minutes for every step of a sequence file that passed the reader, and the per-piece total."""
    settings = data["settings"]
    with exact_arithmetic():
        personal_fatigue = exact(settings["personal_fatigue_percent"]) / 100
        machine_delay = exact(settings["machine_delay_percent"]) / 100
        steps = []
        per_piece: list[tuple[str, Decimal, Decimal]] = []
        for op in data["operations"]:
            basic = exact(op["basic_time_min"])
            allowed = allowed_minutes(op, settings)
            run = op.get("machine_run_min")
            steps.append({
                "op_id": op["op_id"],
                "kind": op["kind"],
                "time_basis": op["time_basis"],
                "basic_min": text(basic),
                "machine_run_min": None if run is None else text(exact(run)),
                "machine_delay_applies": machine_delay_applies(op),
                "allowance_factor": text(allowance_factor(op, settings)),
                "allowed_min": text(allowed),
            })
            if op["time_basis"] == "per_piece":
                per_piece.append((op["op_id"], basic, allowed))
        total = None
        if per_piece:
            total = {
                "op_ids": [op_id for op_id, _, _ in per_piece],
                "basic_min": text(sum((basic for _, basic, _ in per_piece), Decimal(0))),
                "allowed_min": text(sum((allowed for _, _, allowed in per_piece), Decimal(0))),
            }
    return {
        "allowance_form": settings["allowance_form"],
        "personal_fatigue_percent": text(exact(settings["personal_fatigue_percent"])),
        "machine_delay_percent": text(exact(settings["machine_delay_percent"])),
        "personal_fatigue_decimal": text(personal_fatigue),
        "machine_delay_decimal": text(machine_delay),
        "steps": steps,
        "per_piece_total": total,
    }
