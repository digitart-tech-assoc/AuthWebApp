// 役割: ロール管理画面で使うトグルスイッチ（checkbox ベース）

"use client";

type Props = {
  checked: boolean;
  disabled?: boolean;
  onChange?: (checked: boolean) => void;
  ariaLabel?: string;
};

export default function ToggleSwitch({ checked, disabled = false, onChange, ariaLabel }: Props) {
  return (
    // before: 見た目（40 × 24px）より広い、44px 四方のタップ領域を確保する
    <label className="relative inline-flex h-6 w-10 shrink-0 before:absolute before:-inset-x-0.5 before:-inset-y-2.5">
      <input
        type="checkbox"
        className="peer sr-only"
        checked={checked}
        disabled={disabled}
        onChange={(e) => onChange?.(e.target.checked)}
        aria-label={ariaLabel}
      />
      <span className="absolute inset-0 cursor-pointer rounded-full bg-slate-400 transition-colors duration-150 after:absolute after:top-1 after:left-1 after:size-4 after:rounded-full after:bg-white peer-checked:bg-slate-900 peer-checked:after:translate-x-4 peer-focus-visible:outline-3 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-signal peer-disabled:cursor-not-allowed peer-disabled:opacity-50" />
    </label>
  );
}
