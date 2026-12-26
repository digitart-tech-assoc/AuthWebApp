"use client";

import { gradeOptions } from "@/lib/grade";
import FormField, { describedBy, inputClass } from "./FormField";

// 学年の値と衝突しない「学生番号から自動で設定」用の値
const AUTO_VALUE = "auto";

interface GradeSelectProps {
  /** "auto" は、学生番号を変えたあと学年を選び直していない状態（保存時に Backend が計算する） */
  value: number | null | "auto";
  onChange: (value: number | null) => void;
  studentNumber: string;
  disabled?: boolean;
}

export default function GradeSelect({ value, onChange, studentNumber, disabled = false }: GradeSelectProps) {
  return (
    <FormField id="grade" label="学年" hint="留年・休学などで実際の学年と違う場合は、選び直してください">
      <select
        id="grade"
        className={`${inputClass} h-11 enabled:cursor-pointer`}
        value={value ?? ""}
        onChange={(e) => onChange(e.target.value === "" ? null : Number(e.target.value))}
        disabled={disabled}
        aria-describedby={describedBy("grade")}
      >
        {value === AUTO_VALUE && <option value={AUTO_VALUE}>学生番号から自動で設定</option>}
        <option value="">未設定</option>
        {gradeOptions(studentNumber).map((grade) => (
          <option key={grade} value={grade}>
            {grade} 年
          </option>
        ))}
      </select>
    </FormField>
  );
}
