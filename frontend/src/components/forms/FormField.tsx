// 役割: 刷新済み画面の入力欄の枠（ラベル・必須/任意の表示・補足・エラー。ui-design-policy.md 参照）

import { CircleAlert } from "lucide-react";

type FormFieldProps = {
  id: string;
  label: string;
  required?: boolean;
  /** 利用者が編集しない、自動で決まる項目。「必須」「任意」の代わりに「自動入力」と示す */
  autoFilled?: boolean;
  /** 入力欄の下に出す補足。error があるときは error を優先する */
  hint?: React.ReactNode;
  error?: string;
  className?: string;
  /** 入力欄。id・aria-describedby・aria-invalid は呼び出し側で付ける */
  children: React.ReactNode;
};

export function describedBy(id: string) {
  return `${id}-desc`;
}

export const inputClass =
  "block w-full rounded-md border border-slate-400 bg-white px-3 text-body text-heading placeholder:text-slate-500 transition-colors duration-150 focus:outline-3 focus:outline-offset-2 focus:outline-signal aria-invalid:border-2 aria-invalid:border-red-700 aria-invalid:bg-red-50 disabled:cursor-not-allowed disabled:bg-slate-100";

/** ラジオボタン・チェックボックス */
export const choiceClass =
  "size-4.5 shrink-0 accent-slate-900 focus-visible:outline-3 focus-visible:outline-offset-2 focus-visible:outline-signal";

const badgeKind = {
  required: { label: "必須", className: "border border-slate-900 font-semibold" },
  optional: { label: "任意", className: "border border-slate-400 font-medium text-slate-600" },
  autoFilled: { label: "自動入力", className: "bg-slate-100 font-medium text-slate-600" },
} as const;

/** 項目名の横に出す「必須」「任意」「自動入力」 */
export function FieldBadge({ kind }: { kind: keyof typeof badgeKind }) {
  return <span className={`rounded-sm px-1.5 text-xs ${badgeKind[kind].className}`}>{badgeKind[kind].label}</span>;
}

/** 入力欄の下に出すエラー */
export function FieldError({ id, children }: { id?: string; children: React.ReactNode }) {
  return (
    <p id={id} className="flex items-start gap-1.5 text-xs font-semibold text-red-700">
      <CircleAlert className="mt-px size-3.5 shrink-0" aria-hidden="true" />
      {children}
    </p>
  );
}

export default function FormField({ id, label, required = false, autoFilled = false, hint, error, className, children }: FormFieldProps) {
  return (
    <div className={`flex flex-col gap-2 ${className ?? ""}`}>
      <label htmlFor={id} className="flex items-center gap-2 text-sm font-semibold">
        {label}
        <FieldBadge kind={autoFilled ? "autoFilled" : required ? "required" : "optional"} />
      </label>
      {children}
      {error ? (
        <FieldError id={describedBy(id)}>{error}</FieldError>
      ) : hint ? (
        <div id={describedBy(id)} className="text-xs text-slate-600">
          {hint}
        </div>
      ) : null}
    </div>
  );
}
