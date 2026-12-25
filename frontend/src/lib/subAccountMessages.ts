// 役割: サブアカウントの招待・登録で表示する文言（Backend の文言は表示しない。docs/logging-and-errors.md §3.3）

import type { StatusMessages } from "./errorMessages";

/** 招待を発行した本人が、本アカウントのまま開いたことを表す code。アカウントの切り替えを案内する */
export const SELF_INVITE = "self_invite";

const CODE_MESSAGES: ReadonlyMap<string, string> = new Map([
  ["issuer_not_eligible", "招待した人が会員ではなくなったため、この招待は使えません。"],
  ["limit_reached", "招待した人のサブアカウントの数が上限に達しているため、登録できません。"],
  ["invite_not_found", "招待が見つかりません。リンクが途中で切れていないか確認するか、新しいリンクを発行してもらってください。"],
  ["invite_used", "この招待リンクは使用済みです。新しいリンクを発行してもらってください。"],
  ["invite_expired", "この招待リンクは期限が切れています。新しいリンクを発行してもらってください。"],
  [SELF_INVITE, "招待を発行した本アカウントでログインしています。サブアカウントに切り替えてください。"],
  ["already_member", "このアカウントは会員として登録されているため、サブアカウントにはできません。"],
  ["already_sub_account", "このアカウントは、すでにサブアカウントとして登録されています。"],
]);

const STATUS_MESSAGES: StatusMessages = {
  401: "ログインの有効期限が切れました。再度ログインしてください。",
  429: "操作の回数が上限に達しました。しばらく時間をおいてから再度お試しください。",
  default: "招待を確認できませんでした。時間をおいて再度お試しください。",
};

/** エラー応答の detail から code を取り出す。形が違えば null */
export function errorCode(body: unknown): string | null {
  const detail = (body as { detail?: unknown } | null)?.detail;
  const code = (detail as { code?: unknown } | null | undefined)?.code;
  return typeof code === "string" ? code : null;
}

export function inviteErrorMessage(status: number, code: string | null): string {
  return CODE_MESSAGES.get(code ?? "") ?? STATUS_MESSAGES[status] ?? STATUS_MESSAGES.default;
}
