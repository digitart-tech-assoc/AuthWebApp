// 役割: 仮入会の「Discord で参加」の開始 (/auth/login/discord/join)

import { createSupabaseRouteClient } from "@/lib/supabaseRoute";
import { getBaseUrl, getOAuthCallbackUrl, isSameOriginPost } from "@/lib/url";
import {
    JOIN_DISCORD_PATH,
    JOIN_LINK_COOKIE,
    JOIN_LINK_COOKIE_MAX_AGE,
    JOIN_LINK_COOKIE_PATH,
    joinDiscordResultPath,
} from "@/lib/joinDiscord";
import { NextResponse } from "next/server";
import type { NextRequest } from "next/server";

/** フォームの送信（POST）への応答なので、303 で GET に変えて転送する */
const SEE_OTHER = 303;

export async function POST(request: NextRequest) {
    const base = getBaseUrl(request);
    const failed = () => NextResponse.redirect(`${base}${joinDiscordResultPath("failed")}`, SEE_OTHER);

    // ほかのサイトから、他人の申請のトークンで認可を始めさせられないようにする
    if (!isSameOriginPost(request.headers)) return failed();
    const linkToken = (await request.formData()).get("link_token");
    if (typeof linkToken !== "string" || !linkToken) return failed();

    const { supabase, applyCookies } = createSupabaseRouteClient(request);
    const { data, error } = await supabase.auth.signInWithOAuth({
        provider: "discord",
        options: {
            redirectTo: `${getOAuthCallbackUrl(request)}?next=${encodeURIComponent(JOIN_DISCORD_PATH)}`,
            // サーバーに追加する許可は、この経路だけで求める（通常のログインでは求めない）
            scopes: "guilds.join",
        },
    });
    if (error || !data.url) return failed();

    const response = applyCookies(NextResponse.redirect(data.url, SEE_OTHER));
    response.cookies.set(JOIN_LINK_COOKIE, linkToken, {
        httpOnly: true,
        secure: base.startsWith("https://"),
        // Discord から戻るとき（別サイトからの GET の遷移）にも送られるようにする
        sameSite: "lax",
        path: JOIN_LINK_COOKIE_PATH,
        maxAge: JOIN_LINK_COOKIE_MAX_AGE,
    });
    return response;
}
