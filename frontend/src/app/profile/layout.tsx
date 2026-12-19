// 役割: /profile のレイアウト（刷新済み画面の共通の枠）

import SiteShell from "@/components/site/SiteShell";

export default function ProfileLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <SiteShell current="profile">{children}</SiteShell>;
}
