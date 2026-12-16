// 役割: /contact のレイアウト（刷新済み画面の共通の枠）

import SiteShell from "@/components/site/SiteShell";

export default function ContactLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <SiteShell current="contact">{children}</SiteShell>;
}
