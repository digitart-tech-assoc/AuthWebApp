import Link from "next/link";

type NavLinkProps = React.AnchorHTMLAttributes<HTMLAnchorElement> & { href: string };

/**
 * ヘッダー・フッターのリンク。
 * 公式サイトの中を移動しているように見せるため、公式サイトのページも新しいタブではなく同じタブで開く
 */
export function NavLink({ href, children, ...rest }: NavLinkProps) {
  if (href.startsWith("http")) {
    return (
      <a href={href} {...rest}>
        {children}
      </a>
    );
  }
  return (
    <Link href={href} {...rest}>
      {children}
    </Link>
  );
}
