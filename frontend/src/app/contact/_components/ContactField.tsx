type ContactFieldProps = Omit<React.InputHTMLAttributes<HTMLInputElement>, "id" | "onChange" | "className"> & {
  id: string;
  label: string;
  value: string;
  onChange: (value: string) => void;
  /** 入力欄の下に出す説明・エラー */
  children?: React.ReactNode;
};

export const LABEL_CLASS = "ml-1 block text-sm font-bold text-slate-700";

/** 公式サイト（Digitart_HP）の入力欄と同じ見た目 */
export const CONTROL_CLASS =
  "w-full rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-slate-900 transition-all outline-none focus:border-brand-500 focus:ring-4 focus:ring-brand-500/10";

/**
 * ラベル付きの入力欄。
 * 共通の TextInput は角丸・余白をインラインスタイルで固定していて公式サイトの見た目にできないため、この画面専用に用意している
 */
export function ContactField({ id, label, required, onChange, children, ...rest }: ContactFieldProps) {
  return (
    <div className="space-y-2">
      <label htmlFor={id} className={LABEL_CLASS}>
        {label}
        {required && <span className="text-red-600">*</span>}
      </label>
      <input id={id} className={CONTROL_CLASS} onChange={(e) => onChange(e.target.value)} aria-required={required} {...rest} />
      {children}
    </div>
  );
}
