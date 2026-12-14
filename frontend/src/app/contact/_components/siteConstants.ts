/**
 * 公式サイト（digitart.jp）の lib/constants.ts のうち、ヘッダー・フッターに使う定義。
 * 公式サイトは別リポジトリ（Digitart_HP）で import できないため、写しを置いている
 */

export const SITE_NAME = "Digitart テクノロジー愛好会";
export const SITE_URL = "https://www.digitart.jp";

/** SNS / 連絡先 */
export const SOCIAL_LINKS = {
  twitter: {
    label: "X (Twitter)",
    url: "https://x.com/PiedPiper_AGU",
    handle: "@PiedPiper_AGU",
  },
  instagram: {
    label: "Instagram",
    url: "https://www.instagram.com/piedpiper_aoyama",
    handle: "@piedpiper_aoyama",
  },
  email: {
    label: "メールアドレス",
    address: "aoyama.tech.exe@gmail.com",
  },
} as const;

/** ナビゲーションリンク */
export type NavItem = {
  href: string;
  label: string;
  children?: NavItem[];
};

/** 公式サイトのページは絶対 URL、この画面自身は /contact にする */
export const NAV_LINKS: NavItem[] = [
  { href: `${SITE_URL}/`, label: "Home" },
  {
    href: `${SITE_URL}/about`,
    label: "About",
    children: [
      { href: `${SITE_URL}/about/events`, label: "Events" },
      { href: `${SITE_URL}/about/works`, label: "Works" },
      { href: `${SITE_URL}/about/history`, label: "History" },
      { href: `${SITE_URL}/about/data`, label: "Data" },
      { href: `${SITE_URL}/about/supporter`, label: "Supporter" },
    ],
  },
  { href: `${SITE_URL}/news`, label: "News" },
  { href: `${SITE_URL}/join`, label: "Join Us" },
  { href: `${SITE_URL}/bylaws`, label: "Bylaws" },
  { href: "/contact", label: "Contact" },
];
