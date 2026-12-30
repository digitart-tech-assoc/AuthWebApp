// 役割: 仮入会の「Discord で参加」（申請と Discord アカウントの結び付け。#347）

import { fetchBackend } from "./backendFetch";

/** 認可の後の行き先。/auth/callback は、next がこのパスのときに結び付けを行う */
export const JOIN_DISCORD_PATH = "/join/discord";

/** 認可のあいだ、結び付け用のトークンを持っておく Cookie。/auth 以外には送らない */
export const JOIN_LINK_COOKIE = "join-link";
export const JOIN_LINK_COOKIE_PATH = "/auth";
/** トークンの有効期限（Backend の JOIN_LINK_TOKEN_EXPIRY_MINUTES）と同じ 15 分 */
export const JOIN_LINK_COOKIE_MAX_AGE = 15 * 60;

/**
 * joined: 結び付けてサーバーに参加した / linked: 結び付けたが参加できなかった /
 * failed: 結び付けられなかった / email_required: Discord にメールアドレスがない
 */
export type JoinDiscordResult = "joined" | "linked" | "failed" | "email_required";

const RESULTS: readonly JoinDiscordResult[] = ["joined", "linked", "failed", "email_required"];

export function joinDiscordResultPath(result: JoinDiscordResult): string {
  return `${JOIN_DISCORD_PATH}?result=${result}`;
}

/** クエリの値を結果として読む。知らない値は failed とする */
export function parseJoinDiscordResult(value: unknown): JoinDiscordResult {
  return RESULTS.find((result) => result === value) ?? "failed";
}

/** Backend に結び付けとサーバーへの追加を依頼する。トークンはここで渡すだけで、保存もログ出力もしない */
export async function linkJoinRequest(
  accessToken: string,
  linkToken: string,
  providerToken: string,
): Promise<JoinDiscordResult> {
  try {
    const response = await fetchBackend("/api/v1/join/discord", {
      method: "POST",
      headers: { Authorization: `Bearer ${accessToken}`, "Content-Type": "application/json" },
      body: JSON.stringify({ link_token: linkToken, provider_token: providerToken }),
      cache: "no-store",
    });
    if (!response.ok) return "failed";
    const { joined } = (await response.json()) as { joined: boolean };
    return joined ? "joined" : "linked";
  } catch {
    return "failed";
  }
}
