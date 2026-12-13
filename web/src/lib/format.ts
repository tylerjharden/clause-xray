const tokens = new Intl.NumberFormat("en-US");
const dollars = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  maximumFractionDigits: 0,
});

export function formatTokens(value: number): string {
  return tokens.format(value);
}

export function formatDollars(value: number): string {
  return dollars.format(value);
}

export function formatRatio(value: number): string {
  return `${(value * 100).toFixed(1)}%`;
}
