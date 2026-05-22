import { pillIdle } from "./pillTokens";

export function CyclePill<T extends string | number>({
  value,
  options,
  format,
  onChange,
}: {
  value: T;
  options: readonly T[];
  format: (v: T) => string;
  onChange: (v: T) => void;
}) {
  const idx = options.indexOf(value);
  return (
    <button
      type="button"
      onClick={() => onChange(options[(idx + 1) % options.length])}
      className={pillIdle}
      title="Click to cycle"
    >
      {format(value)}
    </button>
  );
}
