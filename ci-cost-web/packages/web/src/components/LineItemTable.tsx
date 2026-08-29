import type { ExcludedLineItem, LineItem } from "../api.js";
import { formatCredits, formatCurrency, formatFactor, formatMinutes, formatRate } from "../format.js";

export interface LineItemTableProps {
  lineItems: LineItem[];
  excludedLineItems: ExcludedLineItem[];
  baseCostNote?: string | null;
  extrapolationFactor?: number;
  totalMonthlyCost?: number;
}

export function LineItemTable({
  lineItems,
  excludedLineItems,
  baseCostNote,
  extrapolationFactor = 1,
  totalMonthlyCost,
}: LineItemTableProps) {
  const hasCredits = lineItems.some((item) => item.creditsPerMinute !== null);
  const pricedMinutes = lineItems.reduce((sum, item) => sum + item.monthlyMinutes, 0);

  return (
    <div className="line-item-table" tabIndex={0} aria-label="Scrollable vendor cost details">
      <div className="line-item-grid" role="table" aria-label="Monthly runner-class costs">
        <div className="sr-only" role="row">
          <span role="columnheader">Runner class</span>
          <span role="columnheader">Monthly minutes and rate per minute</span>
          <span role="columnheader">Monthly cost</span>
          {hasCredits && <span role="columnheader">Credits per minute and per month</span>}
        </div>
        {lineItems.map((item) => (
          <div className="line-item" role="row" key={item.runnerClass}>
            <span className="line-item-runner" role="cell">{item.runnerClass}</span>
            <span className="line-item-detail" role="cell">
              {formatMinutes(item.monthlyMinutes)} · {formatRate(item.ratePerMinute)}
              {hasCredits && (
                <span className="credit-detail">
                  credits {item.creditsPerMinute === null ? "—" : formatCredits(item.creditsPerMinute)}/min ·{" "}
                  {item.monthlyCredits === null ? "—" : formatCredits(item.monthlyCredits)}/mo
                </span>
              )}
            </span>
            <span className="line-item-cost" role="cell">{formatCurrency(item.monthlyCost)}</span>
          </div>
        ))}
        {excludedLineItems.map((item) => (
          <div className="line-item excluded" role="row" key={item.runnerClass}>
            <span className="line-item-runner" role="cell">{item.runnerClass}</span>
            <span className="line-item-detail" role="cell">{formatMinutes(item.monthlyMinutes)}</span>
            <span className="line-item-cost" role="cell">not available</span>
          </div>
        ))}
      </div>
      <div className="line-item-footer font-data">
        <span>
          {excludedLineItems.length} excluded {excludedLineItems.length === 1 ? "class" : "classes"} · minutes are the
          sample ×{formatFactor(extrapolationFactor)}
        </span>
        <strong>
          {formatMinutes(pricedMinutes)}
          {totalMonthlyCost === undefined ? "" : ` · ${formatCurrency(totalMonthlyCost)}`}
        </strong>
      </div>
      {baseCostNote && <p className="base-cost-note font-prose">{baseCostNote}</p>}
    </div>
  );
}
