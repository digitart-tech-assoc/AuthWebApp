// 役割: サブアカウントの招待・登録で表示する文言（Backend の文言は表示しない。docs/logging-and-errors.md §3.3）

import type { StatusMessages } from "./errorMessages";

/** 招待を発行した本人が、本アカウントのまま開いたことを表す code。アカウントの切り替えを案内する */
export const SELF_INVITE = "self_invite";

/** ログインの有効期限切れ。Backend の code ではなく、401 のときに画面側で付ける */
export const SESSION_EXPIRED = "session_expired";

/** Backend に sub垢 のロール ID が設定されていない。招待の発行・確認・登録のどれでも返る */
export const NOT_CONFIGURED = "not_configured";

export const NOT_CONFIGURED_MESSAGE =
  "サブアカウントの登録に必要な設定が済んでいないため、現在は利用できません。管理者に連絡してください。";

const CODE_MESSAGES: ReadonlyMap<string, string> = new Map([
  ["issuer_not_eligible", "招待した人が会員ではなくなったため、この招待は使えません。"],
  ["limit_reached", "招待した人のサブアカウントの数が上限に達しているため、登録できません。"],
  ["invite_not_found", "招待が見つかりません。リンクが途中で切れていないか確認するか、新しいリンクを発行してもらってください。"],
  ["invite_used", "この招待リンクは使用済みです。新しいリンクを発行してもらってください。"],
  ["invite_expired", "この招待リンクは期限が切れています。新しいリンクを発行してもらってください。"],
  [SELF_INVITE, "招待を発行した本アカウントでログインしています。サブアカウントに切り替えてください。"],
  ["already_member", "このアカウントは会員として登録されているため、サブアカウントにはできません。"],
  ["already_sub_account", "このアカウントは、すでにサブアカウントとして登録されています。"],
  ["has_member_records", "このアカウントには支払いの記録か学生情報があるため、サブアカウントとして登録できません。管理者に連絡してください。"],
  [NOT_CONFIGURED, NOT_CONFIGURED_MESSAGE],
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

/** エラーの画面に出す、次にできる操作。null は、この画面でできる操作がない（理由の文言で案内する） */
export type InviteErrorAction = "switch-guide" | "switch" | "login" | "retry" | null;

export function inviteErrorAction(code: string | null): InviteErrorAction {
  switch (code) {
    case SELF_INVITE:
      return "switch-guide";
    case "already_member":
    case "already_sub_account":
    case "has_member_records":
      return "switch";
    case SESSION_EXPIRED:
      return "login";
    case null:
      // 通信エラー・回数の上限・Backend の障害など、時間をおけば続けられるもの
      return "retry";
    default:
      return null;
  }
}

export function inviteErrorMessage(status: number, code: string | null): string {
  return CODE_MESSAGES.get(code ?? "") ?? STATUS_MESSAGES[status] ?? STATUS_MESSAGES.default;
}
