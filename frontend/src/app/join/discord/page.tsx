// 役割: 仮入会の「Discord で参加」の結果 (/join/discord)

import type { Metadata } from "next";
import Link from "next/link";
import { CircleAlert, CircleCheck, TriangleAlert } from "lucide-react";
import { alertCaution, alertError, alertVerified, btnPrimary, btnSecondary, panel } from "@/components/site/siteStyles";
import { type JoinDiscordResult, parseJoinDiscordResult } from "@/lib/joinDiscord";

export const metadata: Metadata = {
  title: "Discord への参加 | Digitart サークル認証システム",
};

const INVITE_MAIL_GUIDE = "認証後に届いたメールの招待リンクから、Discord サーバーに参加してください。";

const RESULT_VIEWS: Record<JoinDiscordResult, { style: string; Icon: typeof CircleCheck; message: string; guide: string }> = {
  joined: {
    style: alertVerified,
    Icon: CircleCheck,
    message: "Discord サーバーに参加しました。",
    guide: "Discord を開いて、サーバーを確認してください。",
  },
  linked: {
    style: alertCaution,
    Icon: TriangleAlert,
    message: "Discord サーバーに参加できませんでした。",
    guide: INVITE_MAIL_GUIDE,
  },
  failed: {
    style: alertError,
    Icon: CircleAlert,
    message: "Discord での参加を完了できませんでした。",
    guide: INVITE_MAIL_GUIDE,
  },
  email_required: {
    style: alertError,
    Icon: CircleAlert,
    message: "Discord アカウントにメールアドレスが登録されていないため、この方法では参加できません。",
    guide: INVITE_MAIL_GUIDE,
  },
};

type JoinDiscordPageProps = {
  searchParams: Promise<{ result?: string | string[] }>;
};

export default async function JoinDiscordPage({ searchParams }: JoinDiscordPageProps) {
  const result = parseJoinDiscordResult((await searchParams).result);
  const { style, Icon, message, guide } = RESULT_VIEWS[result];

  return (
    <main className="mx-auto w-full max-w-6xl px-6 pt-12 pb-18">
      <div className="mx-auto flex max-w-xl flex-col gap-7">
        <h1 className="text-3xl leading-snug font-bold">Discord への参加</h1>
        <div className={`${panel} flex flex-col gap-5`}>
          <div role={result === "joined" ? "status" : "alert"} className={style}>
            <Icon className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
            {message}
          </div>
          <p className="text-body text-slate-700">{guide}</p>
          <div className="flex flex-col gap-3 sm:flex-row">
            <Link href="/join" className={btnPrimary}>
              入会手続きへ
            </Link>
            {result !== "joined" && (
              <Link href="/contact" className={btnSecondary}>
                お問い合わせ
              </Link>
            )}
          </div>
        </div>
      </div>
    </main>
  );
}
