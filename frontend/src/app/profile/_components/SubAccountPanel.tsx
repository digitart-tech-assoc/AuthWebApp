// 役割: 紐づくサブアカウントの一覧と、招待リンクの発行

"use client";

import { useState } from "react";
import { CircleAlert } from "lucide-react";
import { createSubAccountInvite } from "@/actions/subAccounts";
import { buildInviteUrl } from "@/app/sub-account/_components/inviteLink";
import { alertError, btnPrimary, btnSecondary, panel, panelTitle } from "@/components/site/siteStyles";
import type { SubAccountList } from "@/types/subAccount";

const ISSUE_FAILED_MESSAGE = "招待リンクを発行できませんでした。時間をおいて再度お試しください。";

type Invite = { url: string; expiresAt: string };

function InviteLink({ invite }: { invite: Invite }) {
  const [copyStatus, setCopyStatus] = useState<string | null>(null);

  async function handleCopy() {
    try {
      await navigator.clipboard.writeText(invite.url);
      setCopyStatus("コピーしました");
    } catch {
      setCopyStatus("コピーに失敗しました");
    }
    setTimeout(() => setCopyStatus(null), 2000);
  }

  const expiresAt = new Date(invite.expiresAt).toLocaleTimeString("ja-JP", { hour: "2-digit", minute: "2-digit" });
  return (
    <div className="flex flex-col gap-3 rounded-md border border-slate-200 bg-slate-50 p-4">
      <p className="text-sm leading-relaxed text-slate-700">
        サブアカウントでこのリンクを開いてください。1 回だけ使え、{expiresAt} に期限が切れます。
      </p>
      <span className="font-mono text-xs break-all text-slate-700">{invite.url}</span>
      <button type="button" onClick={() => void handleCopy()} className={`${btnSecondary} self-start`}>
        <span aria-live="polite">{copyStatus ?? "リンクをコピー"}</span>
      </button>
    </div>
  );
}

export default function SubAccountPanel({ list }: { list: SubAccountList }) {
  const [invite, setInvite] = useState<Invite | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isIssuing, setIsIssuing] = useState(false);

  async function handleInvite() {
    setIsIssuing(true);
    setError(null);
    try {
      const result = await createSubAccountInvite();
      if (result.ok) {
        setInvite({ url: buildInviteUrl(window.location.origin, result.data.token), expiresAt: result.data.expires_at });
      } else {
        setError(result.error);
      }
    } catch {
      setError(ISSUE_FAILED_MESSAGE);
    } finally {
      setIsIssuing(false);
    }
  }

  return (
    <section className={`${panel} flex flex-col gap-5.5 lg:col-span-2`} aria-labelledby="sub-accounts-title">
      <h2 id="sub-accounts-title" className={panelTitle}>
        サブアカウント
      </h2>

      {list.sub_accounts.length > 0 ? (
        <ul className="divide-y divide-slate-200 rounded-md border border-slate-200">
          {list.sub_accounts.map((account) => (
            <li key={account.discord_id} className="flex min-h-11 flex-wrap items-center gap-x-3 px-4 py-2.5 text-sm">
              <span className="min-w-0 font-semibold break-all">
                {account.display_name ?? account.username ?? `Discord ID: ${account.discord_id}`}
              </span>
              {/* 登録してからサーバーに参加するまでは、名前が分からない */}
              {!account.display_name && !account.username && (
                <span className="text-xs text-slate-600">サーバーに未参加の可能性があります</span>
              )}
              {account.username && <span className="font-mono text-xs text-slate-600">@{account.username}</span>}
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-sm text-slate-700">登録しているサブアカウントはありません。</p>
      )}

      {error && (
        <div role="alert" className={alertError}>
          <CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          {error}
        </div>
      )}
      {invite && <InviteLink key={invite.url} invite={invite} />}
      {list.can_invite && !invite && (
        <button type="button" onClick={() => void handleInvite()} disabled={isIssuing} className={`${btnPrimary} self-start`}>
          {isIssuing ? "発行中…" : "サブアカを招待"}
        </button>
      )}
    </section>
  );
}
