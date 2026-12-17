// 役割: 入会アンケートの 1 問（チップ型の選択肢と、「その他」を選んだときだけ開く自由記入）。仮入会・本入会で共通に使う

import { Check } from "lucide-react";
import { FieldError, describedBy, inputClass } from "@/components/forms/FormField";
import { isChoiceDisabled, selectionLabel, toggleChoice, type SelectionRule } from "./surveySelection";

export const OTHER = "その他";

const chipClass =
  "relative flex min-h-11 cursor-pointer items-center gap-2 rounded-md border px-2.5 py-2 text-sm leading-snug transition-colors duration-150 has-[input:focus-visible]:outline-3 has-[input:focus-visible]:outline-offset-2 has-[input:focus-visible]:outline-signal";
const chipSelected = "border-slate-900 bg-slate-50 font-semibold text-heading";
const chipIdle = "border-slate-300 bg-white text-slate-800 hover:bg-slate-50";
const chipDisabled = "cursor-not-allowed border-slate-200 bg-white text-slate-400";

interface SurveyQuestionProps {
  name: string;
  title: string;
  description: string;
  options: readonly string[];
  rule: SelectionRule;
  /** 選んでいる選択肢。単一選択では 0 個か 1 個 */
  value: readonly string[];
  onChange: (next: string[]) => void;
  other: string;
  onOtherChange: (value: string) => void;
  /** 「その他」を選んだのに未記入 */
  otherMissing: boolean;
  /** 「その他」の記入の上限文字数。省略時は制限しない */
  otherMaxLength?: number;
}

export default function SurveyQuestion({
  name,
  title,
  description,
  options,
  rule,
  value,
  onChange,
  other,
  onOtherChange,
  otherMissing,
  otherMaxLength,
}: SurveyQuestionProps) {
  const otherId = `survey-${name}-other`;
  const inputType = rule.mode === "single" ? "radio" : "checkbox";
  const otherSelected = value.includes(OTHER);

  return (
    <fieldset aria-describedby={describedBy(name)} className="min-w-0">
      <legend className="flex flex-wrap items-center gap-2 text-body font-bold">
        {title}
        <span className="rounded-sm border border-slate-400 px-1.5 text-xs font-medium text-slate-600">{selectionLabel(rule)}</span>
      </legend>
      <p id={describedBy(name)} className="mt-1 mb-3 text-sm text-slate-700">
        {description}
      </p>
      <div className="grid grid-cols-2 gap-2">
        {options.map((option) => {
          const checked = value.includes(option);
          const disabled = isChoiceDisabled(value, option, rule);
          return (
            <label key={option} className={`${chipClass} ${checked ? chipSelected : disabled ? chipDisabled : chipIdle}`}>
              <input
                type={inputType}
                name={name}
                className="sr-only"
                checked={checked}
                disabled={disabled}
                onChange={() => onChange(toggleChoice(value, option, rule))}
              />
              {/* 目印は、単一選択は丸、複数選択は四角にしてラジオボタンとチェックボックスの区別を残す */}
              {inputType === "radio" ? (
                <span
                  className={`flex size-4 shrink-0 items-center justify-center rounded-full border ${checked ? "border-slate-900" : "border-slate-400"}`}
                  aria-hidden="true"
                >
                  {checked && <span className="size-2 rounded-full bg-slate-900" />}
                </span>
              ) : (
                <span
                  className={`flex size-4 shrink-0 items-center justify-center rounded-sm border ${checked ? "border-slate-900 bg-slate-900 text-white" : "border-slate-400"}`}
                  aria-hidden="true"
                >
                  {checked && <Check className="size-3" strokeWidth={3} />}
                </span>
              )}
              <span className="min-w-0 break-words">{option}</span>
            </label>
          );
        })}
      </div>
      {otherSelected && (
        <div className="mt-2 flex flex-col gap-2">
          <input
            id={otherId}
            className={`${inputClass} h-11`}
            aria-label={`${title}（その他を記入）`}
            placeholder="その他の内容を記入"
            value={other}
            maxLength={otherMaxLength}
            onChange={(e) => onOtherChange(e.target.value)}
            aria-invalid={otherMissing}
            aria-describedby={otherMissing ? describedBy(otherId) : undefined}
          />
          {otherMissing && <FieldError id={describedBy(otherId)}>「その他」の内容を入力してください</FieldError>}
        </div>
      )}
    </fieldset>
  );
}
