"use client";

import { useRef, useState } from "react";
import { CircleAlert, CircleCheck, LoaderCircle } from "lucide-react";
import { submitContact } from "@/actions/contact";
import { validateFullName } from "@/lib/validation";
import ContactField, { describedBy, inputClass } from "./ContactField";

const emailFormatValid = (value: string) => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value);

/** ドメインの MX レコードを確認する。確認できなかったときは null */
async function checkEmailMx(domain: string): Promise<boolean | null> {
  try {
    const url = `https://cloudflare-dns.com/dns-query?name=${encodeURIComponent(domain)}&type=MX`;
    const res = await fetch(url, { headers: { Accept: "application/dns-json" } });
    if (!res.ok) return null;
    const json = await res.json();
    return Array.isArray(json.Answer) && json.Answer.length > 0;
  } catch {
    return null;
  }
}

function nameError(value: string): string | undefined {
  if (value.trim().length === 0) return "名前を入力してください";
  if (!validateFullName(value)) return "姓と名の間に半角スペースを入れてください（ミドルネームも許容）";
  return undefined;
}

export default function ContactForm() {
  const [email, setEmail] = useState("");
  const [confirmEmail, setConfirmEmail] = useState("");
  const [name, setName] = useState("");
  const [affiliation, setAffiliation] = useState("");
  const [subject, setSubject] = useState("");
  const [message, setMessage] = useState("");

  const [nameTouched, setNameTouched] = useState(false);
  const [emailTouched, setEmailTouched] = useState(false);
  const [confirmTouched, setConfirmTouched] = useState(false);
  const [emailChecking, setEmailChecking] = useState(false);
  const [emailExists, setEmailExists] = useState<boolean | null>(null);

  const [formError, setFormError] = useState<string | null>(null);
  const [formSuccess, setFormSuccess] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  // 連打・Enter の連続入力で多重送信しないためのロック。
  // state（isSubmitting）は再レンダリングまで更新されないため、同期的に更新される ref で判定する
  const submittingRef = useRef(false);

  const isNameValid = validateFullName(name);
  const emailFormatError = emailTouched && !emailFormatValid(email);
  const confirmMismatch = confirmTouched && confirmEmail !== email;

  async function validateEmail(value: string) {
    if (!emailFormatValid(value)) {
      setEmailExists(null);
      return;
    }
    const domain = value.split("@").slice(1).join("@");
    if (!domain) {
      setEmailExists(null);
      return;
    }
    setEmailChecking(true);
    const hasMx = await checkEmailMx(domain);
    setEmailChecking(false);
    setEmailExists(hasMx);
  }

  async function handleSubmit() {
    if (submittingRef.current) return;
    setFormError(null);
    setFormSuccess(null);
    setNameTouched(true);
    setEmailTouched(true);
    setConfirmTouched(true);

    if (!email || !confirmEmail) {
      setFormError("メールアドレスと確認用欄を入力してください。");
      return;
    }
    if (email !== confirmEmail) {
      setFormError("メールアドレスが一致しません。");
      return;
    }
    if (!emailFormatValid(email)) {
      setFormError("メールアドレスの形式が正しくありません。");
      return;
    }
    if (!isNameValid) {
      setFormError("氏名は「姓<半角スペース>名」の形式で入力してください。");
      return;
    }

    submittingRef.current = true;
    setIsSubmitting(true);
    try {
      const result = await submitContact({
        email,
        name: name.trim(),
        subject: subject.trim() || null,
        affiliation: affiliation.trim() || null,
        message: message.trim() || null,
      });
      if (!result.ok) {
        setFormError(result.error);
        return;
      }

      setEmail("");
      setConfirmEmail("");
      setName("");
      setAffiliation("");
      setSubject("");
      setMessage("");
      setEmailExists(null);
      setNameTouched(false);
      setEmailTouched(false);
      setConfirmTouched(false);

      setFormSuccess("お問い合わせを送信しました。返信までしばらくお待ちください。");
    } catch {
      setFormError("お問い合わせの送信に失敗しました。時間をおいて再度お試しください。");
    } finally {
      submittingRef.current = false;
      setIsSubmitting(false);
    }
  }

  const emailHint = emailChecking ? (
    <span className="flex items-center gap-1.5">
      <LoaderCircle className="size-3.5 animate-spin" aria-hidden="true" />
      メールサーバーを確認中…
    </span>
  ) : emailExists === true ? (
    <span className="inline-flex items-center gap-1.5 rounded-sm border border-signal-line bg-signal-subtle px-2 py-0.5 font-semibold text-lime-800">
      <CircleCheck className="size-3.5" aria-hidden="true" />
      受信可能なドメインが見つかりました
    </span>
  ) : (
    <span>返信はこのアドレスに届きます。入力後にドメインのメールサーバーを確認します（ネットワークの状況により確認できない場合があります）。</span>
  );

  return (
    <form
      className="flex min-w-0 flex-col gap-5.5 rounded-lg border border-slate-200 bg-white p-6 sm:p-8"
      onSubmit={(e) => {
        e.preventDefault();
        handleSubmit();
      }}
      noValidate
    >
      {formSuccess && (
        <div role="status" className="flex items-start gap-3 rounded-md border border-signal-line bg-signal-subtle p-4 text-sm font-semibold text-lime-800">
          <CircleCheck className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          {formSuccess}
        </div>
      )}
      {formError && (
        <div role="alert" className="flex items-start gap-3 rounded-md border border-red-200 bg-red-50 p-4 text-sm font-semibold text-red-700">
          <CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          {formError}
        </div>
      )}

      <div className="grid gap-5.5 sm:grid-cols-2">
        <ContactField id="contact-name" label="氏名" required error={nameTouched ? nameError(name) : undefined}>
          <input
            id="contact-name"
            className={`${inputClass} h-11`}
            placeholder="例：田中 太郎"
            autoComplete="name"
            value={name}
            onChange={(e) => {
              setName(e.target.value);
              setNameTouched(true);
            }}
            aria-invalid={nameTouched && !isNameValid}
            aria-describedby={nameTouched && !isNameValid ? describedBy("contact-name") : undefined}
          />
        </ContactField>

        <ContactField id="contact-affiliation" label="所属">
          <input
            id="contact-affiliation"
            className={`${inputClass} h-11`}
            placeholder="例：青山学院大学 理工学部"
            autoComplete="organization"
            value={affiliation}
            onChange={(e) => setAffiliation(e.target.value)}
          />
        </ContactField>

        <ContactField
          id="contact-email"
          label="メールアドレス"
          required
          hint={emailHint}
          error={
            emailFormatError
              ? "メールアドレスの形式が正しくありません"
              : emailExists === false
                ? "メールサーバーが見つかりません。ドメイン名を確認してください"
                : undefined
          }
        >
          <input
            id="contact-email"
            type="email"
            inputMode="email"
            autoComplete="email"
            className={`${inputClass} h-11`}
            placeholder="返信に使用するメールアドレス"
            value={email}
            onChange={(e) => {
              setEmail(e.target.value);
              setEmailExists(null);
            }}
            onBlur={async () => {
              setEmailTouched(true);
              await validateEmail(email);
            }}
            aria-invalid={emailFormatError}
            aria-describedby={describedBy("contact-email")}
          />
        </ContactField>

        <ContactField
          id="contact-email-confirm"
          label="メールアドレス（確認）"
          required
          error={confirmMismatch ? "上のメールアドレスと一致しません" : undefined}
        >
          <input
            id="contact-email-confirm"
            type="email"
            inputMode="email"
            autoComplete="email"
            className={`${inputClass} h-11`}
            placeholder="確認のため再入力してください"
            value={confirmEmail}
            onChange={(e) => setConfirmEmail(e.target.value)}
            onBlur={() => setConfirmTouched(true)}
            aria-invalid={confirmTouched && (confirmEmail !== email || !emailFormatValid(confirmEmail))}
            aria-describedby={confirmMismatch ? describedBy("contact-email-confirm") : undefined}
          />
        </ContactField>
      </div>

      <ContactField id="contact-subject" label="件名">
        <input
          id="contact-subject"
          className={`${inputClass} h-11`}
          placeholder="お問い合わせの件名"
          value={subject}
          onChange={(e) => setSubject(e.target.value)}
        />
      </ContactField>

      <ContactField id="contact-message" label="本文">
        <textarea
          id="contact-message"
          className={`${inputClass} resize-y py-2.5`}
          placeholder="お問い合わせ内容をご記入ください"
          rows={7}
          value={message}
          onChange={(e) => setMessage(e.target.value)}
        />
      </ContactField>

      <div className="flex flex-wrap items-center justify-between gap-4 border-t border-slate-200 pt-5.5">
        <p className="text-sm text-slate-600">送信した内容は、運営の Discord チャンネルに届きます。</p>
        <button
          type="submit"
          className="inline-flex h-11 items-center justify-center gap-2 rounded-md bg-slate-900 px-7 text-sm font-semibold text-white transition-colors duration-150 enabled:hover:bg-slate-800 focus-visible:outline-3 focus-visible:outline-offset-2 focus-visible:outline-signal disabled:cursor-not-allowed disabled:opacity-50"
          disabled={isSubmitting || !isNameValid}
          aria-busy={isSubmitting}
        >
          {isSubmitting ? (
            <>
              <LoaderCircle className="size-4 animate-spin" aria-hidden="true" />
              送信中…
            </>
          ) : (
            "内容を送信する"
          )}
        </button>
      </div>
    </form>
  );
}
