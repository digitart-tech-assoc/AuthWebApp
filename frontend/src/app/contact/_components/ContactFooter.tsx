import Link from "next/link";
import { CONTACT_EMAIL, INSTAGRAM_URL, SITE_URL, X_URL } from "./siteLinks";

const linkBase =
  "inline-flex min-h-10 items-center rounded-lg hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand";
const link = `${linkBase} text-slate-300`;
const subLink = `${linkBase} text-slate-400`;

const aboutPages = [
  { label: "Events", path: "/about/events" },
  { label: "Works", path: "/about/works" },
  { label: "History", path: "/about/history" },
  { label: "Data", path: "/about/data" },
  { label: "Supporter", path: "/about/supporter" },
];

/** 公式サイト（digitart.jp）と構成・見た目をそろえたフッター */
export default function ContactFooter() {
  return (
    <footer className="bg-slate-900 text-sm text-slate-300">
      <div className="mx-auto grid w-full max-w-6xl grid-cols-1 gap-8 px-4 py-10 md:grid-cols-4">
        <div>
          <p className="text-lg font-semibold text-white">Digitart テクノロジー愛好会</p>
          <p className="mt-2 text-slate-400">青山学院大学公認学生団体</p>
          <p className="text-slate-400">Digitart テクノロジー愛好会</p>
        </div>

        <nav aria-label="サイトマップ" className="md:col-span-2">
          <p className="mb-1 font-semibold text-white">サイトマップ</p>
          <div className="flex gap-6">
            <ul className="flex-1">
              <li>
                <a href={SITE_URL} className={link}>Home</a>
              </li>
              <li>
                <a href={`${SITE_URL}/about`} className={link}>About</a>
                <ul className="ml-3">
                  {aboutPages.map(({ label, path }) => (
                    <li key={path}>
                      <a href={`${SITE_URL}${path}`} className={subLink}>{label}</a>
                    </li>
                  ))}
                </ul>
              </li>
            </ul>
            <ul className="flex-1">
              <li>
                <a href={`${SITE_URL}/news`} className={link}>News</a>
              </li>
              <li>
                <a href={`${SITE_URL}/join`} className={link}>Join Us</a>
              </li>
              <li>
                <a href={`${SITE_URL}/bylaws`} className={link}>Bylaws</a>
              </li>
              <li>
                <Link href="/contact" aria-current="page" className={link}>Contact</Link>
              </li>
            </ul>
          </div>
        </nav>

        <div>
          <p className="mb-1 font-semibold text-white">連絡先</p>
          <ul>
            <li>
              <a href={X_URL} target="_blank" rel="noopener noreferrer" className={link}>
                X (Twitter) (@PiedPiper_AGU)
              </a>
            </li>
            <li>
              <a href={INSTAGRAM_URL} target="_blank" rel="noopener noreferrer" className={link}>
                Instagram (@piedpiper_aoyama)
              </a>
            </li>
            <li>
              <a href={`mailto:${CONTACT_EMAIL}`} className={link}>
                メールアドレス: {CONTACT_EMAIL}
              </a>
            </li>
          </ul>
        </div>
      </div>
      <div className="border-t border-slate-800 px-4 py-4 text-center text-xs text-slate-400">
        © {new Date().getFullYear()} Digitart テクノロジー愛好会. All rights reserved.
      </div>
    </footer>
  );
}
