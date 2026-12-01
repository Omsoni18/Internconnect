import { useId, type ReactNode } from "react";
import type { Option } from "../lib/types";

interface Base {
  label: ReactNode;
  error?: string;
  help?: ReactNode;
  required?: boolean;
  className?: string;
  hideLabel?: boolean;
}

function Wrap({ id, label, error, help, required, className, hideLabel, children }: Base & { id: string; children: ReactNode }) {
  return (
    <div className={className ?? "mb-3"}>
      <label className={`form-label ${hideLabel ? "visually-hidden" : ""}`} htmlFor={id}>
        {label}
        {required && <span className="req" aria-hidden="true"> *</span>}
      </label>
      {children}
      {error && <div className="invalid-feedback d-block" id={`${id}-err`}>{error}</div>}
      {help && !error && <div className="form-text" id={`${id}-help`}>{help}</div>}
    </div>
  );
}

export function TextField(
  props: Base & {
    value: any;
    onChange: (v: string) => void;
    type?: string;
    placeholder?: string;
    autoComplete?: string;
    inputMode?: "text" | "tel" | "numeric" | "email" | "url";
    min?: string | number;
    max?: string | number;
    step?: string | number;
    maxLength?: number;
    list?: string;
    disabled?: boolean;
    name?: string;
  },
) {
  const id = useId();
  const { value, onChange, type = "text", placeholder, autoComplete, inputMode, min, max, step, maxLength, list, disabled, name } = props;
  return (
    <Wrap {...props} id={id}>
      <input
        id={id}
        name={name}
        className={`form-control ${props.error ? "is-invalid" : ""}`}
        type={type}
        value={value ?? ""}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        autoComplete={autoComplete}
        inputMode={inputMode}
        min={min}
        max={max}
        step={step}
        maxLength={maxLength}
        list={list}
        disabled={disabled}
        required={props.required}
        aria-invalid={!!props.error}
        aria-describedby={props.error ? `${id}-err` : props.help ? `${id}-help` : undefined}
      />
    </Wrap>
  );
}

export function TextArea(props: Base & { value: any; onChange: (v: string) => void; rows?: number; placeholder?: string; maxLength?: number; name?: string }) {
  const id = useId();
  return (
    <Wrap {...props} id={id}>
      <textarea
        id={id}
        name={props.name}
        className={`form-control ${props.error ? "is-invalid" : ""}`}
        rows={props.rows ?? 4}
        value={props.value ?? ""}
        onChange={(e) => props.onChange(e.target.value)}
        placeholder={props.placeholder}
        maxLength={props.maxLength}
        required={props.required}
        aria-invalid={!!props.error}
      />
    </Wrap>
  );
}

export function SelectField(
  props: Base & { value: any; onChange: (v: string) => void; options: Option[]; empty?: string; name?: string; disabled?: boolean },
) {
  const id = useId();
  return (
    <Wrap {...props} id={id}>
      <select
        id={id}
        name={props.name}
        className={`form-select ${props.error ? "is-invalid" : ""}`}
        value={props.value ?? ""}
        onChange={(e) => props.onChange(e.target.value)}
        required={props.required}
        disabled={props.disabled}
        aria-invalid={!!props.error}
      >
        {props.empty !== undefined && <option value="">{props.empty}</option>}
        {props.options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
    </Wrap>
  );
}

export function CheckField({ label, checked, onChange, error, className, name }: { label: ReactNode; checked: boolean; onChange: (v: boolean) => void; error?: string; className?: string; name?: string }) {
  const id = useId();
  return (
    <div className={className ?? "mb-3"}>
      <div className="form-check">
        <input id={id} name={name} className="form-check-input" type="checkbox" checked={!!checked} onChange={(e) => onChange(e.target.checked)} />
        <label className="form-check-label" htmlFor={id}>{label}</label>
      </div>
      {error && <div className="invalid-feedback d-block">{error}</div>}
    </div>
  );
}

export function MultiCheck({ label, options, value, onChange, error, gridClass = "check-grid", name }: { label: ReactNode; options: Option[]; value: (string | number)[]; onChange: (v: any[]) => void; error?: string; gridClass?: string; name?: string }) {
  const base = useId();
  const has = (v: string) => value.map(String).includes(v);
  return (
    <fieldset className="mb-3">
      <legend className="form-label fs-6">{label}</legend>
      <div className={gridClass}>
        {options.map((o, i) => (
          <div className="form-check" key={o.value}>
            <input
              id={`${base}-${i}`}
              name={name}
              className="form-check-input"
              type="checkbox"
              checked={has(String(o.value))}
              onChange={(e) => {
                const raw = value.map(String).filter((x) => x !== String(o.value));
                const next = e.target.checked ? [...raw, String(o.value)] : raw;
                const numeric = typeof value[0] === "number" || /^\d+$/.test(String(o.value));
                onChange(numeric ? next.map(Number) : next);
              }}
            />
            <label className="form-check-label" htmlFor={`${base}-${i}`}>{o.label}</label>
          </div>
        ))}
      </div>
      {error && <div className="invalid-feedback d-block">{error}</div>}
    </fieldset>
  );
}

export function FormError({ text }: { text?: string }) {
  if (!text) return null;
  return (
    <div className="alert alert-danger" role="alert">
      {text}
    </div>
  );
}

export function SubmitButton({ busy, children, className = "btn btn-accent", name }: { busy?: boolean; children: ReactNode; className?: string; name?: string }) {
  return (
    <button className={className} type="submit" disabled={busy} name={name}>
      {busy && <span className="spinner-border spinner-border-sm me-2" aria-hidden="true" />}
      {children}
    </button>
  );
}
