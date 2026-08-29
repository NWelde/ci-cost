import { useState } from "react";
import type { UsageProfile, VendorEstimate } from "../api.js";
import { formatCount, formatCurrency } from "../format.js";
import { LineItemTable } from "./LineItemTable.js";

export interface VendorRowProps {
  vendor: VendorEstimate;
  usageProfile: UsageProfile;
  expanded?: boolean;
  onToggle?: () => void;
  tied?: boolean;
  rowIndex?: number;
}

export function VendorRow({
  vendor,
  usageProfile,
  expanded: controlledExpanded,
  onToggle,
  tied = false,
  rowIndex = 0,
}: VendorRowProps) {
  const [localExpanded, setLocalExpanded] = useState(false);
  const expanded = controlledExpanded ?? localExpanded;
  const panelId = `vendor-panel-${vendor.vendor.replace(/[^a-z0-9-]/gi, "-")}`;
  const hasFreeTier = vendor.lineItems.some((item) => item.freeOnPublicRepo === true);

  function toggle() {
    if (onToggle) {
      onToggle();
    } else {
      setLocalExpanded((value) => !value);
    }
  }

  return (
    <div
      className={`vendor-row${expanded ? " vendor-row--expanded" : ""}${tied ? " vendor-row--tied" : ""}`}
      style={{ animationDelay: `${rowIndex * 40}ms` }}
    >
      <div className="vendor-row-content">
        <button
          type="button"
          className="vendor-row-toggle"
          aria-label={`${vendor.vendor}, ${formatCurrency(vendor.totalMonthlyCost)} monthly, ${expanded ? "collapse" : "expand"} details`}
          aria-expanded={expanded}
          aria-controls={panelId}
          onClick={toggle}
        >
          <span className="vendor-row-figure">
            <span className="font-display vendor-row-name">{vendor.vendor}</span>
            <span className="vendor-row-price">
              <span className="font-display vendor-row-total">{formatCurrency(vendor.totalMonthlyCost)}</span>
              <span className="vendor-row-chevron font-data" aria-hidden="true">
                ›
              </span>
            </span>
          </span>
          <span className="font-data vendor-row-meta">
            <span className="vendor-snapshot">snapshot {vendor.snapshotDate}</span>
            <span className="sr-only">{vendor.pricingModel}</span>
            {hasFreeTier && (
              <span className="flag-pair">
                <span className="flag-chip flag-chip--neutral">FREE TIER</span>
                <span className="flag-note">standard runners are free on public repos</span>
              </span>
            )}
            {vendor.hasUnmodeledFees && (
              <span className="flag-pair verify">
                <span className="flag-chip flag-chip--verify">FLOOR, NOT A TOTAL</span>
                <span className="flag-note">self-hosted compute estimate; fixed platform fee not priced</span>
              </span>
            )}
            {vendor.needsVerification && (
              <span className="flag-pair verify">
                <span className="flag-chip flag-chip--verify">UNVERIFIED</span>
                <span className="flag-note">entry not confirmed against the vendor</span>
              </span>
            )}
            {vendor.excludedMonthlyMinutes > 0 && (
              <span className="flag-pair excluded">
                <span className="flag-chip flag-chip--excluded">NOT LIKE-FOR-LIKE</span>
                <span className="flag-note">
                  {formatCount(vendor.excludedMonthlyMinutes)} min/mo it can't run
                </span>
              </span>
            )}
          </span>
        </button>
        {expanded && (
          <div id={panelId} className="vendor-panel">
            <LineItemTable
              lineItems={vendor.lineItems}
              excludedLineItems={vendor.excludedLineItems}
              baseCostNote={vendor.baseCostNote}
              extrapolationFactor={usageProfile.extrapolationFactor ?? 1}
              totalMonthlyCost={vendor.totalMonthlyCost}
            />
          </div>
        )}
      </div>
      <div className="vendor-row-strip" aria-hidden="true" />
    </div>
  );
}
