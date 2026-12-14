"use client";

import { usePathname } from "next/navigation";

type HideOnPathProps = {
  /** 非表示にするパス。配下のパスも対象になる */
  path: string;
  children: React.ReactNode;
};

/** 指定したパスでは children を表示しない。共通ヘッダーを独自ヘッダーに置き換える画面で使う */
export default function HideOnPath({ path, children }: HideOnPathProps) {
  const pathname = usePathname();
  if (pathname === path || pathname.startsWith(`${path}/`)) return null;
  return children;
}
