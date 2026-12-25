// 役割: 支払いの記録・取り消しに失敗したときの文言。Backend の文言は表示せず、エラーの種類から決める

export const REASON_MAX_LENGTH = 500;
export const FREE_TEXT_NOTICE = "氏名・学生番号・連絡先などの個人情報は書かないでください。";

export function registerErrorMessage(code: string | null): string {
  return code === "already_recorded"
    ? "この人の支払いは、すでに記録されています。"
    : "支払いを記録できませんでした。時間をおいて再度お試しください。";
}

const CANCEL_ERRORS: Record<string, string> = {
  not_recorded: "この人の支払いの記録は、すでにありません。画面を読み込み直してください。",
  not_recorder: "記録を取り消せるのは、その支払いを記録した管理者だけです。",
  already_joined: "本入会が済んでいるため、記録を取り消せません。",
};

export function cancelErrorMessage(code: string | null): string {
  return (code && CANCEL_ERRORS[code]) || "記録を取り消せませんでした。時間をおいて再度お試しください。";
}
