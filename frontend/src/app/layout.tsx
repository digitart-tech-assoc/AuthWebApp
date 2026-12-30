import type { Metadata } from "next";
import { isAuthRequired } from "@/lib/authRequired";
import { createSupabaseServer } from "@/lib/supabase";
import { Geist, Geist_Mono } from "next/font/google";
import Link from "next/link";
import DevRoleSwitcher from "@/components/dev/DevRoleSwitcher";
import HideOnPath from "@/components/HideOnPath";
import "./globals.css";

const geistSans = Geist({
  variable: "--font-geist-sans",
  subsets: ["latin"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

/** 刷新済みの画面のパス。旧ヘッダーを出さない */
const REFRESHED_PATHS = [
  "/contact",
  "/join/discord",
  "/join/form/aoyama-student",
  "/join/form/other",
  "/join/form/prospective-student",
  "/join/member",
  "/login",
  "/members",
  "/non-member",
  "/privacy",
  "/profile",
  "/roles",
  "/sub-account",
  "/year-end",
] as const;

/** 刷新済みの画面のうち、配下の画面が別の layout で共通の枠を出すパス。このパスだけ旧ヘッダーを出さない */
const REFRESHED_EXACT_PATHS = ["/join", "/join/form"] as const;

export const metadata: Metadata = {
  title: "Digitart サークル認証システム",
  description: "Digitartサークルのメンバー認証とロール管理を行うシステム",
};

export default async function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  const authRequired = isAuthRequired();
  let user = null;
  let displayName = null;

  try {
    const supabase = await createSupabaseServer();
    const {
      data: { user: supabaseUser },
    } = await supabase.auth.getUser();
    user = supabaseUser;
    displayName =
      user?.user_metadata?.full_name ??
      user?.user_metadata?.name ??
      user?.email ??
      null;
  } catch (error) {
    // Supabase 接続エラーは無視（ユーザーなしで続行）
    if (error instanceof Error) {
      console.error("Error fetching user in RootLayout:", error.message);
    }
  }

  return (
    <html
      lang="ja"
      className={`${geistSans.variable} ${geistMono.variable} h-full antialiased`}
    >
      <body className="min-h-full flex flex-col">
        {/* 刷新済みの画面は各 layout が新しいヘッダーを出すため、旧ヘッダーを出さない（ui-design-policy.md 参照） */}
        <HideOnPath paths={REFRESHED_PATHS} exactPaths={REFRESHED_EXACT_PATHS}>
          <header className="w-full border-b border-black/10 bg-white/80 backdrop-blur">
            <div className="mx-auto flex w-full max-w-5xl items-center justify-between px-4 py-3">
              <Link href="/" className="text-sm font-semibold tracking-wide">
                Digitart サークル認証システム
              </Link>
              <div className="flex items-center gap-2">
                {user ? (
                  <>
                    {displayName && (
                      <span className="text-sm text-zinc-500">
                        {displayName}
                      </span>
                    )}
                    {/* `/` は将来整備する予定で、それまでの暫定として /join に遷移させている。整備時に見直す */}
                    <a
                      href="/auth/signout?callbackUrl=%2Fjoin"
                      className="rounded-md bg-black px-3 py-1.5 text-sm text-white hover:bg-black/80"
                    >
                      Logout
                    </a>
                  </>
                ) : authRequired ? (
                  <a
                    href="/login?callbackUrl=%2Froles"
                    className="rounded-md bg-black px-3 py-1.5 text-sm text-white hover:bg-black/80"
                  >
                    Login
                  </a>
                ) : (
                  <a
                    href="/login?callbackUrl=%2Froles"
                    className="rounded-md border border-black/15 px-3 py-1.5 text-sm hover:bg-black/5"
                  >
                    Login
                  </a>
                )}
              </div>
            </div>
          </header>
        </HideOnPath>
        {children}
        {process.env.NODE_ENV === "development" && <DevRoleSwitcher />}
      </body>
    </html>
  );
}

