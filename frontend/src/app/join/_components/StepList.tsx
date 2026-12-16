// 役割: 本入会フォームの手順の一覧（完了・いまここ・これから）

import { Check } from "lucide-react";

interface StepListProps {
  steps: readonly string[];
  /** 現在のステップ（1 始まり） */
  current: number;
}

export default function StepList({ steps, current }: StepListProps) {
  return (
    <ol className="flex flex-col">
      {steps.map((label, index) => {
        const step = index + 1;
        // 最後のステップは完了画面のため、表示した時点で完了とみなす
        const done = step < current || current === steps.length;
        const active = !done && step === current;
        return (
          <li
            key={label}
            aria-current={step === current ? "step" : undefined}
            className={`flex min-h-11 items-center gap-3 border-l-2 pl-3 text-sm ${
              active ? "border-signal font-bold" : done ? "border-slate-200 text-slate-700" : "border-slate-200 text-slate-600"
            }`}
          >
            <span className="w-5 shrink-0 font-mono text-xs">{String(step).padStart(2, "0")}</span>
            <span className="flex-1">{label}</span>
            {done && (
              <span className="flex items-center gap-1 text-xs font-semibold text-lime-800">
                <Check className="size-3.5" aria-hidden="true" />
                完了
              </span>
            )}
          </li>
        );
      })}
    </ol>
  );
}
