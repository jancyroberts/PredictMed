export function formatDateOnly(iso: string | null | undefined): string {
  if (!iso) {
    return 'Missing Date'
  }
  const parsed = new Date(iso)
  if (Number.isNaN(parsed.getTime())) {
    return iso
  }
  return parsed.toLocaleDateString('en-GB', {
    year: 'numeric',
    month: 'short',
    day: '2-digit',
  })
}

export function formatDateTime(
  iso: string | null | undefined,
  datePrecision?: string,
): string {
  if (!iso) {
    return 'Missing Date'
  }
  if (datePrecision === 'date') {
    return formatDateOnly(iso)
  }
  const parsed = new Date(iso)
  if (Number.isNaN(parsed.getTime())) {
    return iso
  }
  return parsed.toLocaleString('en-GB', {
    year: 'numeric',
    month: 'short',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  })
}

export function formatChartAxisDate(iso: string | null | undefined): string {
  if (!iso) {
    return 'Undated'
  }
  const parsed = new Date(iso)
  if (Number.isNaN(parsed.getTime())) {
    return iso
  }
  return parsed.toLocaleDateString('en-US', {
    month: 'short',
    day: 'numeric',
    year: '2-digit',
  })
}

export function formatCurrencyAmount(
  amount: string | null | undefined,
  currency: string | null | undefined,
): string {
  if (amount === null || amount === undefined) {
    return '—'
  }
  const code = currency || 'INR'
  const numeric = Number(amount)
  if (Number.isNaN(numeric)) {
    return `${amount} ${code}`
  }
  return `${code} ${numeric.toLocaleString('en-IN', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`
}
