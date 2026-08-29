import type { ExcludedLineItem, LineItem } from "../api.js";

export interface LineItemTableProps {
  lineItems: LineItem[];
  excludedLineItems: ExcludedLineItem[];
  baseCostNote?: string | null;
}

export function LineItemTable({ lineItems, excludedLineItems, baseCostNote }: LineItemTableProps) {
  const hasCredits = lineItems.some((item) => item.creditsPerMinute !== null);

  return (
    <div className="line-item-table">
      <table>
        <thead>
          <tr>
            <th>Runner class</th>
            <th>Monthly minutes</th>
            <th>Rate/min</th>
            <th>Monthly cost</th>
            {hasCredits && <th colSpan={2}>Credits (per min / per month)</th>}
          </tr>
        </thead>
        <tbody>
          {lineItems.map((item) => (
            <tr key={item.runnerClass}>
              <td>{item.runnerClass}</td>
              <td>{item.monthlyMinutes}</td>
              <td>{item.ratePerMinute}</td>
              <td>{item.monthlyCost}</td>
              {hasCredits && (
                <>
                  <td>{item.creditsPerMinute ?? "—"}</td>
                  <td>{item.monthlyCredits ?? "—"}</td>
                </>
              )}
            </tr>
          ))}
          {excludedLineItems.map((item) => (
            <tr key={item.runnerClass} className="excluded">
              <td>{item.runnerClass}</td>
              <td>{item.monthlyMinutes}</td>
              <td colSpan={hasCredits ? 3 : 1}>not available</td>
            </tr>
          ))}
        </tbody>
      </table>
      {baseCostNote && <p className="font-prose">{baseCostNote}</p>}
    </div>
  );
}
