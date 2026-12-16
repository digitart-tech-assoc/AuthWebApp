import type { NextRequest } from "next/server";

export function getBaseUrl(request: NextRequest) {
  const origin = new URL(request.url).origin;
  const envBase = process.env.NEXT_PUBLIC_SITE_URL ?? process.env.FRONTEND_ORIGIN ?? origin;
  // replace host 0.0.0.0 with 127.0.0.1 when present (dev normalization)
  const normalized = envBase.replace(/0\.0\.0\.0/g, "127.0.0.1");
  return normalized.replace(/\/+$/, "");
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
