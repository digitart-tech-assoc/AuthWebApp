import Image from "next/image";
import Link from "next/link";
import { SITE_URL } from "./siteLinks";

const navLink =
  "inline-flex h-10 items-center rounded-lg px-3 text-sm font-semibold transition-colors hover:bg-brand/10 hover:text-brand-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-700";

/** 公式サイト（digitart.jp）と見た目をそろえたヘッダー。リンク先は公式サイトの各ページ */
export default function ContactHeader() {
  return (
    <header className="sticky top-0 z-50 w-full border-b border-brand/20 bg-white/90 text-slate-800 shadow-sm backdrop-blur-md">
      <div className="mx-auto flex w-full max-w-6xl items-center justify-between px-4 py-3">
        <a
          href={SITE_URL}
          className="inline-flex h-10 items-center gap-3 rounded-lg text-lg font-bold tracking-tight transition-colors hover:text-brand-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-700 sm:text-xl"
        >
          <Image src="/digitart-logo.svg" alt="" width={32} height={32} className="rounded-md" />
          Digitart テクノロジー愛好会
        </a>
        <div className="hidden items-center gap-3 md:flex">
          <nav aria-label="主要ページ">
            <ul className="flex items-center gap-1">
              <li>
                <a href={`${SITE_URL}/about`} className={navLink}>About</a>
              </li>
              <li>
                <a href={`${SITE_URL}/news`} className={navLink}>News</a>
              </li>
              <li>
                <Link href="/contact" aria-current="page" className={navLink}>Contact</Link>
              </li>
            </ul>
          </nav>
          <a
            href={`${SITE_URL}/join`}
            className="inline-flex h-10 items-center rounded-full bg-brand px-4 text-sm font-bold text-slate-900 transition-colors hover:bg-brand-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-700 focus-visible:ring-offset-2"
          >
            入会する
          </a>
        </div>
      </div>
    </header>
  );
}
