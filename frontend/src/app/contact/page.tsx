"use client";

import { useRef, useState } from "react";
import { Info, LoaderCircle } from "lucide-react";
import { submitContact } from "@/actions/contact";
import NameInput from "@/components/forms/NameInput";
import { validateFullName } from "@/lib/validation";
import TextInput from "@/components/forms/TextInput";
import { CONTACT_EMAIL } from "./_components/siteLinks";

const inputClass =
  "w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 placeholder-slate-500 transition focus:border-brand-700 focus:outline-none focus:ring-2 focus:ring-brand-700";

export default function ContactPage() {
  const [email, setEmail] = useState("");
  const [confirmEmail, setConfirmEmail] = useState("");
  const [name, setName] = useState("");
  const [affiliation, setAffiliation] = useState("");
  const [subject, setSubject] = useState("");
  const [message, setMessage] = useState("");
  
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
    <main className="flex-1 bg-white text-slate-900">
      <section className="bg-gradient-to-b from-slate-50 to-white px-4 py-16 md:py-20">
        <div className="mx-auto max-w-5xl text-center">
          <p className="mb-3 text-xs font-bold uppercase tracking-widest text-brand-700">Contact</p>
          <h1 className="text-3xl font-black tracking-tight sm:text-4xl md:text-5xl">お問い合わせフォーム</h1>
          <p className="mx-auto mt-6 max-w-2xl font-medium leading-relaxed text-slate-600">
            お気軽にお問い合わせください。運営より折り返しご連絡します。
          </p>
        </div>
      </section>

      <section className="border-t border-slate-200 bg-slate-50 px-4 py-12 md:py-16">
        <div className="max-w-3xl mx-auto">
          <div className="mb-8 rounded-xl border border-slate-200 bg-white p-6 shadow-sm md:p-8">
            <form className="space-y-6" onSubmit={(e) => { e.preventDefault(); handleSubmit(); }}>
              <div className="space-y-2">
                <NameInput
                  className={inputClass}
                  placeholder="例: 田中 太郎"
                  value={name}
                  onChange={(v) => setName(v)}
                />
              </div>

              <div className="space-y-2">
                <label className="block text-sm font-bold text-slate-900">メールアドレス<span className="text-red-600">*</span></label>
                <TextInput
                  className={inputClass}
                  type="email"
                  placeholder="返信に使用するメールアドレス"
                  value={email}
                  onChange={(v) => { setEmail(v); setEmailExists(null); }}
                  onBlur={async () => { setEmailTouched(true); await validateEmail(email); }}
                  inputMode="email"
                  aria-invalid={emailTouched && !emailFormatValid(email)}
                  aria-describedby="email-help"
                />
                <p className="text-sm text-slate-600 flex items-start gap-2" id="email-help">
                  <Info className="w-4 h-4 flex-shrink-0 mt-0.5 text-brand-700" />
                  {emailTouched && !emailFormatValid(email) ? (
                    <span className="text-red-600">メールアドレスの形式が正しくありません。</span>
                  ) : emailChecking ? (
                    <span className="text-slate-600">メールサーバーを確認中…</span>
                  ) : emailExists === true ? (
                    <span className="text-emerald-600">受信可能なドメインが見つかりました。</span>
                  ) : emailExists === false ? (
                    <span className="text-red-600">メールサーバーが見つかりません。ドメイン名を確認してください。</span>
                  ) : (
                    <span>入力後にドメインのMXレコードを確認します（ネットワークの影響で検証できない場合があります）。</span>
                  )}
                </p>
              </div>

              <div className="space-y-2">
                <label className="block text-sm font-bold text-slate-900">メールアドレス（確認）<span className="text-red-600">*</span></label>
                <TextInput
                  className={inputClass}
                  type="email"
                  placeholder="確認のため再入力してください"
                  value={confirmEmail}
                  onChange={(v) => setConfirmEmail(v)}
                  onBlur={() => setConfirmTouched(true)}
                  inputMode="email"
                  aria-invalid={confirmTouched && (confirmEmail !== email || !emailFormatValid(confirmEmail))}
                  aria-describedby="confirm-email-help"
                />
                {confirmTouched && confirmEmail !== email ? (
                  <p className="text-sm text-red-600 flex items-start gap-2" id="confirm-email-help">メールアドレスが一致しません。</p>
                ) : null}
              </div>

              <div className="space-y-2">
                <label className="block text-sm font-bold text-slate-900">所属</label>
                <TextInput
                  className={inputClass}
                  placeholder="例: 青山学院大学 理工学部"
                  value={affiliation}
                  onChange={(v) => setAffiliation(v)}
                />
              </div>

              <div className="space-y-2">
                <label className="block text-sm font-bold text-slate-900">件名</label>
                <TextInput
                  className={inputClass}
                  placeholder="お問い合わせの件名"
                  value={subject}
                  onChange={(v) => setSubject(v)}
                />
              </div>

              <div className="space-y-2">
                <label className="block text-sm font-bold text-slate-900">本文</label>
                <textarea
                  className={`${inputClass} resize-none`}
                  placeholder="お問い合わせ内容をご記入ください"
                  rows={6}
                  value={message}
                  onChange={(e) => setMessage(e.target.value)}
                />
              </div>

              {formError && (
                <div className="bg-red-50 border border-red-200 rounded-lg p-4 flex gap-3">
                  <Info className="w-5 h-5 text-red-600 flex-shrink-0 mt-0.5" />
                  <p className="text-red-700 font-medium">{formError}</p>
                </div>
              )}
              {formSuccess && (
                <div className="bg-emerald-50 border border-emerald-200 rounded-lg p-4 flex gap-3">
                  <Info className="w-5 h-5 text-emerald-600 flex-shrink-0 mt-0.5" />
                  <p className="text-emerald-700 font-medium">{formSuccess}</p>
                </div>
              )}

              <div className="flex flex-col gap-3 pt-4">
                <button
                  type="button"
                  className="inline-flex w-full items-center justify-center gap-2 rounded-full bg-brand px-6 py-3 font-bold text-slate-900 transition-colors enabled:hover:bg-brand-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-700 focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-50"
                  onClick={handleSubmit}
                  disabled={isSubmitting || !isNameValid}
                  aria-busy={isSubmitting}
                >
                  {isSubmitting ? (
                    <>
                      <LoaderCircle className="w-5 h-5 animate-spin" aria-hidden="true" />
                      送信中…
                    </>
                  ) : (
                    "送信"
                  )}
                </button>
              </div>
            </form>
          </div>

          <div className="border-l-4 border-brand bg-white p-6">
            <h2 className="mb-4 text-xl font-bold text-slate-900">注意事項</h2>
            <ul className="list-disc space-y-3 pl-5 leading-relaxed text-slate-700">
              <li>返信まで数日かかる場合があります。</li>
              <li>件名には、お問い合わせの要点を明記してください。</li>
              <li>
                フォームが動作しない場合は、
                <a
                  href={`mailto:${CONTACT_EMAIL}`}
                  className="rounded font-bold text-brand-700 underline hover:no-underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-700"
                >
                  {CONTACT_EMAIL}
                </a>
                までご連絡ください。
              </li>
            </ul>
          </div>
        </div>
      </section>
    </main>
  );
}
