// An indeterminate loader, not a progress bar: there is one GraphQL request
// in flight with no honest percentage to report (see plan/05-web-client.md's
// "no fake progress bar"), so nothing here claims to know how far along the
// sample is — it only signals that sampling is actually happening. Reuses
// the confidence bar's hatch pattern so the sampling state and the result's
// confidence bar read as the same visual language.
export function SamplingLoader() {
  return (
    <div className="sampling-loader" aria-hidden="true">
      <div className="sampling-loader-track" />
    </div>
  );
}
