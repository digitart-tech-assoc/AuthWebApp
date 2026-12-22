// 役割: /non-member のレイアウト（刷新済み画面の共通の枠）

import SiteShell from "@/components/site/SiteShell";

export default function NonMemberLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <SiteShell>{children}</SiteShell>;
}
