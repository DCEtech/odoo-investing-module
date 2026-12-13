# Copyright 2026 Daniel Cejudo Echeverry
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Pure tax computation helpers.

This module has NO dependency on Odoo on purpose: the arithmetic of the
Spanish savings tax ("base del ahorro") can be unit tested in isolation and
reused from scripts. Rates and brackets are NOT hardcoded here; they come
from ``investing.tax.scale`` records so a consultant can update them every
fiscal year without a code release.

Legal references (verify yearly with the ``hacienda-inversiones`` skill):

* IRPF (resident, common territory): progressive savings scale, arts. 66 and
  76 LIRPF. Netting of gains and losses and 25 % cross-offset against
  positive capital income, art. 49 LIRPF. Losses carried forward 4 years.
* IRNR (non resident without permanent establishment): flat rate per
  operation, no netting between gains and losses (art. 24-25 TRLIRNR).
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from dateutil.relativedelta import relativedelta


@dataclass(frozen=True)
class Bracket:
    """One step of a progressive scale.

    :param lower: inclusive lower bound of the bracket, in EUR.
    :param rate: marginal rate in percent (19.0 means 19 %).
    """

    lower: float
    rate: float


@dataclass(frozen=True)
class SavingsTaxResult:
    """Outcome of the savings tax estimation for one fiscal year."""

    net_gain: float  # computable gains - computable losses of the year
    carryforward_used: float  # prior-year losses offset against this year's gains
    rcm_offset_used: float  # year loss offset against 25 % of capital income
    loss_to_carryforward: float  # loss left for the next 4 years
    taxable_base: float  # total savings base (investments + other income)
    tax_total: float  # tax on the whole savings base
    tax_without_investments: float  # tax the other income would pay alone
    tax_attributable: float  # extra tax caused by the investments (can be < 0)
    effective_rate: float  # tax_attributable / net_gain, in percent


def progressive_tax(base: float, brackets: Sequence[Bracket]) -> float:
    """Apply a progressive scale to ``base``.

    >>> scale = [Bracket(0, 19), Bracket(6000, 21)]
    >>> round(progressive_tax(10000, scale), 2)
    1980.0
    """
    if base <= 0:
        return 0.0
    ordered = sorted(brackets, key=lambda b: b.lower)
    if not ordered or ordered[0].lower != 0:
        raise ValueError("A tax scale must start at 0.")
    tax = 0.0
    for index, bracket in enumerate(ordered):
        if base <= bracket.lower:
            break
        upper = ordered[index + 1].lower if index + 1 < len(ordered) else math.inf
        tax += (min(base, upper) - bracket.lower) * bracket.rate / 100.0
    return tax


def compute_resident_savings_tax(
    net_gain: float,
    brackets: Sequence[Bracket],
    other_savings_income: float = 0.0,
    loss_carryforward: float = 0.0,
    cross_offset_pct: float = 25.0,
) -> SavingsTaxResult:
    """Estimate the IRPF savings tax attributable to realized investment results.

    :param net_gain: computable gains minus computable losses of the year
        (losses deferred by the two-month rule must already be excluded).
    :param other_savings_income: positive net capital income of the year
        (dividends, interest). Investments are stacked on top of it, so the
        attributable tax is the *marginal* tax they generate.
    :param loss_carryforward: capital losses pending from the 4 previous years.
    :param cross_offset_pct: share of positive capital income that a net loss
        may offset (25 % since 2018, art. 49 LIRPF).
    """
    other = max(other_savings_income, 0.0)
    carry_available = max(loss_carryforward, 0.0)
    carryforward_used = rcm_offset_used = loss_left = 0.0

    if net_gain > 0:
        carryforward_used = min(carry_available, net_gain)
        gains_after = net_gain - carryforward_used
        other_after = other
    else:
        gains_after = 0.0
        loss = -net_gain
        rcm_offset_used = min(loss, other * cross_offset_pct / 100.0)
        other_after = other - rcm_offset_used
        loss_left = loss - rcm_offset_used

    taxable_base = other_after + gains_after
    tax_total = progressive_tax(taxable_base, brackets)
    tax_alone = progressive_tax(other, brackets)
    attributable = tax_total - tax_alone
    effective = attributable / net_gain * 100.0 if net_gain > 0 else 0.0
    return SavingsTaxResult(
        net_gain=net_gain,
        carryforward_used=carryforward_used,
        rcm_offset_used=rcm_offset_used,
        loss_to_carryforward=loss_left,
        taxable_base=taxable_base,
        tax_total=tax_total,
        tax_without_investments=tax_alone,
        tax_attributable=attributable,
        effective_rate=effective,
    )


