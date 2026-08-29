export interface ErrorNoticeProps {
  code: string;
  message: string;
  onRetry: () => void;
}

export function ErrorNotice({ code, message, onRetry }: ErrorNoticeProps) {
  return (
    <section className="empty-state error-notice content-column" aria-live="polite">
      <div className="error-code font-data">{code}</div>
      <h1 className="font-display">No sample was taken, so there is nothing to price</h1>
      <p className="font-prose">{message}</p>
      <div className="empty-confidence-bar" data-testid="empty-confidence-bar" aria-hidden="true" />
      <div className="empty-confidence-label font-data">no measurement</div>
      <button className="primary-button" type="button" onClick={onRetry}>
        Try again
      </button>
    </section>
  );
}
