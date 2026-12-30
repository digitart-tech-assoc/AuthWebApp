import type { NextRequest } from "next/server";

export function getBaseUrl(request: NextRequest) {
  const origin = new URL(request.url).origin;
  const envBase = process.env.NEXT_PUBLIC_SITE_URL ?? process.env.FRONTEND_ORIGIN ?? origin;
  // replace host 0.0.0.0 with 127.0.0.1 when present (dev normalization)
  const normalized = envBase.replace(/0\.0\.0\.0/g, "127.0.0.1");
  return normalized.replace(/\/+$/, "");
}

/** Discord の認可の後に戻る URL。NEXT_PUBLIC_SUPABASE_REDIRECT_URL で上書きできる（開発／本番で使い分けるため） */
export function getOAuthCallbackUrl(request: NextRequest): string {
  const envRedirect = process.env.NEXT_PUBLIC_SUPABASE_REDIRECT_URL?.trim().replace(/\/+$/, "");
  if (!envRedirect) return `${getBaseUrl(request)}/auth/callback`;
  // 環境変数がベース URL のみ（/auth/callback を含まない）だった場合は付与
  return envRedirect.includes("/auth/callback") ? envRedirect : `${envRedirect}/auth/callback`;
}

/** 自サイトの画面から送られた POST か（ほかのサイトのフォームからの送信を拒否するため） */
export function isSameOriginPost(headers: Headers): boolean {
  const origin = headers.get("origin");
  const host = headers.get("x-forwarded-host") ?? headers.get("host");
  if (!origin || !host) return false;
  try {
    return new URL(origin).host === host;
  } catch {
    return false;
  }
}

/**
 * クエリパラメータで受け取った遷移先が、自サイト内のパスなら絶対 URL を、そうでなければ null を返す。
 * `//host` や `/\host` は「/」で始まっていても外部サイトになるため、文字列ではなく URL として解釈した結果で判定する。
 */
export function resolveSameSiteUrl(path: string, base: string): string | null {
  if (!path.startsWith("/")) return null;
  try {
    const url = new URL(path, base);
    return url.origin === new URL(base).origin ? url.toString() : null;
  } catch {
    return null;
  }
}
