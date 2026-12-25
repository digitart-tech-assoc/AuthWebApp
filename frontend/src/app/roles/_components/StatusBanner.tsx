// 役割: ロール管理画面の操作結果の表示（成功・エラー・お知らせ）

import { CircleAlert, CircleCheck, Info, X } from "lucide-react";
import { alertError, alertNeutral, alertVerified } from "@/components/site/siteStyles";

const KINDS = {
  success: { className: alertVerified, Icon: CircleCheck, role: undefined },
  error: { className: alertError, Icon: CircleAlert, role: "alert" },
  info: { className: alertNeutral, Icon: Info, role: undefined },
} as const;

/** Bot の操作可能範囲を特定できず、すべてのロールを操作不可にしているときの説明（#213） */
export const BOT_CONTROL_UNKNOWN_MESSAGE =
  "Discord から Bot の情報を取得できないため、ロールを操作できません。時間をおいてページを再読み込みしてください。";

export type Status = {
  kind: keyof typeof KINDS;
  msg: string;
};

type Props = {
  status: Status;
  /** 渡すと、エラーのときに閉じるボタンを出す */
  onClose?: () => void;
};

export default function StatusBanner({ status, onClose }: Props) {
  const { className, Icon, role } = KINDS[status.kind];
  return (
    <div className={className} role={role}>
      <Icon className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
      <span className="min-w-0 flex-1 wrap-break-word">{status.msg}</span>
      {status.kind === "error" && onClose && (
        // 負のマージンで、44px のタップ領域を保ったまま表示の高さを抑える
        <button
          type="button"
          className="-my-3 -mr-3 inline-flex size-11 shrink-0 items-center justify-center rounded-md transition-colors duration-150 hover:bg-red-100 focus-visible:outline-3 focus-visible:-outline-offset-3 focus-visible:outline-signal"
          onClick={onClose}
          aria-label="閉じる"
        >
          <X className="size-4" aria-hidden="true" />
        </button>
      )}
    </div>
  );
}
