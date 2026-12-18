// 役割: /join/form/other のレイアウト（刷新済み画面の共通の枠）

import SiteShell from "@/components/site/SiteShell";

export default function OtherApplicantFormLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <SiteShell current="join">{children}</SiteShell>;
}
