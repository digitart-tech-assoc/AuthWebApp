// 役割: メール認証の完了後に、Discord サーバーへの参加を案内する

"use client";

import { useState } from "react";
import { ArrowUpRight } from "lucide-react";
import DiscordMark from "@/components/site/DiscordMark";
import { btnDiscord, btnSecondary } from "@/components/site/siteStyles";

type InvitePanelProps = {
  /** 1 回限りの招待リンク。発行できなかったときは null */
  inviteUrl: string | null;
  /** 「Discord で参加」で、申請と Discord アカウントを結び付けるトークン。ないときは招待リンクだけを案内する */
  linkToken: string | null;
};

export default function InvitePanel({ inviteUrl, linkToken }: InvitePanelProps) {
  const [copyStatus, setCopyStatus] = useState<string | null>(null);

  async function handleCopy(url: string) {
    try {
      await navigator.clipboard.writeText(url);
      setCopyStatus("コピーしました");
    } catch {
      setCopyStatus("コピーに失敗しました");
    }
    setTimeout(() => setCopyStatus(null), 2000);
  }

  return (
    <section className="rounded-lg border border-slate-200" aria-labelledby="invite-title">
      <div className="flex flex-col gap-5 p-5">
        <div className="flex items-center gap-4">
          <span className="flex size-12 shrink-0 items-center justify-center rounded-lg bg-[#5865F2] text-white">
            <DiscordMark className="size-7" />
          </span>
          <div className="flex min-w-0 flex-col gap-1">
            <h3 id="invite-title" className="text-base font-bold">
              最後に、Discord に参加しましょう
            </h3>
            <p className="text-sm leading-relaxed text-slate-700">
              {linkToken
                ? "下のボタンを押し、Discord の画面で許可すると、サーバーに参加できます。"
                : "下のボタンからサーバーに参加してください。"}
            </p>
          </div>
        </div>
        {linkToken ? (
          // トークンを URL に残さないよう、フォームで送る
          <form action="/auth/login/discord/join" method="post">
            <input type="hidden" name="link_token" value={linkToken} />
            <button type="submit" className={`${btnDiscord} w-full`}>
              Discord で参加
            </button>
          </form>
        ) : (
          inviteUrl && (
            <a href={inviteUrl} target="_blank" rel="noreferrer" className={`${btnDiscord} w-full`}>
              Discord サーバーに参加する
              <ArrowUpRight className="size-4" aria-hidden="true" />
            </a>
          )
        )}
      </div>

      {inviteUrl && (
        <div className="flex flex-col gap-3 border-t border-slate-200 bg-slate-50 p-5">
          <p className="text-xs leading-relaxed text-slate-700">
            {linkToken && "うまくいかないときや、あとで参加するときは、招待リンクを使ってください。"}
            招待リンクは 1 回だけ使え、7 日間で期限が切れます。
            {!linkToken && "あとで参加する場合は、閉じる前にリンクをコピーしてください。"}
          </p>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <span className="min-w-0 font-mono text-xs break-all text-slate-700">{inviteUrl}</span>
            <button type="button" onClick={() => void handleCopy(inviteUrl)} className={btnSecondary}>
              <span aria-live="polite">{copyStatus ?? "リンクをコピー"}</span>
            </button>
          </div>
        </div>
      )}
    </section>
  );
}
