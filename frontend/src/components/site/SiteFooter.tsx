// 役割: 刷新済み画面の共通フッター（ui-design-policy.md 参照）

export default function SiteFooter() {
  return (
    <footer className="border-t border-slate-200 bg-white">
      <div className="mx-auto w-full max-w-6xl px-6 py-6 text-sm text-slate-600">
        <p>
          © {new Date().getFullYear()} Digitart テクノロジー愛好会
        </p>
      </div>
    </footer>
  );
}
