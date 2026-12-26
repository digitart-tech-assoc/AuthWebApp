"use client";

// 役割: 会員が学生番号を変えるときに、新しい大学メールを認証コードで確かめる（#359）

import { useEffect, useState } from "react";
import { CircleAlert } from "lucide-react";
import { sendOTP, verifyOTP } from "@/actions/studentRegistration";
import UniversityMailNotice from "@/app/join/_components/UniversityMailNotice";
import OTPInput from "@/components/OTPInput";
import ModalFrame from "@/components/site/ModalFrame";
import { alertError, btnPrimary, btnSecondary, formActions, panelTitle } from "@/components/site/siteStyles";

interface Props {
  studentNumber: string;
  name: string;
  onVerified: () => void;
  onCancel: () => void;
}

export default function VerifyNumberModal({ studentNumber, name, onVerified, onCancel }: Props) {
  // null はコードを送る前
  const [email, setEmail] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [resendCountdown, setResendCountdown] = useState(0);

  useEffect(() => {
    if (resendCountdown <= 0) return;
    const timer = setTimeout(() => setResendCountdown(resendCountdown - 1), 1000);
    return () => clearTimeout(timer);
  }, [resendCountdown]);

  const send = async () => {
    setBusy(true);
    setError(null);
    try {
      const result = await sendOTP(studentNumber, name);
      if (result.ok) {
        setEmail(result.data.email_aoyama);
        setCode("");
        setResendCountdown(60);
      } else {
        setError(result.error);
      }
    } catch {
      setError("認証コードの送信に失敗しました。時間をおいて再度お試しください。");
    } finally {
      setBusy(false);
    }
  };

  const verify = async () => {
    setBusy(true);
    setError(null);
    try {
      const result = await verifyOTP(code);
      if (result.ok) onVerified();
      else setError(result.error);
    } catch {
      setError("認証に失敗しました。時間をおいて再度お試しください。");
    } finally {
      setBusy(false);
    }
  };

  return (
    <ModalFrame labelledBy="verify-number-title">
      <div className="flex flex-col gap-5.5 overflow-y-auto p-6">
        <h2 id="verify-number-title" className={panelTitle}>
          新しい学生番号のメール認証
        </h2>
        {error && (
          <div role="alert" className={alertError}>
            <CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
            {error}
          </div>
        )}
        {email === null ? (
          <p className="text-sm leading-relaxed text-slate-700">
            学生番号を変更するには、新しい学生番号の大学メールでの認証が必要です。認証コードを送信します。
          </p>
        ) : (
          <>
            <p className="text-sm font-semibold break-all">認証コードを {email} に送信しました</p>
            <UniversityMailNotice />
            <div role="group" aria-labelledby="verify-number-code" className="flex flex-col gap-3">
              <p id="verify-number-code" className="text-sm font-semibold">
                認証コード（6桁）
              </p>
              <OTPInput value={code} onChange={setCode} disabled={busy} />
            </div>
            <button type="button" onClick={send} disabled={busy || resendCountdown > 0} className={`${btnSecondary} self-center`}>
              {resendCountdown > 0 ? `再送信（${resendCountdown} 秒）` : "コードを再送信"}
            </button>
          </>
        )}
        <div className={formActions}>
          <button type="button" onClick={onCancel} disabled={busy} className={btnSecondary}>
            キャンセル
          </button>
          {email === null ? (
            <button type="button" onClick={send} disabled={busy} className={btnPrimary}>
              {busy ? "送信中..." : "認証コードを送信"}
            </button>
          ) : (
            <button type="button" onClick={verify} disabled={busy || code.length !== 6} className={btnPrimary}>
              {busy ? "確認中..." : "認証して保存"}
            </button>
          )}
        </div>
      </div>
    </ModalFrame>
  );
}
