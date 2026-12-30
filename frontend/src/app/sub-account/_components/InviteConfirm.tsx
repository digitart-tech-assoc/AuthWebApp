// 役割: 招待リンクを開いた人に、ログイン・確認・登録の結果を順に表示する

"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { CircleAlert, CircleCheck } from "lucide-react";
import { type InviteResult, acceptSubAccountInvite, previewSubAccountInvite } from "@/actions/subAccounts";
import DiscordMark from "@/components/site/DiscordMark";
import PrivacyConsentNotice from "@/components/site/PrivacyConsentNotice";
import { alertCaution, alertError, alertVerified, btnDiscord, btnPrimary, btnSecondary } from "@/components/site/siteStyles";
import { inviteErrorAction, inviteErrorMessage } from "@/lib/subAccountMessages";
import type { SubAccountInvitePreview, SubAccountRegistration } from "@/types/subAccount";
import { SUB_ACCOUNT_PATH, tokenFromHash } from "./inviteLink";

const STORAGE_KEY = "sub-account-invite";
const LOGIN_URL = `/auth/login/discord?callbackUrl=${encodeURIComponent(SUB_ACCOUNT_PATH)}`;
const SWITCH_URL = `/auth/signout?callbackUrl=${encodeURIComponent(SUB_ACCOUNT_PATH)}`;

/** URL のトークンを、ログインから戻るまで残るようにこのタブへ保存し、URL からは消す */
function takeToken(): string | null {
  const token = tokenFromHash(window.location.hash);
  if (!token) return sessionStorage.getItem(STORAGE_KEY);
  sessionStorage.setItem(STORAGE_KEY, token);
  window.history.replaceState(null, "", SUB_ACCOUNT_PATH);
  return token;
}

type View =
  | { kind: "loading" }
  | { kind: "no-token" }
  | { kind: "login" }
  | { kind: "error"; code: string | null; message: string }
  | { kind: "confirm"; token: string; preview: SubAccountInvitePreview }
  | { kind: "done"; token: string; result: SubAccountRegistration };

function errorView(result: { code: string | null; error: string }): View {
  return { kind: "error", code: result.code, message: result.error };
}

async function safely<T>(call: Promise<InviteResult<T>>): Promise<InviteResult<T>> {
  try {
    return await call;
  } catch {
    // Server Action 自体を呼べなかった（通信エラーなど）
    return { ok: false, code: null, error: inviteErrorMessage(0, null) };
  }
}

async function loadView(isLoggedIn: boolean): Promise<View> {
  const token = takeToken();
  if (!token) return { kind: "no-token" };
  if (!isLoggedIn) return { kind: "login" };
  const result = await safely(previewSubAccountInvite(token));
  return result.ok ? { kind: "confirm", token, preview: result.data } : errorView(result);
}

function LoginButton() {
  return (
    <a href={LOGIN_URL} className={btnDiscord}>
      <DiscordMark className="size-5 shrink-0" />
      Discord でログイン
    </a>
  );
}

function SwitchAccount() {
  return (
    <div className="flex flex-col gap-4 text-sm leading-relaxed text-slate-700">
      <ol className="flex list-decimal flex-col gap-1 pl-5">
        <li>
          ブラウザで{" "}
          <a href="https://discord.com/app" target="_blank" rel="noreferrer" className="underline underline-offset-2">
            Discord
          </a>{" "}
          を開き、サブアカウントに切り替える
        </li>
        <li>この画面に戻り、下のボタンを押してログインし直す</li>
      </ol>
      <a href={SWITCH_URL} className={btnSecondary}>
        ログアウトして切り替える
      </a>
    </div>
  );
}

function Done({ result, onRetry, isBusy }: { result: SubAccountRegistration; onRetry: () => void; isBusy: boolean }) {
  const needsRetry = !result.discord_invite_url && !result.roles_synced;
  return (
    <>
      <div role="status" className={alertVerified}>
        <CircleCheck className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
        サブアカウントとして登録しました。
      </div>
      {result.discord_invite_url && (
        <>
          <p className="text-sm leading-relaxed text-slate-700">
            続けて Discord サーバーに参加してください。招待リンクは 1 回だけ使え、7 日間で期限が切れます。
          </p>
          <a href={result.discord_invite_url} target="_blank" rel="noreferrer" className={btnDiscord}>
            <DiscordMark className="size-5 shrink-0" />
            Discord サーバーに参加する
          </a>
        </>
      )}
      {needsRetry && (
        <>
          <p className={alertCaution}>
            <CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
            登録は完了していますが、Discord への反映に失敗しました。
          </p>
          <button type="button" className={btnPrimary} onClick={onRetry} disabled={isBusy}>
            {isBusy ? "反映中…" : "もう一度反映する"}
          </button>
        </>
      )}
      <Link href="/roles" className={btnSecondary}>
        マイロールへ
      </Link>
    </>
  );
}

