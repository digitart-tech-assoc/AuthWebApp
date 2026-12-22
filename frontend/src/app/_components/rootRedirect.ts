// 役割: ルート (/) に来たときの転送先を決める

const DEFAULT_NEXT = "/roles";

/** `code` があれば認証コールバックへ、なければ入会案内トップへ転送する */
export function resolveRootRedirect(params?: { code?: string; next?: string }): string {
  const code = params?.code?.trim();
  if (!code) {
    // `/` は将来整備する予定で、それまでの暫定として /join に遷移させている。整備時に見直す
    return "/join";
  }

  const requestedNext = params?.next ?? DEFAULT_NEXT;
  const next = requestedNext.startsWith("/") ? requestedNext : DEFAULT_NEXT;
  return `/auth/callback?code=${encodeURIComponent(code)}&next=${encodeURIComponent(next)}`;
}
