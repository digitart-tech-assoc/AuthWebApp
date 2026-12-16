"use client";

import { FieldBadge, choiceClass } from "./FormField";

const GENDER_OPTIONS = [
  { value: "male", label: "男性" },
  { value: "female", label: "女性" },
] as const;

interface GenderSelectProps {
  value: string | null;
  onChange: (value: string | null) => void;
  disabled?: boolean;
}

export default function GenderSelect({
  value,
  onChange,
  disabled = false,
}: GenderSelectProps) {
  return (
    <fieldset disabled={disabled} className="flex flex-col gap-2 disabled:opacity-50">
      <legend className="mb-2 flex items-center gap-2 text-sm font-semibold">
        性別
        <FieldBadge kind="optional" />
      </legend>
      <div className="flex gap-6">
        {GENDER_OPTIONS.map((option) => (
          <label key={option.value} className="flex min-h-11 cursor-pointer items-center gap-2.5 text-body">
            <input
              type="radio"
              name="gender"
              className={choiceClass}
              value={option.value}
              checked={value === option.value}
              onChange={(e) => onChange(e.target.value)}
            />
            {option.label}
          </label>
        ))}
      </div>
    </fieldset>
  );
}
