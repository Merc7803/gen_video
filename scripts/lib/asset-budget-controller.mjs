export class AssetBudgetController {
  constructor(limitUsd = 0, {safetyMargin = 0.2} = {}) {
    if (!Number.isFinite(limitUsd) || limitUsd < 0) {
      throw new Error("asset generation budget must be a non-negative number");
    }
    if (!Number.isFinite(safetyMargin) || safetyMargin < 0) {
      throw new Error("asset budget safety margin must be a non-negative number");
    }
    this.limitUsd = limitUsd;
    this.safetyMargin = safetyMargin;
    this.spentUsd = 0;
    this.reservedUsd = 0;
  }

  reserve(estimatedCostUsd = 0) {
    const estimatedAmount = Number(estimatedCostUsd) || 0;
    if (estimatedAmount < 0) throw new Error("estimated asset cost must be non-negative");
    const amount = estimatedAmount > 0 ? estimatedAmount * (1 + this.safetyMargin) : 0;
    if (
      amount > 0
      && this.limitUsd > 0
      && this.spentUsd + this.reservedUsd + amount > this.limitUsd + Number.EPSILON
    ) {
      return null;
    }
    this.reservedUsd += amount;
    return {amount, active: true};
  }

  commit(reservation, actualCostUsd = reservation?.amount || 0) {
    if (!reservation?.active) return;
    reservation.active = false;
    this.reservedUsd -= reservation.amount;
    this.spentUsd += Math.max(0, Number(actualCostUsd) || 0);
  }

  release(reservation) {
    if (!reservation?.active) return;
    reservation.active = false;
    this.reservedUsd -= reservation.amount;
  }
}
