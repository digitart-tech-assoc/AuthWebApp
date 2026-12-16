// 役割: 刷新済み画面の手続きのステップ表示（例: STEP 01 / 02 · 基本情報の入力。ui-design-policy.md 3 参照）

type StepLabelProps = {
  current: number;
  total: number;
  label: string;
};

const pad = (n: number) => String(n).padStart(2, "0");

export default function StepLabel({ current, total, label }: StepLabelProps) {
  return (
    <p className="flex items-center gap-2 font-mono text-xs font-medium text-slate-600">
      <span className="size-2 shrink-0 bg-signal" aria-hidden="true" />
      STEP {pad(current)} / {pad(total)} · {label}
    </p>
  );
}
