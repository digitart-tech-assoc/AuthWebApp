// 役割: 本入会フォームのアンケートの 1 問（選択肢と「その他」の自由記入）

import { FieldError, choiceClass, describedBy, inputClass } from "@/components/forms/FormField";

const OTHER = "その他";

interface SurveyQuestionProps {
  type: "checkbox" | "radio";
  name: string;
  title: string;
  description: string;
  options: readonly string[];
  isSelected: (option: string) => boolean;
  onSelect: (option: string) => void;
  other: string;
  onOtherChange: (value: string) => void;
  /** 「その他」を選んだのに未記入 */
  otherMissing: boolean;
}

export default function SurveyQuestion({
  type,
  name,
  title,
  description,
  options,
  isSelected,
  onSelect,
  other,
  onOtherChange,
  otherMissing,
}: SurveyQuestionProps) {
  const otherId = `survey-${name}-other`;

  return (
    <fieldset aria-describedby={describedBy(name)}>
      <legend className="text-body font-bold">{title}</legend>
      <p id={describedBy(name)} className="mb-2 text-sm text-slate-700">
        {description}
      </p>
      <div className="flex flex-col">
        {options.map((option) => (
          <div key={option} className="flex flex-wrap items-center gap-x-3">
            <label className="flex min-h-11 cursor-pointer items-center gap-2.5 rounded-md px-2 text-body transition-colors duration-150 hover:bg-slate-50">
              <input type={type} name={name} className={choiceClass} checked={isSelected(option)} onChange={() => onSelect(option)} />
              {option}
            </label>
            {option === OTHER && (
              <div className="min-w-48 flex-1">
                <input
                  className={`${inputClass} h-11`}
                  aria-label={`${title}（その他を記入）`}
                  placeholder="その他を記入"
                  value={other}
                  onChange={(e) => onOtherChange(e.target.value)}
                  aria-invalid={otherMissing}
                  aria-describedby={otherMissing ? describedBy(otherId) : undefined}
                />
              </div>
            )}
          </div>
        ))}
        {otherMissing && (
          <div className="mt-2">
            <FieldError id={describedBy(otherId)}>「その他」を入力してください</FieldError>
          </div>
        )}
      </div>
    </fieldset>
  );
}
