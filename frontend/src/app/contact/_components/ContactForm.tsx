"use client";

import { useRef, useState } from "react";
import { Info, LoaderCircle } from "lucide-react";
import { submitContact } from "@/actions/contact";
import { validateFullName } from "@/lib/validation";
import { buttonClassName } from "./Button";
import { Card } from "./Card";
import { ContactField, CONTROL_CLASS, LABEL_CLASS } from "./ContactField";

/** お問い合わせの入力・送信フォーム */
export function ContactForm() {
  const [email, setEmail] = useState("");
  const [confirmEmail, setConfirmEmail] = useState("");
  const [name, setName] = useState("");
  const [affiliation, setAffiliation] = useState("");
  const [subject, setSubject] = useState("");
  const [message, setMessage] = useState("");
  
  // 一度も入力していない間はエラーを出さない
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

  const emailFormatValid = (value: string) => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value);

  const isNameValid = validateFullName(name);
  const nameError = !nameTouched || isNameValid
    ? undefined
    : name.trim().length === 0
      ? "名前を入力してください"
      : "姓と名の間に半角スペースを入れてください（ミドルネームも許容）";

  async function checkEmailMx(domain: string) {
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
    if (hasMx === null) setEmailExists(null);
    else setEmailExists(Boolean(hasMx));
  }

  async function handleSubmit() {
    if (submittingRef.current) return;
    setFormError(null);
    setFormSuccess(null);
    setEmailTouched(true);
    setConfirmTouched(true);
    
    // バリデーション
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

      // フォームをリセット
      setEmail("");
      setConfirmEmail("");
      setName("");
      setNameTouched(false);
      setAffiliation("");
      setSubject("");
      setMessage("");
      setEmailExists(null);
      
      setFormSuccess("お問い合わせを送信しました。返信までしばらくお待ちください。");
    } catch {
      setFormError("お問い合わせの送信に失敗しました。時間をおいて再度お試しください。");
    } finally {
      submittingRef.current = false;
      setIsSubmitting(false);
    }
  }

  return (
    <Card>
      <form className="space-y-6" onSubmit={(e) => { e.preventDefault(); handleSubmit(); }}>
        <ContactField
          id="name"
          label="氏名"
          required
          placeholder="例: 田中 太郎"
          value={name}
          onChange={(v) => { setName(v); setNameTouched(true); }}
          aria-invalid={Boolean(nameError)}
          aria-describedby={nameError ? "name-help" : undefined}
        >
          {nameError && <p id="name-help" className="text-sm text-red-600">{nameError}</p>}
        </ContactField>

        <ContactField
          id="email"
          label="メールアドレス"
          required
          type="email"
          inputMode="email"
          placeholder="返信に使用するメールアドレス"
          value={email}
          onChange={(v) => { setEmail(v); setEmailExists(null); }}
          onBlur={async () => { setEmailTouched(true); await validateEmail(email); }}
          aria-invalid={emailTouched && !emailFormatValid(email)}
          aria-describedby="email-help"
        >
          <p className="flex items-start gap-2 text-sm text-slate-600" id="email-help">
            <Info className="mt-0.5 h-4 w-4 shrink-0 text-brand-700" aria-hidden="true" />
            {emailTouched && !emailFormatValid(email) ? (
              <span className="text-red-600">メールアドレスの形式が正しくありません。</span>
            ) : emailChecking ? (
              <span>メールサーバーを確認中…</span>
            ) : emailExists === true ? (
              <span className="text-brand-700">受信可能なドメインが見つかりました。</span>
            ) : emailExists === false ? (
              <span className="text-red-600">メールサーバーが見つかりません。ドメイン名を確認してください。</span>
            ) : (
              <span>入力後にドメインのMXレコードを確認します（ネットワークの影響で検証できない場合があります）。</span>
            )}
          </p>
        </ContactField>

        <ContactField
          id="confirm-email"
          label="メールアドレス（確認）"
          required
          type="email"
          inputMode="email"
          placeholder="確認のため再入力してください"
          value={confirmEmail}
          onChange={setConfirmEmail}
          onBlur={() => setConfirmTouched(true)}
          aria-invalid={confirmTouched && (confirmEmail !== email || !emailFormatValid(confirmEmail))}
          aria-describedby="confirm-email-help"
        >
          {confirmTouched && confirmEmail !== email ? (
            <p className="text-sm text-red-600" id="confirm-email-help">メールアドレスが一致しません。</p>
          ) : null}
        </ContactField>

        <ContactField
          id="affiliation"
          label="所属"
          placeholder="例: 青山学院大学 理工学部"
          value={affiliation}
          onChange={setAffiliation}
        />

        <ContactField
          id="subject"
          label="件名"
          placeholder="お問い合わせの件名"
          value={subject}
          onChange={setSubject}
        />

        <div className="space-y-2">
          <label htmlFor="message" className={LABEL_CLASS}>本文</label>
          <textarea
            id="message"
            className={`${CONTROL_CLASS} resize-none`}
            placeholder="お問い合わせ内容をご記入ください"
            rows={6}
            value={message}
            onChange={(e) => setMessage(e.target.value)}
          />
        </div>

        {formError && (
          <div role="alert" className="flex items-center gap-3 rounded-2xl border border-red-100 bg-red-50 p-4 text-sm font-bold text-red-600">
            <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-red-500" />
            {formError}
          </div>
        )}
        {formSuccess && (
          <div role="status" className="flex items-center gap-3 rounded-2xl border border-brand-100 bg-brand-50 p-4 text-sm font-bold text-brand-700">
            <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-brand" />
            {formSuccess}
          </div>
        )}

        <div className="flex justify-center pt-4">
          <button
            type="button"
            className={buttonClassName({ variant: "primary", size: "md", className: "w-full md:w-auto md:min-w-52" })}
            onClick={handleSubmit}
            disabled={isSubmitting || !isNameValid}
            aria-busy={isSubmitting}
          >
            {isSubmitting ? (
              <>
                <LoaderCircle className="h-5 w-5 animate-spin" aria-hidden="true" />
                送信中…
              </>
            ) : (
              "送信"
            )}
          </button>
        </div>
      </form>
    </Card>
  );
}
