// Tests for <ErrorNotice> — the error state shown when an estimate request
// fails. See plan/05-web-client.md ("ErrorNotice") and plan/03-graphql-api.md's
// error-code table: renders the message for a given code, plus a "Try again"
// button.
//
// ErrorNotice.tsx does not exist yet
// (packages/web/src/components/ErrorNotice.tsx). This file fixes its public
// contract so the eventual implementation has an unambiguous target. Running
// this file today must fail with a "Cannot find module './ErrorNotice'"
// style error, not a bug in the test itself.
//
// ------------------------------------------------------------------------
// Chosen public contract (implementation MUST match this exactly):
// ------------------------------------------------------------------------
// Named export `ErrorNotice` from "./ErrorNotice", props:
//   { code: string; message: string; onRetry: () => void }
//
// Renders:
//   - `message` as visible text, verbatim (the component does not
//     re-derive copy from `code` - the caller already resolved the code to
//     its UI copy per the error-code table; ErrorNotice just displays it)
//   - a `<button>` with accessible name "Try again"
//
// Behavior:
//   - Clicking "Try again" calls `onRetry` exactly once per click.

import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { ErrorNotice } from "./ErrorNotice.js";

describe("ErrorNotice — renders the given message and a retry button", () => {
  it("renders the GITHUB_NOT_FOUND message verbatim", () => {
    render(
      <ErrorNotice
        code="GITHUB_NOT_FOUND"
        message="No repository by that name, or this deployment's token can't see it."
        onRetry={vi.fn()}
      />,
    );

    expect(
      screen.getByText(
        "No repository by that name, or this deployment's token can't see it.",
      ),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });

  it("renders the GITHUB_RATE_LIMITED message verbatim", () => {
    render(
      <ErrorNotice
        code="GITHUB_RATE_LIMITED"
        message="GitHub is rate-limiting this token. Try again in a few minutes."
        onRetry={vi.fn()}
      />,
    );

    expect(
      screen.getByText("GitHub is rate-limiting this token. Try again in a few minutes."),
    ).toBeInTheDocument();
  });
});

describe("ErrorNotice — retry button", () => {
  it("calls onRetry once per click", () => {
    const onRetry = vi.fn();
    render(
      <ErrorNotice code="INTERNAL" message="Something went wrong." onRetry={onRetry} />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(onRetry).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(onRetry).toHaveBeenCalledTimes(2);
  });
});
