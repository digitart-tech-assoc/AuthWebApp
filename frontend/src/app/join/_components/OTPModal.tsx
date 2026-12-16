"use client";

import React, { useState, useEffect, useRef } from "react";
import OTPInput from "@/components/OTPInput";
import { displayMessage } from "@/lib/errorMessages";
import { requestOtp, verifyOtp } from "@/lib/join";
import { CircleAlert, CircleCheck, LoaderCircle } from "lucide-react";
import StepLabel from "@/components/site/StepLabel";
import { alertError, alertVerified, btnPrimary, btnSecondary, textLink } from "@/components/site/siteStyles";
import UniversityMailNotice from "./UniversityMailNotice";

const infoText = "text-sm leading-relaxed text-slate-700";
const progressText = "flex items-center gap-2 text-sm text-slate-700";
const spinner = "size-4 animate-spin";
const actions = "flex flex-wrap items-center justify-between gap-3 pt-1";

type Props = {
  email: string;
  name: string;
  formType: string;
  metadata?: Record<string, unknown>;
  onClose?: () => void;
  autoSend?: boolean;
};

export default function OTPModal({ email, name, formType, metadata, onClose, autoSend }: Props) {
  const [joinId, setJoinId] = useState<string | null>(null);
  const [status, setStatus] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [inviteUrl, setInviteUrl] = useState<string | null>(null);
  const [resendSeconds, setResendSeconds] = useState<number>(0);
  const [copyStatus, setCopyStatus] = useState<string | null>(null);
  const autoSendRef = useRef(false);
  const modalRef = useRef<HTMLDivElement | null>(null);
  const isBusy = status === "sending" || status === "verifying";

  async function sendOtp() {
    setError(null);
    setStatus("sending");
    try {
      const res = await requestOtp({ email, confirm_email: email, name, form_type: formType, metadata });
      setJoinId(res.id);
      setStatus("sent");
      // start resend cooldown
      setResendSeconds(30);
    } catch (e: unknown) {
      setError(displayMessage(e, "認証コードの送信に失敗しました。時間をおいて再度お試しください。"));
      setStatus(null);
    }
  }

  useEffect(() => {
    if (autoSend && status === null && !autoSendRef.current) {
      autoSendRef.current = true;
      void sendOtp();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function handleComplete(code: string) {
    if (!joinId) return setError("No join id");
    setError(null);
    setStatus("verifying");
    try {
      const res = await verifyOtp(joinId, code);
      setInviteUrl(res.discord_invite_url ?? null);
      setStatus("verified");
    } catch (e: unknown) {
      setError(displayMessage(e, "認証に失敗しました。時間をおいて再度お試しください。"));
      setStatus("sent");
    }
  }

  // countdown for resend button
  useEffect(() => {
    if (resendSeconds <= 0) return;
    const t = setInterval(() => setResendSeconds((s) => Math.max(0, s - 1)), 1000);
    return () => clearInterval(t);
  }, [resendSeconds]);

  // focus modal and handle Esc to close
  useEffect(() => {
    const prev = document.activeElement as HTMLElement | null;
    modalRef.current?.focus();
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") onClose?.();
    }
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
      prev?.focus();
    };
  }, [onClose]);

  // copy feedback
  const handleCopy = async (text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopyStatus("コピーしました");
      setTimeout(() => setCopyStatus(null), 2000);
    } catch {
      setCopyStatus("コピーに失敗しました");
      setTimeout(() => setCopyStatus(null), 2000);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
      <div
        className="max-h-full w-full max-w-lg overflow-y-auto rounded-lg border border-slate-200 bg-white p-6 text-heading shadow-xl focus:outline-none sm:p-8"
        ref={modalRef}
        tabIndex={-1}
        role="dialog"
        aria-modal="true"
        aria-label="メール認証ダイアログ"
      >
        <div className="flex flex-col gap-2 border-b border-slate-200 pb-5">
          <StepLabel current={2} total={2} label="メール認証" />
          <h2 className="text-lg font-bold">メール認証コードの送信</h2>
          <p className="text-sm break-all text-slate-700">送信先: {email}</p>
        </div>

        <div className="flex flex-col gap-4 pt-5">
          {error && (
            <div role="alert" className={alertError}>
              <CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
              {error}
            </div>
          )}

          {status === null && (
            <div className={actions}>
              <button type="button" onClick={onClose} className={btnSecondary}>キャンセル</button>
              <button type="button" onClick={sendOtp} className={btnPrimary} disabled={isBusy}>送信</button>
            </div>
          )}

          {status === "sending" && <p role="status" className={progressText}><LoaderCircle className={spinner} aria-hidden="true" /> 送信中…</p>}

          {status === "sent" && (
            <>
              <p className={infoText}>認証コードを送信しました。メールに届いた6桁のコードを入力してください。</p>
              {formType === "aoyama-student" && <UniversityMailNotice />}
              <OTPInput onComplete={handleComplete} />
              <div className={actions}>
                <button type="button" onClick={onClose} className={btnSecondary}>閉じる</button>
                <button type="button" onClick={sendOtp} className={btnSecondary} disabled={resendSeconds > 0 || isBusy}>
                  {resendSeconds > 0 ? `再送 (${resendSeconds}s)` : "再送"}
                </button>
              </div>
            </>
          )}

          {status === "verifying" && <p role="status" className={progressText}><LoaderCircle className={spinner} aria-hidden="true" /> 確認中…</p>}

          {status === "verified" && (
            <>
              <div role="status" className={alertVerified}>
                <CircleCheck className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
                認証に成功しました。
              </div>
              {inviteUrl ? (
                <div className="flex flex-col gap-2">
                  <p className="text-sm font-semibold">Discord招待</p>
                  <div className="flex flex-wrap items-center gap-3">
                    <a href={inviteUrl} target="_blank" rel="noreferrer" className={`${textLink} min-w-0 text-sm break-all`}>{inviteUrl}</a>
                    <button type="button" onClick={() => void handleCopy(inviteUrl)} className={btnSecondary}>コピー</button>
                    <span role="status" className="text-sm text-slate-700">{copyStatus}</span>
                  </div>
                </div>
              ) : (
                <p className={infoText}>招待リンクはまもなく届きます。</p>
              )}
              <div className={actions}>
                <button type="button" onClick={onClose} className={btnSecondary}>閉じる</button>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
