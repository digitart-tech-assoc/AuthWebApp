// 役割: 招待リンクの組み立てと、トークンの読み取り

export const SUB_ACCOUNT_PATH = "/sub-account";

/** トークンはサーバーに送られない「#」の後ろに置く（アクセスログやログイン後の遷移先の URL に残さないため） */
export function buildInviteUrl(origin: string, token: string): string {
  return `${origin}${SUB_ACCOUNT_PATH}#token=${encodeURIComponent(token)}`;
}

/** URL の「#」以降からトークンを取り出す。なければ null */
export function tokenFromHash(hash: string): string | null {
  return new URLSearchParams(hash.replace(/^#/, "")).get("token") || null;
}