def compute_nonresident_tax(gains: Iterable[float], rate: float) -> float:
    """IRNR without permanent establishment: flat rate on each positive gain.

    Losses are ignored because IRNR is computed operation by operation and
    does not allow netting gains with losses.
    """
    return sum(gain for gain in gains if gain > 0) * rate / 100.0


# ----------------------------------------------------------------------
# Losses not computable because of a repurchase (art. 33.5.e/f/g LIRPF)
# ----------------------------------------------------------------------
QTY_EPSILON = 1e-9


@dataclass(frozen=True)
class Operation:
    """One buy or sell of a single asset, as needed by :func:`repurchase_adjustments`.

    :param key: identifier returned in the result (history record id).
    :param price: price per unit; ``fee`` is the total fee of the operation.
    """

    key: int
    when: datetime
    kind: Literal["buy", "sell"]
    shares: float
    price: float
    fee: float = 0.0


@dataclass(frozen=True)
class RepurchaseWindow:
    """Repurchase window of an asset. ``before=None``: only later buys count."""

    before: relativedelta | None
    after: relativedelta


@dataclass(frozen=True)
class SaleAdjustment:
    """Effect of the repurchase rules on one sale (amounts are positive).

    :param gain: result of the sale replayed with FIFO (negative = loss).
    :param deferred: part of the loss of this sale that cannot be computed yet.
    :param released: earlier deferred losses that this sale lets you compute.
    """

    gain: float
    deferred: float = 0.0
    released: float = 0.0

    @property
    def computable(self) -> float:
        return self.gain + self.deferred - self.released


@dataclass
class _Lot:
    key: int
    when: datetime
    shares: float
    remaining: float
    unit_cost: float
    repurchase: float = 0.0  # units of this lot counted as repurchase of a loss


