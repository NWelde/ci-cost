import { useState } from "react";
import type { UsageProfile, VendorEstimate } from "../api.js";
import { ConfidenceBar } from "./ConfidenceBar.js";
import { LineItemTable } from "./LineItemTable.js";

export interface VendorRowProps {
  vendor: VendorEstimate;
  usageProfile: UsageProfile;
}

export function VendorRow({ vendor, usageProfile }: VendorRowProps) {
  const [expanded, setExpanded] = useState(false);

  return (
    <div className="vendor-row">
      <button type="button" aria-expanded={expanded} onClick={() => setExpanded((value) => !value)}>
        <span className="font-display">{vendor.vendor}</span>
        <span className="font-data vendor-row-total">{vendor.totalMonthlyCost}</span>
      </button>
      <ConfidenceBar
        extrapolationFactor={usageProfile.extrapolationFactor ?? 1}
        truncated={usageProfile.windowPossiblyTruncated}
        lowConfidence={usageProfile.lowConfidence}
      />
      <div className="font-data vendor-row-meta">
        {vendor.pricingModel} · {vendor.snapshotDate}
      </div>
      {vendor.excludedMonthlyMinutes > 0 && (
        <div className="excluded">{vendor.excludedMonthlyMinutes} min/mo it can't run</div>
      )}
      {vendor.hasUnmodeledFees && <div className="verify">has a fixed fee not priced here</div>}
      {vendor.needsVerification && <div className="verify">unverified</div>}
      {expanded && (
        <LineItemTable
          lineItems={vendor.lineItems}
          excludedLineItems={vendor.excludedLineItems}
          baseCostNote={vendor.baseCostNote}
        />
      )}
    </div>
  );
}
