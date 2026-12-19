// 役割: /roles のレイアウト（刷新済み画面の共通の枠）

import SiteShell from "@/components/site/SiteShell";

export default function RolesLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <SiteShell current="roles">{children}</SiteShell>;
}
