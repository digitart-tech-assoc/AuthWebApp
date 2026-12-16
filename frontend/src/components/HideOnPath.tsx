"use client";

import { usePathname } from "next/navigation";

type HideOnPathProps = {
  /** 表示しないパス。配下のパスも対象になる */
  paths: readonly string[];
  /** 表示しないパス。配下のパスは対象にしない */
  exactPaths?: readonly string[];
  children: React.ReactNode;
};

/** 指定したパスでは children を表示しない。刷新済みの画面で、ルートの旧ヘッダーを出さないために使う */
export default function HideOnPath({ paths, exactPaths = [], children }: HideOnPathProps) {
  const pathname = usePathname();
  const hidden = exactPaths.includes(pathname) || paths.some((path) => pathname === path || pathname.startsWith(`${path}/`));
  return hidden ? null : children;
}
