// 役割: /sub-account のレイアウト（刷新済み画面の共通の枠）

import SiteShell from "@/components/site/SiteShell";

export default function SubAccountLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <SiteShell>{children}</SiteShell>;
}
