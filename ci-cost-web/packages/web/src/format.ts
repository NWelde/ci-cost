const currencyFormatter = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

const wholeNumberFormatter = new Intl.NumberFormat("en-US", {
  maximumFractionDigits: 0,
});

const oneDecimalFormatter = new Intl.NumberFormat("en-US", {
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
});

const rateFormatter = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  minimumFractionDigits: 4,
  maximumFractionDigits: 4,
});

export function formatCurrency(value: number): string {
  return currencyFormatter.format(value);
}

export function formatCount(value: number): string {
  return wholeNumberFormatter.format(value);
}

export function formatDays(value: number): string {
  return oneDecimalFormatter.format(value);
}

export function formatFactor(value: number): string {
  return oneDecimalFormatter.format(value);
}

export function formatMinutes(value: number): string {
  return `${wholeNumberFormatter.format(value)} min`;
}

export function formatRate(value: number): string {
  return rateFormatter.format(value);
}

export function formatCredits(value: number): string {
  return new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 }).format(value);
}
