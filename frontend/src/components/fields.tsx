import { useId } from "react";

interface SelectProps<T extends string> {
  label: string;
  value: T | "";
  options: Record<T, string>;
  /** Label of the empty option; omit it to force a choice. */
  allLabel?: string;
  onChange: (value: T | "") => void;
  className?: string;
}

export function SelectField<T extends string>(props: SelectProps<T>) {
  const { label, value, options, allLabel, onChange, className = "" } = props;
  const id = useId();
  const values = Object.keys(options) as T[];
  return (
    <div className={className}>
      <label htmlFor={id} className="mb-1 block text-sm font-semibold">
        {label}
      </label>
      <select
        id={id}
        className="control"
        value={value}
        onChange={(event) =>
          onChange(values.find((candidate) => candidate === event.target.value) ?? "")
        }
      >
        {allLabel !== undefined && <option value="">{allLabel}</option>}
        {values.map((option) => (
          <option key={option} value={option}>
            {options[option]}
          </option>
        ))}
      </select>
    </div>
  );
}

export function SearchField(props: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  className?: string;
}) {
  const id = useId();
  return (
    <div className={props.className}>
      <label htmlFor={id} className="mb-1 block text-sm font-semibold">
        {props.label}
      </label>
      <input
        id={id}
        type="search"
        className="control"
        value={props.value}
        onChange={(event) => props.onChange(event.target.value)}
      />
    </div>
  );
}