type InviteConfirmProps = {
  isLoggedIn: boolean;
  /** ログイン中の Discord アカウントの名前。取得できなければ null */
  accountName: string | null;
};

export default function InviteConfirm({ isLoggedIn, accountName }: InviteConfirmProps) {
  const [view, setView] = useState<View>({ kind: "loading" });
  const [isBusy, setIsBusy] = useState(false);

  useEffect(() => {
    let active = true;
    const load = () =>
      loadView(isLoggedIn).then((next) => {
        if (active) setView(next);
      });
    void load();
    // 開いたままのタブで、別の招待リンクを開いたとき
    window.addEventListener("hashchange", load);
    return () => {
      active = false;
      window.removeEventListener("hashchange", load);
    };
  }, [isLoggedIn]);

  async function accept(token: string) {
    setIsBusy(true);
    const result = await safely(acceptSubAccountInvite(token));
    setView(result.ok ? { kind: "done", token, result: result.data } : errorView(result));
    setIsBusy(false);
  }

  async function retry() {
    setIsBusy(true);
    setView(await loadView(isLoggedIn));
    setIsBusy(false);
  }

  if (view.kind === "loading") {
    return (
      <p role="status" className="text-sm text-slate-600">
        招待を確認しています…
      </p>
    );
  }

  if (view.kind === "no-token") {
    return <p className="text-body text-slate-700">招待リンクをもう一度開いてください。</p>;
  }

  if (view.kind === "login") {
    return (
      <>
        <p className="text-body text-slate-700">サブアカウントにする Discord アカウントでログインしてください。</p>
        <LoginButton />
        <PrivacyConsentNotice action="ログイン" />
      </>
    );
  }

  if (view.kind === "error") {
    const action = inviteErrorAction(view.code);
    return (
      <>
        <div role="alert" className={action === "switch-guide" ? alertCaution : alertError}>
          <CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          {view.message}
        </div>
        {action === "switch-guide" && <SwitchAccount />}
        {action === "switch" && (
          <a href={SWITCH_URL} className={btnSecondary}>
            別のアカウントでログインする
          </a>
        )}
        {action === "login" && <LoginButton />}
        {action === "retry" && (
          <button type="button" className={btnPrimary} onClick={() => void retry()} disabled={isBusy}>
            {isBusy ? "確認中…" : "もう一度試す"}
          </button>
        )}
      </>
    );
  }

  if (view.kind === "done") {
    return <Done result={view.result} isBusy={isBusy} onRetry={() => void accept(view.token)} />;
  }

  const { issuer, expires_at, registered } = view.preview;
  const rows = [
    { label: "招待した人", value: issuer.display_name ?? issuer.username ?? "名前を取得できませんでした" },
    { label: "登録するアカウント", value: accountName ?? "ログイン中のアカウント" },
    ...(registered
      ? []
      : [{
          label: "有効期限",
          value: new Date(expires_at).toLocaleString("ja-JP", { dateStyle: "short", timeStyle: "short" }),
        }]),
  ];
  return (
    <>
      <dl className="flex flex-col gap-3 text-sm">
        {rows.map((row) => (
          <div key={row.label} className="flex flex-wrap justify-between gap-x-4 gap-y-1">
            <dt className="text-slate-600">{row.label}</dt>
            <dd className="min-w-0 font-semibold break-all">{row.value}</dd>
          </div>
        ))}
      </dl>
      <button type="button" className={btnPrimary} onClick={() => void accept(view.token)} disabled={isBusy}>
        {isBusy ? "登録中…" : registered ? "登録の結果を確認する" : "サブアカウントとして登録する"}
      </button>
      {!registered && (
        <a href={SWITCH_URL} className={btnSecondary}>
          別のアカウントでログインする
        </a>
      )}
    </>
  );
}
