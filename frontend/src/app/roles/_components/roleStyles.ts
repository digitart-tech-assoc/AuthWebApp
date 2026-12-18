// 役割: ロール管理画面（/roles）の複数コンポーネントで共有する Tailwind クラス定義

import { inputClass } from "@/components/forms/FormField";
import * as site from "@/components/site/siteStyles";

const focusRing = "focus-visible:outline-3 focus-visible:outline-offset-2 focus-visible:outline-signal";
// 見出しの行・一覧の端では外側の線が切れるため、内側に出す
const focusRingInset = "focus-visible:outline-3 focus-visible:-outline-offset-3 focus-visible:outline-signal";

// ===== ボタン =====
export const btnPrimary = `${site.btnPrimary} shrink-0 whitespace-nowrap`;
export const btnSecondary = `${site.btnSecondary} shrink-0 whitespace-nowrap`;
export const btnDanger = `${site.btnDanger} shrink-0 whitespace-nowrap`;

// 行内コンパクトボタン（styling-guide.md 4「行内コンパクトボタン」参照）。
// 見た目の高さは 32px とし、::after で上下に広げて 44px のタップ領域を確保する
const btnCompactBase = `relative inline-flex h-8 shrink-0 items-center gap-1 whitespace-nowrap rounded-md border bg-white px-2.5 text-xs font-semibold transition-colors duration-150 after:absolute after:inset-x-0 after:-inset-y-1.75 ${focusRing} disabled:cursor-not-allowed disabled:opacity-50`;
export const btnCompact = `${btnCompactBase} border-slate-400 text-slate-900 not-disabled:hover:bg-slate-50`;
export const btnCompactDanger = `${btnCompactBase} border-red-700 text-red-700 not-disabled:hover:bg-red-50`;
const btnIconBase = `relative inline-flex size-8 shrink-0 items-center justify-center rounded-md transition-colors duration-150 after:absolute after:-inset-1.75 ${focusRing} disabled:cursor-not-allowed disabled:opacity-50`;
export const btnIconDanger = `${btnIconBase} text-red-700 hover:bg-red-50`;
export const btnIcon = `${btnIconBase} border border-slate-400 bg-white text-slate-900 not-disabled:hover:bg-slate-50`;

// 並び替えのつまみ
export const dragHandle = `relative inline-flex size-6 shrink-0 items-center justify-center rounded-md text-slate-500 transition-colors duration-150 after:absolute after:-inset-x-1 after:-inset-y-2.5 not-disabled:hover:bg-slate-200 ${focusRing} disabled:opacity-30`;

// 画面下部に浮かぶ「未送信の変更があります」バー
export const unsavedBar =
  "fixed inset-x-4 bottom-6 z-40 mx-auto flex w-fit max-w-full flex-wrap items-center justify-center gap-3 rounded-lg border border-slate-700 bg-slate-900 px-5 py-2.5 text-sm font-medium text-white animate-fade-in";
export const unsavedBarBtn = `inline-flex h-11 items-center whitespace-nowrap rounded-md bg-white px-5 text-sm font-semibold text-slate-900 transition-colors duration-150 not-disabled:hover:bg-slate-200 ${focusRing} disabled:cursor-not-allowed disabled:opacity-60`;

// ===== カテゴリグループ（アコーディオン） =====
export const groupCard = "overflow-hidden rounded-lg border border-slate-200 bg-white";
export const groupHeader = `flex min-h-12 cursor-pointer select-none flex-wrap items-center gap-2 bg-slate-50 px-3.5 py-2 transition-colors duration-150 hover:bg-slate-100 ${focusRingInset}`;
export const groupName = "min-w-24 flex-1 truncate text-sm font-bold";
export const groupCount = "rounded-sm border border-slate-300 bg-white px-1.5 font-mono text-xs text-slate-600";
export const chevron = (open: boolean) => `size-4 shrink-0 text-slate-500 ${open ? "rotate-90" : ""}`;

// ロールの色ドット（Discord の表示に合わせて丸くする。styling-guide.md 4 参照）
export const roleDot = "size-2.5 shrink-0 rounded-full border border-slate-300";
export const roleDotColor = (color: string) => (!color || color === "#000000" ? "#d1d5db" : color);

// ===== モーダル内の共通パーツ =====
export const modalHeader = "flex shrink-0 items-start justify-between gap-3 px-6 pt-5";
export const modalTitle = site.panelTitle;
export const modalSubtitle = "mt-1 text-xs leading-relaxed text-slate-600";
export const modalBody = "min-h-0 flex-1 overflow-y-auto px-6 py-4";
export const modalFooter =
  "flex shrink-0 flex-wrap items-center justify-end gap-3 border-t border-slate-200 px-6 py-4";
export const modalCloseBtn = `-mt-2 -mr-3 inline-flex size-11 shrink-0 items-center justify-center rounded-md text-slate-600 transition-colors duration-150 hover:bg-slate-100 hover:text-slate-900 ${focusRingInset}`;
export const modalErrorMsg = "flex-1 text-xs font-semibold text-red-700";

// ===== フォーム =====
export const fieldLabel = "flex items-center gap-2 text-sm font-semibold";
export const textInput = `${inputClass} h-11`;
export const selectInput = `${textInput} cursor-pointer`;

// ===== トグル行 =====
export const toggleRow = "flex min-h-14 items-center justify-between gap-3 border-t border-slate-200 py-2";
export const toggleLabel = "text-sm font-semibold";
export const toggleDesc = "mt-0.5 text-xs text-slate-600";

// ===== 案内（小さめのアラート） =====
const noteBase = "flex flex-wrap items-center gap-2 rounded-md border px-3 py-2 text-xs";
export const noteNeutral = `${noteBase} border-slate-200 bg-slate-50 text-slate-700`;
export const noteCaution = `${noteBase} border-amber-200 bg-amber-50 text-amber-800`;
export const tagNeutral = "shrink-0 rounded-sm border border-slate-300 bg-slate-50 px-1.5 text-xs font-medium text-slate-600";