# Complex on purpose: the rule is replayed step by step as verified (DGT V0913-08).
def repurchase_adjustments(  # noqa: C901
    operations: Iterable[Operation], window: RepurchaseWindow | None
) -> dict[int, SaleAdjustment]:
    """Replay FIFO for ONE asset and apply the repurchase rules to every sale.

    Follows DGT V0913-08 (and V0183-23, V3282-18):

    * A loss is not computable for the units repurchased: buys in the window
      **before** the sale count only if units remain after it, and at most as
      many as remain (not when the window holds a single buy and nothing was
      held when it started); buys in the window **after** always count.
    * A buy (or part of it) counts as repurchase for one sale only.
    * The deferred loss is the one of the units sold **last** (FIFO: what you
      compute now is the loss of the units acquired first).
    * The deferred loss is released when the repurchased units are sold in a
      definitive sale, i.e. minus the units that sale itself repurchases;
      the oldest deferred units are released first.

    :param window: ``None`` disables the rules (gains/losses computed as is).
    :return: ``{sale key: SaleAdjustment}`` for every sale.
    """
    ordered = sorted(operations, key=lambda op: (op.when, op.kind != "buy", op.key))
    buys = [op for op in ordered if op.kind == "buy"]
    used = {op.key: 0.0 for op in buys}  # units of each buy already used as repurchase
    future_marks: dict[int, float] = {}  # repurchase units for lots not created yet
    lots: list[_Lot] = []
    pending: list[
        list[float]
    ] = []  # deferred units, oldest first: [units, result per unit]
    result: dict[int, SaleAdjustment] = {}

    def held_before(moment: datetime) -> float:
        total = 0.0
        for op in ordered:
            if op.when >= moment:
                break
            total += op.shares if op.kind == "buy" else -op.shares
        return total

    def repurchased_units(sale: Operation) -> float:
        """Units of ``sale`` repurchased in the window; marks the buys used."""
        limit = sale.shares
        found = 0.0
        if window.before is not None:
            start = sale.when - window.before
            prior = [b for b in buys if start <= b.when <= sale.when]
            remaining = sum(lot.remaining for lot in lots)
            single_from_zero = len(prior) == 1 and held_before(start) <= QTY_EPSILON
            if remaining > QTY_EPSILON and not single_from_zero:
                # The repurchased units are the ones still held (DGT: the rest
                # of those buys are the units sold), newest buys first.
                by_key = {lot.key: lot for lot in lots}
                for buy in sorted(prior, key=lambda b: (b.when, b.key), reverse=True):
                    lot = by_key.get(buy.key)
                    if not lot:
                        continue
                    qty = min(
                        buy.shares - used[buy.key],
                        lot.remaining - lot.repurchase,
                        min(limit, remaining) - found,
                    )
                    if qty > QTY_EPSILON:
                        used[buy.key] += qty
                        lot.repurchase += qty
                        found += qty
        for buy in buys:
            if limit - found <= QTY_EPSILON:
                break
            if sale.when < buy.when <= sale.when + window.after:
                qty = min(buy.shares - used[buy.key], limit - found)
                if qty > QTY_EPSILON:
                    used[buy.key] += qty
                    future_marks[buy.key] = future_marks.get(buy.key, 0.0) + qty
                    found += qty
        return found

    for op in ordered:
        if op.kind == "buy":
            unit_cost = op.price + (op.fee / op.shares if op.shares else 0.0)
            lots.append(
                _Lot(
                    op.key,
                    op.when,
                    op.shares,
                    op.shares,
                    unit_cost,
                    future_marks.pop(op.key, 0.0),
                )
            )
            continue

        # FIFO: consume the oldest lots first (art. 37.2 LIRPF).
        unit_proceeds = op.price - (op.fee / op.shares if op.shares else 0.0)
        slices: list[
            tuple[float, float]
        ] = []  # (units, result per unit), acquisition order
        repurchase_sold = 0.0
        left = op.shares
        for lot in lots:
            if left <= QTY_EPSILON:
                break
            take = min(lot.remaining, left)
            if take <= QTY_EPSILON:
                continue
            marked = min(lot.repurchase, take)
            lot.repurchase -= marked
            repurchase_sold += marked
            lot.remaining -= take
            left -= take
            slices.append((take, unit_proceeds - lot.unit_cost))
        lots = [lot for lot in lots if lot.remaining > QTY_EPSILON]
        gain = sum(units * per_unit for units, per_unit in slices)

        if window is None:
            result[op.key] = SaleAdjustment(gain)
            continue

        releases = repurchase_sold > QTY_EPSILON and pending
        repurchased = repurchased_units(op) if (gain < 0 or releases) else 0.0

        released = 0.0
        if releases:
            free = max(0.0, repurchase_sold - repurchased)
            while free > QTY_EPSILON and pending:
                units, per_unit = pending[0]
                take = min(units, free)
                released -= take * per_unit
                free -= take
                if units - take > QTY_EPSILON:
                    pending[0][0] = units - take
                else:
                    pending.pop(0)

        deferred = 0.0
        if gain < 0 and repurchased > QTY_EPSILON:
            rest = repurchased
            last_units: list[list[float]] = []
            for units, per_unit in reversed(slices):
                if rest <= QTY_EPSILON:
                    break
                take = min(units, rest)
                rest -= take
                if per_unit < 0:
                    last_units.append([take, per_unit])
            last_units.reverse()  # keep acquisition order: oldest released first
            deferred = min(-sum(u * p for u, p in last_units), -gain)
            pending.extend(last_units)

        result[op.key] = SaleAdjustment(gain, deferred, released)
    return result
