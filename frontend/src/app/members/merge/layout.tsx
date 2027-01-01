// 役割: /members/merge のタイトル（管理者の判定と共通の枠は、上の /members の layout が行う）

import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "アカウントの統合 | Digitart サークル認証システム",
};

export default function MergeLayout({ children }: { children: React.ReactNode }) {
  return children;
}
