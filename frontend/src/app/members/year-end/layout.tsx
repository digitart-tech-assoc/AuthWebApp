// 役割: /members/year-end のタイトル（管理者の判定と共通の枠は、上の /members の layout が行う）

import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "進級・卒業の確認 | Digitart サークル認証システム",
};

export default function YearEndLayout({ children }: { children: React.ReactNode }) {
  return children;
}
