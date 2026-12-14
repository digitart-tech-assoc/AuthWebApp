import type { Metadata } from "next";
import { ContactForm } from "./_components/ContactForm";
import { Eyebrow } from "./_components/Eyebrow";
import { SITE_NAME, SITE_URL, SOCIAL_LINKS } from "./_components/siteConstants";

const PAGE_TITLE = `お問い合わせ | ${SITE_NAME}`;
const PAGE_DESCRIPTION = `${SITE_NAME}へのお問い合わせフォームです。入会・取材などのご連絡・ご質問を受け付けています。`;
const PAGE_URL = "https://auth.digitart.jp/contact";
const OGP_IMAGE_URL = `${SITE_URL}/images/digitart_OGP.jpg`;

// 検索結果・SNS の共有・タブの表示も、公式サイトの各ページ（Digitart_HP の lib/metadata.ts）とそろえる
export const metadata: Metadata = {
  title: PAGE_TITLE,
  description: PAGE_DESCRIPTION,
  alternates: { canonical: PAGE_URL },
  icons: { icon: "/images/digitart-favicon.ico" },
  openGraph: {
    title: PAGE_TITLE,
    description: PAGE_DESCRIPTION,
    url: PAGE_URL,
    siteName: SITE_NAME,
    images: [{ url: OGP_IMAGE_URL, width: 1200, height: 630, alt: PAGE_TITLE }],
    locale: "ja_JP",
    type: "website",
  },
  twitter: {
    card: "summary_large_image",
    title: PAGE_TITLE,
    description: PAGE_DESCRIPTION,
    images: [OGP_IMAGE_URL],
  },
};

export default function ContactPage() {
  return (
    <div className="pt-20 text-slate-900">
      <section className="relative overflow-hidden bg-gradient-to-b from-slate-50 to-white py-20 md:py-32">
        <div className="relative z-10 mx-auto max-w-5xl px-6 text-center md:px-12">
          <div className="motion-safe:animate-rise">
            <Eyebrow className="mb-3">Contact</Eyebrow>
            <h1 className="mb-6 text-4xl leading-tight font-black text-slate-900 md:text-6xl">
              お問い合わせ
            </h1>
            <p className="mx-auto max-w-2xl text-base leading-relaxed font-medium text-slate-600 md:text-lg">
              お気軽にお問い合わせください。
              <br className="md:hidden" />
              運営より折り返しご連絡します。
            </p>
          </div>
        </div>
      </section>

      <section className="relative overflow-clip border-t border-slate-100 bg-slate-50/50 py-16 md:py-32">
        <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(var(--color-brand)_1px,transparent_1px)] bg-size-[40px_40px] opacity-[0.05]" />

        <div className="relative z-10 mx-auto max-w-4xl px-6 md:px-12">
          <ContactForm />

          <div className="mt-12 border-l-4 border-brand bg-slate-50 p-5 text-sm text-slate-600">
            <h2 className="mb-3 text-lg font-bold text-slate-900">注意事項</h2>
            <ul className="list-disc space-y-2 pl-5 leading-relaxed">
              <li>返信まで数日かかる場合があります。</li>
              <li>件名には、お問い合わせの要点を明記してください。</li>
              <li>
                フォームが動作しない場合は、
                <a
                  href={`mailto:${SOCIAL_LINKS.email.address}`}
                  className="font-bold text-brand-700 hover:underline"
                >
                  {SOCIAL_LINKS.email.address}
                </a>
                までご連絡ください。
              </li>
            </ul>
          </div>
        </div>
      </section>
    </div>
  );
}
