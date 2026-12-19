// 役割: ヘッダーのナビ項目。現在地は緑の下線と aria-current で示す

import Link from "next/link";

const navLinkBase =
  "inline-flex min-h-11 items-center border-b-2 px-2.5 text-sm sm:px-3 transition-colors duration-150 focus-visible:outline-3 focus-visible:outline-offset-2 focus-visible:outline-signal";
export const navLinkDefault = `${navLinkBase} border-transparent text-slate-300 hover:text-white`;
const navLinkCurrent = `${navLinkBase} border-signal font-semibold text-white`;

type NavLinkProps = {
  href: string;
  isCurrent: boolean;
  children: React.ReactNode;
};

export default function NavLink({ href, isCurrent, children }: NavLinkProps) {
  return (
    <Link href={href} aria-current={isCurrent ? "page" : undefined} className={isCurrent ? navLinkCurrent : navLinkDefault}>
      {children}
    </Link>
  );
}
