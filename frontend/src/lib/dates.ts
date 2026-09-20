export function formatLocalDate(d: Date): string {
  const year = d.getFullYear();
  const month = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

export function todayLocalIso(): string {
  return formatLocalDate(new Date());
}

export function mondayOf(iso: string): string {
  const d = new Date(iso + "T12:00:00");
  d.setDate(d.getDate() - ((d.getDay() + 6) % 7));
  return formatLocalDate(d);
}

function longDayLabel(iso: string): string {
  return new Date(iso + "T12:00:00").toLocaleDateString("en-US", {
    weekday: "long",
    month: "short",
    day: "numeric",
  });
}

export function formatDayHeading(selected: string, today: string): string {
  if (selected === today) return `Today · ${longDayLabel(selected)}`;
  const diff = Math.round(
    (new Date(today + "T12:00:00").getTime() -
      new Date(selected + "T12:00:00").getTime()) /
      86_400_000,
  );
  if (diff === 1) return `Yesterday · ${longDayLabel(selected)}`;
  if (diff >= 2 && diff <= 6) return `${longDayLabel(selected)} · ${diff} days ago`;
  return longDayLabel(selected);
}
