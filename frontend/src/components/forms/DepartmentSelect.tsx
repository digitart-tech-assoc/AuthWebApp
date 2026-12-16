"use client";

import { useState } from "react";
import { ALL_DEPARTMENTS } from "@/lib/validation";
import FormField, { describedBy, inputClass } from "./FormField";

// 学部学科名と衝突しない「その他（手入力）」用の値
const OTHER_VALUE = "__other__";

interface DepartmentSelectProps {
  value: string;
  onChange: (value: string) => void;
  options?: string[]; // optional filtered options
  error?: string;
  disabled?: boolean;
}

export default function DepartmentSelect({
  value,
  onChange,
  options,
  error,
  disabled = false,
}: DepartmentSelectProps) {
  const list = options && options.length > 0 ? options : ALL_DEPARTMENTS;
  const [otherSelected, setOtherSelected] = useState(false);
  // 選択肢にない既存の値（手入力された値など）は「その他（手入力）」として復元する
  const isOther = otherSelected || (value !== "" && !list.includes(value));

  return (
    <FormField id="department" label="学部学科" required error={error}>
      <select
        id="department"
        className={`${inputClass} h-11 enabled:cursor-pointer`}
        value={isOther ? OTHER_VALUE : value}
        onChange={(e) => {
          if (e.target.value === OTHER_VALUE) {
            setOtherSelected(true);
            onChange("");
          } else {
            setOtherSelected(false);
            onChange(e.target.value);
          }
        }}
        disabled={disabled}
        aria-invalid={error !== undefined && !isOther}
        aria-describedby={error !== undefined ? describedBy("department") : undefined}
      >
        <option value="">選択してください</option>
        {list.map((dept) => (
          <option key={dept} value={dept}>
            {dept}
          </option>
        ))}
        <option value={OTHER_VALUE}>その他（手入力）</option>
      </select>
      {isOther && (
        <input
          id="department-other"
          type="text"
          className={`${inputClass} h-11`}
          aria-label="学部学科（手入力）"
          value={value}
          onChange={(e) => onChange(e.target.value)}
          placeholder="例: 〇〇学部〇〇学科"
          maxLength={100}
          disabled={disabled}
          aria-invalid={error !== undefined}
          aria-describedby={error !== undefined ? describedBy("department") : undefined}
        />
      )}
    </FormField>
  );
}
