// 役割: フォーム送信・ログイン時のプライバシーポリシー同意文面

import Link from "next/link";
import { textLink } from "./siteStyles";

type PrivacyConsentNoticeProps = {
  /** 「〇〇することで、〜」の動作表記（既定: 送信） */
  action?: string;
  className?: string;
};

export default function PrivacyConsentNotice({ action = "送信", className }: PrivacyConsentNoticeProps) {
  return (
    <p className={`text-sm leading-relaxed text-slate-600${className ? ` ${className}` : ""}`}>
      {action}することで、
      {/* 入力中の内容を失わないよう別タブで開く */}
      <Link href="/privacy" target="_blank" rel="noopener noreferrer" className={`${textLink} mx-0.5 text-slate-900`}>
        プライバシーポリシー
      </Link>
      に同意したものとみなします。
    </p>
  );
}
