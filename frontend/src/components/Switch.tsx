// A row of buttons of which one is chosen (an ordering, a page's section): the chosen one is pressed.
export interface Choice<V extends string> {
  value: V;
  label: string;
}

interface Props<V extends string> {
  label: string;                       // what is being chosen, for screen readers
  choices: Choice<V>[];
  value: V;
  onChange: (value: V) => void;
  wide?: boolean;                      // the buttons share the full width (the section chooser)
}

export function Switch<V extends string>({ label, choices, value, onChange, wide }: Props<V>) {
  return (
    <div className={wide ? "switch switch-wide" : "switch"} role="group" aria-label={label}>
      {choices.map((c) => (
        <button key={c.value} type="button" aria-pressed={value === c.value} onClick={() => onChange(c.value)}>
          {c.label}
        </button>
      ))}
    </div>
  );
}
