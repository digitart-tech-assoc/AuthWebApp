// 役割: サインアウト (/auth/signout)

import { createSupabaseRouteClient } from "@/lib/supabaseRoute";
import { getBaseUrl, resolveSameSiteUrl } from "@/lib/url";
import { NextResponse } from "next/server";
import type { NextRequest } from "next/server";

export async function GET(request: NextRequest) {
    const { searchParams } = new URL(request.url);
    const callbackUrl = searchParams.get("callbackUrl") ?? "/";
    const { supabase, applyCookies } = createSupabaseRouteClient(request);

    await supabase.auth.signOut();
    const base = getBaseUrl(request);
    // 外部サイトを指す callbackUrl には転送せず、既定の遷移先に戻す
    return applyCookies(NextResponse.redirect(resolveSameSiteUrl(callbackUrl, base) ?? `${base}/`));
}
