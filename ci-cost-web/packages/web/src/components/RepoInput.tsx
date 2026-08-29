import { useState, type KeyboardEvent } from "react";

export interface RepoInputProps {
  loading: boolean;
  onSubmit: (repo: string, windowDays: number) => void;
}

const WINDOW_OPTIONS = [7, 30, 90];

export function RepoInput({ loading, onSubmit }: RepoInputProps) {
  const [repo, setRepo] = useState("");
  const [windowDays, setWindowDays] = useState(30);

  function submit() {
    onSubmit(repo, windowDays);
  }

  function handleKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "Enter") {
      submit();
    }
  }

  return (
    <div className="repo-input">
      <input
        type="text"
        placeholder="owner/repo"
        value={repo}
        disabled={loading}
        onChange={(event) => setRepo(event.target.value)}
        onKeyDown={handleKeyDown}
      />
      <select
        aria-label="Window, in days"
        value={String(windowDays)}
        disabled={loading}
        onChange={(event) => setWindowDays(Number(event.target.value))}
      >
        {WINDOW_OPTIONS.map((days) => (
          <option key={days} value={days}>
            {days}
          </option>
        ))}
      </select>
      <button type="button" disabled={loading} onClick={submit}>
        Estimate
      </button>
    </div>
  );
}
