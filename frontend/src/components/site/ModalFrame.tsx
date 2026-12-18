// 役割: 刷新済み画面のモーダルの共通枠（オーバーレイ + 中央寄せのダイアログ。styling-guide.md 4 参照）

"use client";

import type { ReactNode } from "react";

const sizeClass = {
  lg: "max-w-lg",
  xl: "max-w-xl",
} as const;

type Props = {
  /** 枠の外を押したときの処理。省略すると、枠の外を押しても閉じない */
  onBackdropClick?: () => void;
  size?: keyof typeof sizeClass;
  /** 中身の量に関わらず高さを固定する（540px。画面が低い場合は画面内に収める） */
  fixedHeight?: boolean;
  /** 見出しの要素の id */
  labelledBy: string;
  children: ReactNode;
};

export default function ModalFrame({ onBackdropClick, size = "lg", fixedHeight = false, labelledBy, children }: Props) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 animate-fade-in sm:p-10">
      <div className="absolute inset-0 bg-slate-900/50" onClick={onBackdropClick} />
      <div
        className={`relative flex max-h-full w-full ${sizeClass[size]} ${fixedHeight ? "h-135" : ""} flex-col overflow-hidden rounded-lg border border-slate-200 bg-white shadow-xl`}
        role="dialog"
        aria-modal="true"
        aria-labelledby={labelledBy}
      >
        {children}
      </div>
    </div>
  );
}
