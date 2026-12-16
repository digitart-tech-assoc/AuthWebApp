"use client";

import FormField, { describedBy, inputClass } from "./FormField";

type TextInputProps = Omit<React.InputHTMLAttributes<HTMLInputElement>, "onChange" | "className"> & {
  value: string;
  onChange: (value: string) => void;
  type?: "text" | "tel" | "email";
} & (
    | { id: string; label: string; error?: string }
    // ラベルとエラーを呼び出し側で出す場合
    | { id?: string; label?: undefined; error?: undefined }
  );

export default function TextInput({ id, label, error, value, onChange, required = false, type = "text", ...rest }: TextInputProps) {
  const input = (
    <input
      id={id}
      type={type}
      className={`${inputClass} h-11`}
      value={value}
      onChange={(e) => onChange(e.target.value)}
      aria-invalid={error !== undefined}
      aria-describedby={error !== undefined && id ? describedBy(id) : undefined}
      aria-required={required}
      {...rest}
    />
  );

  if (label === undefined || id === undefined) return input;

  return (
    <FormField id={id} label={label} required={required} error={error}>
      {input}
    </FormField>
  );
}
