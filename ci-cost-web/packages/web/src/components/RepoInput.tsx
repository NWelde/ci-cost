import { useState, type FormEvent, type KeyboardEvent } from "react";

export interface RepoInputProps {
  loading: boolean;
  onSubmit: (repo: string, windowDays: number) => void;
  repo?: string;
  onRepoChange?: (repo: string) => void;
  autoFocus?: boolean;
}

const WINDOW_OPTIONS = [7, 30, 90];

export function RepoInput({
  loading,
  onSubmit,
  repo: controlledRepo,
  onRepoChange,
  autoFocus = false,
}: RepoInputProps) {
  const [localRepo, setLocalRepo] = useState("");
  const [windowDays, setWindowDays] = useState(30);
  const repo = controlledRepo ?? localRepo;

  function updateRepo(value: string) {
    setLocalRepo(value);
    onRepoChange?.(value);
  }

  function submit(event?: FormEvent) {
    event?.preventDefault();
    onSubmit(repo, windowDays);
  }

  function handleKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "Enter") {
      event.preventDefault();
      onSubmit(repo, windowDays);
    }
  }

  return (
    <form className="repo-input" onSubmit={submit}>
      <input
        type="text"
        placeholder="owner/repo"
        aria-label="GitHub repository"
        value={repo}
        disabled={loading}
        autoFocus={autoFocus}
        autoComplete="off"
        spellCheck={false}
        onChange={(event) => updateRepo(event.target.value)}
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
            window: {days} days
          </option>
        ))}
      </select>
      <button type="submit" disabled={loading} data-empty={repo.trim() === "" ? "true" : "false"}>
        Estimate
      </button>
    </form>
  );
}
