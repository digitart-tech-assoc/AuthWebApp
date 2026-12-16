// 役割: Supabase OAuth コールバック処理 (/auth/callback)

import { createSupabaseRouteClient } from "@/lib/supabaseRoute";
import { getBaseUrl, resolveSameSiteUrl } from "@/lib/url";
import { hasMemberPrivilege } from "@/lib/permissions";
import { NextResponse } from "next/server";
import type { NextRequest } from "next/server";

const BACKEND_URL = process.env.BACKEND_URL ?? "http://localhost:8000";

type AuthMeResponse = {
    app_role?: string;
};

const LOGIN_ERROR_DISCORD_EMAIL_REQUIRED = "discord_email_required";

async function resolvePostSignInPath(accessToken: string) {
    try {
        const meRes = await fetch(`${BACKEND_URL}/api/v1/auth/me`, {
            headers: { Authorization: `Bearer ${accessToken}` },
            cache: "no-store",
        });

        if (meRes.ok) {
            const me = (await meRes.json()) as AuthMeResponse;
            if (hasMemberPrivilege(me.app_role)) {
                return "/roles";
            }
            if (me.app_role === "pre_member") {
                return "/join";
            }
        }

        return "/non-member";
    } catch {
        return "/non-member";
    }
}

export async function GET(request: NextRequest) {
    const { searchParams } = new URL(request.url);
    const code = searchParams.get("code");
    const requestedNext = searchParams.get("next") ?? "/roles";
    const base = getBaseUrl(request);
    // 外部サイトを指す next には転送せず、既定の遷移先に戻す
    const next = resolveSameSiteUrl(requestedNext, base) ? requestedNext : "/roles";

    if (code) {
        const { supabase, applyCookies } = createSupabaseRouteClient(request);

        const { error } = await supabase.auth.exchangeCodeForSession(code);
        if (!error) {
            const {
                data: { session },
            } = await supabase.auth.getSession();
            const {
                data: { user },
            } = await supabase.auth.getUser();

            if (!user?.email) {
                return applyCookies(
                    NextResponse.redirect(`${base}/login?error=${LOGIN_ERROR_DISCORD_EMAIL_REQUIRED}`)
                );
            }

            const accessToken = session?.access_token?.trim();
            const postSignInPath = accessToken
                ? await resolvePostSignInPath(accessToken)
                : "/login?error=auth_callback_error";

            const needsAccessGate = next === "/roles" || next.startsWith("/roles/") || next === "/admin" || next.startsWith("/admin/");
            const relativePath = needsAccessGate ? postSignInPath : next;
            const absoluteUrl = new URL(relativePath, base).toString();
            return applyCookies(NextResponse.redirect(absoluteUrl));
        }
    }

    return NextResponse.redirect(`${base}/login?error=auth_callback_error`);
}
