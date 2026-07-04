export function buildMonthGrid(monthIso: string): Array<string | null> {
  const base = monthIso.slice(0, 7);
  const [year, month] = base.split("-").map(Number);
  const firstDay = new Date(Date.UTC(year, month - 1, 1));
  const monthLength = new Date(Date.UTC(year, month, 0)).getUTCDate();
  const blanks = firstDay.getUTCDay();

  return [
    ...Array.from({ length: blanks }, () => null),
    ...Array.from({ length: monthLength }, (_, index) => {
      const day = String(index + 1).padStart(2, "0");
      return `${base}-${day}`;
    }),
    ...Array.from(
      { length: Math.max(0, 42 - blanks - monthLength) },
      () => null,
    ),
  ].slice(0, 42);
}

export function monthWindow(monthIso: string): { start: string; end: string } {
  const base = monthIso.slice(0, 7);
  const [year, month] = base.split("-").map(Number);
  const start = `${base}-01`;
  const end = new Date(Date.UTC(year, month, 0)).toISOString().slice(0, 10);
  return { start, end };
}

export function isFutureDate(date: string, today: string): boolean {
  return date > today;
}
