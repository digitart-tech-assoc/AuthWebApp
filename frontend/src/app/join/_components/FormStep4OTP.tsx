"use client";

import { useState, useEffect } from "react";
import { CircleAlert } from "lucide-react";
import { sendOTP, verifyOTP, submitStudentProfile } from "@/actions/studentRegistration";
import OTPInput from "@/components/OTPInput";
import PrivacyConsentNotice from "@/components/site/PrivacyConsentNotice";
import { alertError, btnPrimary, btnSecondary, formActions, panel, panelTitle } from "@/components/site/siteStyles";
import UniversityMailNotice from "./UniversityMailNotice";
import type { StudentProfileInput } from "@/types/join";

interface FormStep4Props {
  studentNumber: string;
  name: string;
  onComplete: () => void;
  onBack: () => void;
  formData: StudentProfileInput;
}

export default function FormStep4OTP({
  studentNumber,
  name,
  onComplete,
  onBack,
  formData,
}: FormStep4Props) {
  const [emailAoyama, setEmailAoyama] = useState<string | null>(null);
  const [otpSent, setOtpSent] = useState(false);
  const [otpCode, setOtpCode] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [resendCountdown, setResendCountdown] = useState(0);
  const [expiresIn, setExpiresIn] = useState<number | null>(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (resendCountdown > 0) {
      const timer = setTimeout(() => setResendCountdown(resendCountdown - 1), 1000);
      return () => clearTimeout(timer);
    }
  }, [resendCountdown]);

  const handleSendOTP = async () => {
    try {
      setLoading(true);
      setError(null);
      const result = await sendOTP(studentNumber, name);
      if (!result.ok) {
        setError(result.error);
        return;
      }
      setEmailAoyama(result.data.email_aoyama);
      setOtpSent(true);
      setResendCountdown(60);
      setExpiresIn(result.data.expires_in_seconds);
    } catch {
      setError("認証コードの送信に失敗しました。時間をおいて再度お試しください。");
    } finally {
      setLoading(false);
    }
  };

  const handleVerifyOTP = async () => {
    try {
      setSubmitting(true);
      setError(null);

      // OTP verification
      const verified = await verifyOTP(otpCode);
      if (!verified.ok) {
        setError(verified.error);
        return;
      }

      // Submit profile (include email_aoyama for type completeness)
      const saved = await submitStudentProfile({ ...formData, email_aoyama: emailAoyama ?? "" });
      if (!saved.ok) {
        setError(saved.error);
        return;
      }

      // Complete
      onComplete();
    } catch {
      setError("認証に失敗しました。時間をおいて再度お試しください。");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className={`${panel} flex flex-col gap-5.5`}>
      <h2 className={panelTitle}>メール認証（OTP）</h2>

      {error && (
        <div role="alert" className={alertError}>
          <CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          {error}
        </div>
      )}

      {!otpSent ? (
        <p className="text-body text-slate-700">登録した青山学院大学のメールアドレスに確認コードを送信します。</p>
      ) : (
        <>
          <div className="flex flex-col gap-1">
            <p className="text-body font-semibold break-all">確認コードを {emailAoyama} に送信しました</p>
            <p className="text-sm text-slate-700">有効期限: {expiresIn ? `${Math.floor(expiresIn / 60)} 分` : "10 分"}</p>
          </div>

          <UniversityMailNotice />

          <div role="group" aria-labelledby="otp-label" className="flex flex-col gap-3">
            <p id="otp-label" className="text-sm font-semibold">確認コード (6桁)</p>
            <OTPInput value={otpCode} onChange={setOtpCode} disabled={submitting} />
          </div>

          <button
            type="button"
            onClick={() => {
              setOtpCode("");
              setOtpSent(false);
            }}
            disabled={submitting || resendCountdown > 0}
            className={`${btnSecondary} self-center`}
          >
            {resendCountdown > 0 ? `再送信 (${resendCountdown}s)` : "コードを再送信"}
          </button>
        </>
      )}

      <PrivacyConsentNotice action={otpSent ? "認証" : "確認コードを送信"} />

      <div className={formActions}>
        <button type="button" onClick={onBack} disabled={submitting} className={btnSecondary}>
          ← 戻る
        </button>
        {otpSent ? (
          <button type="button" onClick={handleVerifyOTP} disabled={submitting || otpCode.length !== 6} className={btnPrimary}>
            {submitting ? "検証中..." : "認証 →"}
          </button>
        ) : (
          <button type="button" onClick={handleSendOTP} disabled={loading} className={btnPrimary}>
            {loading ? "送信中..." : "確認コードを送信"}
          </button>
        )}
      </div>
    </div>
  );
}
