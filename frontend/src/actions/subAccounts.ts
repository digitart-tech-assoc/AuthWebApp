"use server";

import { getBackendAuthorizationHeader } from "@/lib/backendAuth";
import { backendFetch } from "@/lib/backendFetch";
import { type ActionResult, type StatusMessages, messageForStatus } from "@/lib/errorMessages";
import {
  NOT_CONFIGURED,
  NOT_CONFIGURED_MESSAGE,
  SESSION_EXPIRED,
  errorCode,
  inviteErrorMessage,
} from "@/lib/subAccountMessages";
import type { SubAccountInvite, SubAccountInvitePreview, SubAccountList, SubAccountRegistration } from "@/types/subAccount";

/** 招待の確認・登録の結果。code は画面の出し分けに使う */
export type InviteResult<T> = { ok: true; data: T } | { ok: false; code: string | null; error: string };

const CREATE_INVITE_ERROR_MESSAGES: StatusMessages = {
  401: "ログインの有効期限が切れました。再度ログインしてください。",
  403: "サブアカウントを招待できるのは、メンバーと OB/OG だけです。",
  409: "サブアカウントの数が上限に達しています。ページを読み込み直してください。",
  429: "発行の回数が上限に達しました。しばらく時間をおいてから再度お試しください。",
  default: "招待リンクを発行できませんでした。時間をおいて再度お試しください。",
};

/** Backend を呼ぶ。未ログイン・通信エラーのときは null を返す */
async function callSubAccountApi(path: string, method: "GET" | "POST", body?: object): Promise<Response | null> {
  const authorization = await getBackendAuthorizationHeader();
  if (!authorization) return null;
  try {
    return await backendFetch(`/api/v1/sub-accounts${path}`, {
      method,
      headers: { Authorization: authorization, "Content-Type": "application/json" },
      body: body && JSON.stringify(body),
      cache: "no-store",
    });
  } catch {
    return null;
  }
}

/** 自分に紐づくサブアカウントを取得する。取得できなければ null を返す */
export async function getSubAccounts(): Promise<SubAccountList | null> {
  const response = await callSubAccountApi("", "GET");
  return response?.ok ? response.json() : null;
}

export async function createSubAccountInvite(): Promise<ActionResult<SubAccountInvite>> {
  const response = await callSubAccountApi("/invites", "POST");
  if (!response?.ok) {
    const code = errorCode(await response?.json().catch(() => null));
    if (code === NOT_CONFIGURED) return { ok: false, error: NOT_CONFIGURED_MESSAGE };
    return { ok: false, error: messageForStatus(response?.status ?? 0, CREATE_INVITE_ERROR_MESSAGES) };
  }
  return { ok: true, data: await response.json() };
}

async function postInvite<T>(path: string, token: string): Promise<InviteResult<T>> {
  const response = await callSubAccountApi(path, "POST", { token });
  if (!response?.ok) {
    const code = errorCode(await response?.json().catch(() => null));
    const status = response?.status ?? 0;
    return { ok: false, code: code ?? (status === 401 ? SESSION_EXPIRED : null), error: inviteErrorMessage(status, code) };
  }
  return { ok: true, data: await response.json() };
}

export async function previewSubAccountInvite(token: string): Promise<InviteResult<SubAccountInvitePreview>> {
  return postInvite("/invites/preview", token);
}

export async function acceptSubAccountInvite(token: string): Promise<InviteResult<SubAccountRegistration>> {
  return postInvite("/invites/accept", token);
}
