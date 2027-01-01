// 役割: DB に反映した後の、Discord への反映（push）のエラーを利用者向けの文言にする（年度末の反映・アカウントの統合で使う）

import type { PushRolesResponse } from "@/lib/api/roles";

/** Discord への送信（push）が成功と分からなかったときの文言（#180） */
export function pushErrorMessage(pending: PushRolesResponse["pending"]): string {
  switch (pending) {
    case "in_progress":
      return "別の反映を実行しているため、Discord へ送信しませんでした。数分待ってから「Discord に反映し直す」を押してください。";
    case "unknown":
      return "Discord のロールの変更が終わったか確認できませんでした。変更が続いている可能性があるため、数分待ってから「Discord に反映し直す」を押してください。";
    default:
      return "Discord のロールの変更に失敗しました。時間をおいて「Discord に反映し直す」を押してください。";
  }
}
