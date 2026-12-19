// 役割: 刷新済み画面で共通に使う Tailwind CSS クラス（styling-guide.md 4 参照）

const focusRing = "focus-visible:outline-3 focus-visible:outline-offset-2 focus-visible:outline-signal";

const btnBase = `inline-flex h-11 items-center justify-center gap-2 rounded-md px-5 text-sm font-semibold transition-colors duration-150 ${focusRing} disabled:cursor-not-allowed disabled:opacity-50`;
export const btnPrimary = `${btnBase} bg-slate-900 text-white not-disabled:hover:bg-slate-800`;
export const btnSecondary = `${btnBase} border border-slate-400 bg-white text-slate-900 not-disabled:hover:bg-slate-50`;
// 削除などの取り消しにくい操作
export const btnDanger = `${btnBase} border border-red-700 bg-white text-red-700 not-disabled:hover:bg-red-50`;
// Discord への連携・参加にだけ使う（方針で青を残す唯一の用途）
export const btnDiscord = `${btnBase} bg-[#5865F2] text-white not-disabled:hover:bg-[#4752C4]`;

// 行内コンパクトボタン（一覧の行の中だけで使う。styling-guide.md 4 参照）。
// 見た目の高さは 32px とし、::after で上下に広げて 44px のタップ領域を確保する
export const btnCompactBase = `relative inline-flex h-8 shrink-0 items-center gap-1 whitespace-nowrap rounded-md border bg-white px-2.5 text-xs font-semibold transition-colors duration-150 after:absolute after:inset-x-0 after:-inset-y-1.75 ${focusRing} disabled:cursor-not-allowed disabled:opacity-50`;
export const btnCompact = `${btnCompactBase} border-slate-400 text-slate-900 not-disabled:hover:bg-slate-50`;

export const textLink = `underline underline-offset-2 transition-colors duration-150 hover:text-lime-800 ${focusRing}`;

const alertBase = "flex items-start gap-3 rounded-md border p-4 text-sm";
export const alertError = `${alertBase} border-red-200 bg-red-50 font-semibold text-red-700`;
export const alertVerified = `${alertBase} border-signal-line bg-signal-subtle font-semibold text-lime-800`;
export const alertCaution = `${alertBase} border-amber-200 bg-amber-50 text-amber-800`;
// 状態の色を持たないお知らせ
export const alertNeutral = `${alertBase} border-slate-300 bg-white text-slate-700`;

export const panel = "min-w-0 rounded-lg border border-slate-200 bg-white p-6 sm:p-8";
export const panelTitle = "text-lg leading-normal font-bold";
/** パネル下部のボタン列。狭い画面では主ボタン（最後の要素）を上にして縦に積む */
export const formActions = "flex flex-col-reverse justify-between gap-3 border-t border-slate-200 pt-5.5 sm:flex-row";
