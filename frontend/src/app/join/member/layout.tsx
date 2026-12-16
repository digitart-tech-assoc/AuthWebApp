// 役割: /join/member のレイアウト（刷新済み画面の共通の枠）

import type { Metadata } from "next";
import SiteShell from "@/components/site/SiteShell";

export const metadata: Metadata = {
  title: "本入会フォーム | Digitart サークル認証システム",
};

export default function JoinMemberLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <SiteShell current="join">{children}</SiteShell>;
}
