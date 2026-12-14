// 役割: お問い合わせ (/contact)

import type { Metadata } from "next";
import Link from "next/link";
import ContactForm from "./_components/ContactForm";

export const metadata: Metadata = {
  title: "お問い合わせ | Digitart サークル認証システム",
};

const linkClass =
  "underline underline-offset-2 transition-colors duration-150 hover:text-lime-800 focus-visible:outline-3 focus-visible:outline-offset-2 focus-visible:outline-signal";

export default function ContactPage() {
  return (
    <main className="mx-auto flex w-full max-w-6xl flex-col gap-7 px-6 pt-12 pb-18">
      <div className="flex flex-col gap-2.5">
        <nav aria-label="パンくずリスト">
          <ol className="flex flex-wrap items-center gap-2 text-sm text-slate-600">
            <li>
              <a href="https://www.digitart.jp" className={linkClass}>
                公式サイト
              </a>
            </li>
            <li aria-hidden="true">/</li>
            <li aria-current="page">お問い合わせ</li>
          </ol>
        </nav>
        <h1 className="text-3xl leading-snug font-bold">お問い合わせ</h1>
        <p className="text-body text-slate-700">入会・活動・取材などのご連絡はこちらから。運営より折り返しご連絡します。</p>
      </div>

      <div className="grid items-start gap-6 lg:grid-cols-3">
        <div className="lg:col-span-2">
          <ContactForm />
        </div>

        <aside className="flex flex-col rounded-lg border border-slate-200 bg-white" aria-label="お問い合わせの前に">
          <section className="flex flex-col gap-2 border-b border-slate-200 p-6">
            <h2 className="text-sm font-bold">返信について</h2>
            <p className="text-sm leading-relaxed text-slate-700">
              返信まで数日かかる場合があります。件名に要点を明記してください。
            </p>
          </section>
          <section className="flex flex-col gap-2.5 p-6">
            <h2 className="text-sm font-bold">送る前に</h2>
            <ul className="list-disc space-y-1 pl-4.5 text-sm leading-relaxed text-slate-700">
              <li>
                入会の流れは
                <Link href="/join" className={`${linkClass} mx-1 text-slate-900`}>
                  入会手続き
                </Link>
                にまとまっています。
              </li>
              <li>パスワードや学生証の画像は送らないでください。</li>
              <li>
                フォームが動作しない場合は
                <a href="mailto:aoyama.tech.exe@gmail.com" className={`${linkClass} mx-1 break-all text-slate-900`}>
                  aoyama.tech.exe@gmail.com
                </a>
                までご連絡ください。
              </li>
            </ul>
          </section>
        </aside>
      </div>
    </main>
  );
}
