// 役割: プライバシーポリシーページ (/privacy)

import type { Metadata } from "next";
import Link from "next/link";
import { panel, panelTitle, textLink } from "@/components/site/siteStyles";

export const metadata: Metadata = {
  title: "プライバシーポリシー | Digitart サークル認証システム",
  description: "Digitart テクノロジー愛好会が運営する Digitart サークル認証システムおよび連携 Discord Bot における個人情報の取扱いについて",
};

const TOC = [
  { id: "article-1", label: "第1条（取得する情報）" },
  { id: "article-2", label: "第2条（利用目的）" },
  { id: "article-3", label: "第3条（個人データの第三者提供）" },
  { id: "article-4", label: "第4条（業務委託および外国にある第三者への提供）" },
  { id: "article-5", label: "第5条（安全管理措置）" },
  { id: "article-6", label: "第6条（保存期間および削除）" },
  { id: "article-7", label: "第7条（保有個人データの開示等の請求）" },
  { id: "article-8", label: "第8条（Cookie および外部送信について）" },
  { id: "article-9", label: "第9条（未成年者の利用）" },
  { id: "article-10", label: "第10条（漏えい等が発生した場合の対応）" },
  { id: "article-11", label: "第11条（プライバシーポリシーの変更）" },
  { id: "article-12", label: "第12条（お問い合わせ窓口）" },
] as const;

const sectionClass = "scroll-mt-6 flex flex-col gap-3.5 py-6 first:pt-0 last:pb-0";
const bodyText = "text-body leading-relaxed text-slate-700";
const orderedList = "flex list-decimal flex-col gap-2.5 pl-6 text-body leading-relaxed text-slate-700";
const bulletList = "flex list-disc flex-col gap-2 pl-6 text-body leading-relaxed text-slate-700";

export default function PrivacyPage() {
  return (
    <main className="mx-auto flex w-full max-w-6xl flex-col gap-7 px-6 pt-12 pb-18">
      <div className="flex flex-col gap-2.5">
        <p className="inline-flex items-center gap-2 font-mono text-xs font-medium text-slate-600">
          <span className="size-1.5 shrink-0 bg-signal" aria-hidden="true" />
          PRIVACY POLICY
        </p>
        <h1 className="text-3xl leading-snug font-bold">プライバシーポリシー</h1>
        <p className="max-w-3xl text-body leading-relaxed text-slate-700">
          Digitart テクノロジー愛好会（以下「当団体」といいます。）は、当団体が運営する「Digitart
          サークル認証システム」および連携する Discord
          Bot（以下あわせて「本サービス」といいます。）において取得する個人情報の取扱いについて、個人情報の保護に関する法律（以下「個人情報保護法」といいます。）その他の関係法令を遵守し、以下のとおりプライバシーポリシー（以下「本ポリシー」といいます。）を定めます。
        </p>
        <p className="max-w-3xl text-sm leading-relaxed text-slate-600">
          ※本サービスは、学生の任意団体である当団体が独自に運営するものであり、青山学院大学の公式システムではありません。本サービスおよび本ポリシーに関するお問い合わせは、
          <a href="#article-12" className={`${textLink} text-slate-900`}>
            第12条の窓口
          </a>
          までお願いいたします。
        </p>
      </div>

      <div className="grid items-start gap-6 lg:grid-cols-3">
        <article className={`${panel} divide-y divide-slate-200 lg:col-span-2`}>
          <section id="article-1" className={sectionClass}>
            <h2 className={panelTitle}>第1条（取得する情報）</h2>
            <p className={bodyText}>当団体は、本サービスの提供および当団体の運営にあたり、以下の情報を取得します。</p>
            <ol className={orderedList}>
              <li>
                <strong className="font-semibold text-heading">仮入会申請時にご提供いただく情報</strong>
                ：氏名、メールアドレス、学生番号、入学予定年度、学部・学科その他フォームでご入力いただく情報
              </li>
              <li>
                <strong className="font-semibold text-heading">本入会およびプロフィール登録・更新時にご提供いただく情報</strong>
                ：学生番号、氏名、ふりがな、学部・学科、性別（任意）、電話番号、大学メールアドレス（
                <code className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-xs text-slate-800">@aoyama.ac.jp</code>）
              </li>
              <li>
                <strong className="font-semibold text-heading">アンケートでご提供いただく情報</strong>
                ：当団体の認知経路、興味分野、入会動機その他の回答内容
              </li>
              <li>
                <strong className="font-semibold text-heading">お問い合わせ時にご提供いただく情報</strong>
                ：氏名、メールアドレス、所属、件名、お問い合わせ内容
              </li>
              <li>
                <strong className="font-semibold text-heading">Discord 連携および会員管理を通じて取得する情報</strong>
                ：Discord ユーザー ID、Discord に登録されたメールアドレス、Discord ユーザー名・表示名・アバター画像、仮入会の申請と Discord アカウントの対応、会員種別、ロールの割当情報、部費の支払い確認状況および関連する備考、権限・ロール変更の監査ログ（操作者および対象者の識別子、変更前後の内容、日時）
              </li>
              <li>
                <strong className="font-semibold text-heading">本サービスの利用に伴い自動的に取得する情報</strong>
                ：ログイン状態の維持に必要な認証用 Cookie、不正利用・スパム防止（レート制限）のための IP アドレス
              </li>
            </ol>
            <p className={bodyText}>
              当団体は、要配慮個人情報（人種、信条、病歴、犯罪の経歴等）を取得しません。お問い合わせ内容やアンケートの自由記述欄にも、これらの情報を記載しないようお願いいたします。
            </p>
          </section>

          <section id="article-2" className={sectionClass}>
            <h2 className={panelTitle}>第2条（利用目的）</h2>
            <p className={bodyText}>当団体は、取得した情報を以下の目的のために利用します。</p>
            <ol className={orderedList}>
              <li>本人確認および青山学院大学在学生であることの確認（ワンタイムパスワード認証メールの送信・検証）のため</li>
              <li>当団体の Discord サーバーへの招待および参加（ご本人が Discord で許可した場合のサーバーへの追加を含みます。）、会員種別およびロールの付与・同期・管理のため</li>
              <li>部費（入会費）の支払い確認および会員資格の管理のため</li>
              <li>大学（学生課等）への団体登録・活動申請・施設利用手続き等に伴う部員名簿の作成および提出のため</li>
              <li>サークル活動に関する連絡（卒業後の Discord 上でのご連絡を含みます。）および緊急時の連絡のため</li>
              <li>入会アンケートの集計・分析（個人を特定しない統計的な形での利用を含みます。）による新歓活動およびサークル運営の改善のため</li>
              <li>お問い合わせへの回答および対応のため</li>
              <li>不正利用・スパム行為の防止（レート制限）、セキュリティの確保、システム障害の調査および権限変更の監査のため</li>
            </ol>
            <p className={bodyText}>
              当団体は、法令に基づく場合を除き、あらかじめご本人の同意を得ることなく、上記の利用目的の達成に必要な範囲を超えて個人情報を取り扱いません。
            </p>
          </section>

          <section id="article-3" className={sectionClass}>
            <h2 className={panelTitle}>第3条（個人データの第三者提供）</h2>
            <ol className={orderedList}>
              <li>
                当団体は、次のいずれかに該当する場合を除き、あらかじめご本人の同意を得ることなく、個人データを第三者に提供しません。
                <ol className="mt-2 flex list-decimal flex-col gap-1.5 pl-6">
                  <li>法令に基づく場合</li>
                  <li>人の生命、身体または財産の保護のために必要がある場合であって、ご本人の同意を得ることが困難であるとき</li>
                  <li>公衆衛生の向上または児童の健全な育成の推進のために特に必要がある場合であって、ご本人の同意を得ることが困難であるとき</li>
                  <li>国の機関もしくは地方公共団体またはその委託を受けた者が法令の定める事務を遂行することに対して協力する必要がある場合であって、ご本人の同意を得ることにより当該事務の遂行に支障を及ぼすおそれがあるとき</li>
                </ol>
              </li>
              <li>
                当団体は、団体登録・活動申請・施設利用手続き等のため、部員名簿（氏名、ふりがな、学生番号、学部・学科、電話番号、大学メールアドレス、および大学から求められた場合は性別）を青山学院大学（学生課等）へ提供します。大学へ提出した名簿は、大学の定めに従って取り扱われます。
              </li>
              <li>第4条に定める業務委託に伴って個人データを提供する場合は、前2項に定める第三者への提供には該当しません。</li>
              <li>
                本サービスで登録された氏名、学生番号、連絡先等の情報は、当団体の運営に必要な範囲で、管理権限を付与された運営役員のみが閲覧します。なお、Discord
                のユーザー名、表示名、アバター画像およびロールは、Discord の仕様により当団体の Discord サーバーの参加者に表示されます。
              </li>
            </ol>
          </section>

          <section id="article-4" className={sectionClass}>
            <h2 className={panelTitle}>第4条（業務委託および外国にある第三者への提供）</h2>
            <ol className={orderedList}>
              <li>
                当団体は、利用目的の達成に必要な範囲で、個人データの取扱いの全部または一部を外部の事業者に委託することがあります。この場合、当団体は、委託先において個人データが適切に取り扱われるよう、必要かつ適切な監督を行います。
              </li>
              <li>
                当団体は、本サービスの提供・運営にあたり、以下の外部サービスを利用しています。
                <ul className={`${bulletList} mt-2`}>
                  <li>
                    <strong className="font-semibold text-heading">Supabase</strong>
                    （Supabase, Inc.／所在国：米国）：ユーザー認証およびデータベースのホスティング。データの保存場所は日本です。
                  </li>
                  <li>
                    <strong className="font-semibold text-heading">Discord</strong>
                    （Discord Inc.／所在国：米国）：OAuth 認証、サーバーメンバー・ロールの同期、お問い合わせ内容の運営用チャンネルへの通知
                  </li>
                  <li>
                    <strong className="font-semibold text-heading">Brevo</strong>
                    （Brevo SAS／所在国：フランス）：ワンタイムパスワード（OTP）等の認証メールの送信（送信先メールアドレスおよびメール本文）
                  </li>
                </ul>
              </li>
              <li>
                上記のうち、米国に所在する事業者（Supabase, Inc.および Discord
                Inc.）への個人データの提供については、各フォームの送信またはログイン手続きの際に本ポリシーをご提示し、ご本人の同意をいただきます。提供に際してご確認いただきたい情報は以下のとおりです。
                <ul className={`${bulletList} mt-2`}>
                  <li>
                    <strong className="font-semibold text-heading">移転先の国</strong>：アメリカ合衆国
                  </li>
                  <li>
                    <strong className="font-semibold text-heading">当該国の個人情報保護制度</strong>
                    ：米国には、個人情報の保護に関する包括的な連邦法は存在せず、分野ごとの連邦法および州法（カリフォルニア州消費者プライバシー法等）により個人情報の保護が図られています。詳細は、個人情報保護委員会が公表している「外国における個人情報の保護に関する制度等の調査」をご参照ください。
                  </li>
                  <li>
                    <strong className="font-semibold text-heading">移転先が講じる措置</strong>
                    ：各事業者は、自社のプライバシーポリシー等において個人情報の取扱いに関する方針を定め、公表しています。
                  </li>
                </ul>
              </li>
              <li>
                Brevo SAS の所在する欧州連合（EU）は、個人情報保護委員会がわが国と同等の水準にあると認める個人情報保護制度を有する国・地域として指定されています。
              </li>
              <li>各サービスにおける情報の取扱いの詳細については、各提供事業者のプライバシーポリシーをご確認ください。</li>
            </ol>
          </section>

          <section id="article-5" className={sectionClass}>
            <h2 className={panelTitle}>第5条（安全管理措置）</h2>
            <p className={bodyText}>
              当団体は、取得した個人データの漏えい、滅失または毀損の防止その他の安全管理のため、以下の措置を講じます。
            </p>
            <ol className={orderedList}>
              <li>
                <strong className="font-semibold text-heading">基本方針の策定</strong>
                ：個人データの適正な取扱いの確保のため、本ポリシーを策定しています。
              </li>
              <li>
                <strong className="font-semibold text-heading">個人データの取扱いに係る規律の整備</strong>
                ：取得、利用、保存、提供、削除の各段階における取扱方法を、本ポリシーにおいて定めています。
              </li>
              <li>
                <strong className="font-semibold text-heading">組織的安全管理措置</strong>
                <ul className={`${bulletList} mt-2`}>
                  <li>管理権限は、運営に必要な範囲の者に限って付与します。</li>
                  <li>年度ごとに管理権限の付与状況を見直し、不要となった権限を削除します。</li>
                  <li>漏えい等の事案またはそのおそれを把握した場合は、運営役員間で速やかに共有し、対応します。</li>
                </ul>
              </li>
              <li>
                <strong className="font-semibold text-heading">技術的安全管理措置</strong>
                <ul className={`${bulletList} mt-2`}>
                  <li>通信経路の暗号化（HTTPS）</li>
                  <li>ロールに基づくアクセス制御（管理者権限の限定）およびデータベースの行レベルセキュリティ（RLS）の適用</li>
                  <li>アプリケーションのログおよびエラー出力に氏名・連絡先等を含めない運用の徹底</li>
                  <li>ワンタイムパスワード（OTP）のハッシュ化、有効期限および試行回数制限の設定</li>
                  <li>レート制限による不正アクセス・スパム行為の防止</li>
                  <li>外部サービスの管理用アカウントにおける多要素認証の設定</li>
                </ul>
              </li>
              <li>
                <strong className="font-semibold text-heading">外的環境の把握</strong>
                ：外国において個人データを取り扱う事業者については、第4条のとおり、その所在国の個人情報保護制度を把握したうえで安全管理措置を講じます。
              </li>
            </ol>
          </section>

          <section id="article-6" className={sectionClass}>
            <h2 className={panelTitle}>第6条（保存期間および削除）</h2>
            <ol className={orderedList}>
              <li>
                <strong className="font-semibold text-heading">退会時の取扱い</strong>
                ：退会手続きが完了した会員の登録情報（氏名、学生番号、連絡先、アンケート回答、Discord
                連携情報等）は、退会手続きの完了後、原則として30日以内に削除します。ただし、すでに大学へ提出した部員名簿は大学の定めに従って管理されるため、当団体から削除することはできません。また、法令により保存が必要な情報はこの限りではありません。なお、卒業後（OB・OG
                移行後）も、Discord 上でのご連絡および会員管理のため登録情報を保持する場合があります。ご本人から削除のお申し出があった場合は、退会時と同様に削除します。
              </li>
              <li>
                <strong className="font-semibold text-heading">システムログ・監査ログの取扱い</strong>
                ：セキュリティの確保、不正利用の防止、システム障害の調査および権限変更の監査のため、退会後もシステムログおよび監査ログに、Discord
                ID、内部ユーザー ID
                等の識別子、操作履歴ならびに変更前後の内容が残る場合があります。これらのログには氏名や連絡先は記録しませんが、識別子についても個人情報保護の観点から本ポリシーに従って取り扱い、適切なアクセス制限のもとで保存したうえで、原則として記録日から1年を目安に削除します。
              </li>
              <li>
                <strong className="font-semibold text-heading">仮入会情報</strong>
                ：本入会に至らなかった仮入会申請情報は、原則として申請日から1年を目安に削除します。
              </li>
              <li>
                <strong className="font-semibold text-heading">お問い合わせ情報</strong>
                ：お問い合わせに関する情報は、原則として受付日から1年を目安に削除します。
              </li>
              <li>
                <strong className="font-semibold text-heading">部費の支払い記録</strong>
                ：前各項の定めにかかわらず、部費の支払い状況の確認（再入会時の確認を含みます。）のため、退会した会員、および部費を支払い本入会に至らないまま仮入会の期限が過ぎた方の
                Discord ユーザー ID
                および部費の支払い記録は、退会した年度または期限が過ぎた年度の4年後の年度末まで保存します。本項は、本項の掲載後に退会した方、または仮入会の期限が過ぎた方に適用します。ただし、ご本人から削除のお申し出があった場合は、法令により保存が必要なときを除き、速やかに削除します。
              </li>
            </ol>
          </section>

          <section id="article-7" className={sectionClass}>
            <h2 className={panelTitle}>第7条（保有個人データの開示等の請求）</h2>
            <ol className={orderedList}>
              <li>
                ご本人は、当団体に対し、保有個人データの利用目的の通知、開示（第三者提供記録の開示を含みます。）、訂正・追加・削除、利用停止・消去および第三者提供の停止（以下「開示等」といいます。）を請求することができます。
              </li>
              <li>
                開示等の請求は、
                <a href="#article-12" className={`${textLink} text-slate-900`}>
                  第12条の窓口
                </a>
                （お問い合わせフォームまたはメール）までご連絡ください。ご本人確認のため、本サービスに登録済みの大学メールアドレスまたは
                Discord アカウントからのご連絡をお願いするなど、当団体が定める方法でご本人であることを確認させていただきます。
              </li>
              <li>
                法定代理人または開示等の請求について委任を受けた代理人による請求の場合は、代理権を確認できる書類（委任状等）をご提出いただきます。
              </li>
              <li>
                開示は、電磁的記録の提供その他ご本人が指定する方法により行います。ご指定の方法による開示が困難な場合は、その旨をお知らせしたうえで、書面の交付等の方法により行います。
              </li>
              <li>開示等の請求に関する手数料はいただきません。</li>
              <li>
                当団体は、請求を受けた場合、遅滞なく対応します。法令の定めにより請求に応じられない場合は、その旨と理由をお知らせします。
              </li>
              <li>
                登録済みのプロフィール情報は、本サービスの
                <Link href="/profile" className={`${textLink} mx-0.5 text-slate-900`}>
                  プロフィール画面（/profile）
                </Link>
                からご自身で更新できます。また、Discord との連携は、Discord
                の「ユーザー設定」＞「連携アプリ」からいつでも解除できます。なお、連携を解除しても本サービスに登録された情報は削除されません。登録情報の削除を希望される場合は、第12条の窓口までご連絡ください。
              </li>
            </ol>
          </section>

          <section id="article-8" className={sectionClass}>
            <h2 className={panelTitle}>第8条（Cookie および外部送信について）</h2>
            <ol className={orderedList}>
              <li>
                本サービスでは、ログイン状態の維持に必要な認証用 Cookie のみを使用しています。アクセス解析ツールや広告配信用のトラッキング
                Cookie は使用していません。
              </li>
              <li>
                本サービスでは、以下の場合に、ご利用のブラウザから外部の事業者へ情報が送信されます。
                <ul className={`${bulletList} mt-2`}>
                  <li>
                    仮入会申請フォーム（入学予定者向け）およびお問い合わせフォームでメールアドレスを入力した際、入力されたメールアドレスが有効かどうかを確認するため、メールアドレスのドメイン部分（「@」以降）を
                    Cloudflare, Inc.（米国）が提供する DNS サービスへ送信します。
                  </li>
                  <li>
                    Discord のアバター画像を表示する際、ブラウザが Discord Inc. の配信サーバーへアクセスするため、IP
                    アドレス、ブラウザの種類等が同社へ送信されます。
                  </li>
                </ul>
              </li>
              <li>ブラウザの設定により Cookie を無効にした場合、ログインが必要な機能をご利用いただけない場合があります。</li>
            </ol>
          </section>

          <section id="article-9" className={sectionClass}>
            <h2 className={panelTitle}>第9条（未成年者の利用）</h2>
            <p className={bodyText}>
              18歳未満の方（入学予定の高校生の方を含みます。）が本サービスを利用する場合は、親権者等の法定代理人の同意を得たうえでご利用ください。
            </p>
          </section>

          <section id="article-10" className={sectionClass}>
            <h2 className={panelTitle}>第10条（漏えい等が発生した場合の対応）</h2>
            <p className={bodyText}>
              当団体は、個人データの漏えい、滅失、毀損その他の事案が発生し、またはそのおそれがある場合は、速やかに被害の拡大防止および原因の調査を行い、法令の定めに従って個人情報保護委員会への報告およびご本人への通知を行うとともに、再発防止策を講じます。
            </p>
          </section>

          <section id="article-11" className={sectionClass}>
            <h2 className={panelTitle}>第11条（プライバシーポリシーの変更）</h2>
            <ol className={orderedList}>
              <li>当団体は、法令の改正や運営方針の変更等に応じて、本ポリシーを改定することがあります。</li>
              <li>
                利用目的を変更する場合は、変更前の利用目的と関連性を有すると合理的に認められる範囲内で行い、変更後の利用目的を本サイト上で公表します。
              </li>
              <li>
                改定後の本ポリシーは、本サイト上に掲載した時点から効力を生じます。ただし、利用目的、第三者提供先または利用する外部サービスの変更その他の重要な変更を行う場合は、事前に本サイトおよび当団体の
                Discord サーバー上でお知らせします。
              </li>
            </ol>
          </section>

          <section id="article-12" className={sectionClass}>
            <h2 className={panelTitle}>第12条（お問い合わせ窓口）</h2>
            <p className={bodyText}>
              本ポリシーおよび個人情報の取扱いに関するお問い合わせ、苦情ならびに開示等の請求は、以下の窓口までご連絡ください。
            </p>
            <dl className="flex flex-col gap-2 rounded-md border border-slate-200 bg-slate-50 p-4 text-sm text-slate-700">
              <div className="flex flex-col gap-0.5 sm:flex-row sm:gap-2">
                <dt className="shrink-0 font-semibold text-heading">運営団体：</dt>
                <dd>Digitart テクノロジー愛好会</dd>
              </div>
              <div className="flex flex-col gap-0.5 sm:flex-row sm:gap-2">
                <dt className="shrink-0 font-semibold text-heading">お問い合わせフォーム：</dt>
                <dd>
                  <Link href="/contact" className={`${textLink} text-slate-900`}>
                    本サイトのお問い合わせページ（/contact）
                  </Link>
                </dd>
              </div>
              <div className="flex flex-col gap-0.5 sm:flex-row sm:gap-2">
                <dt className="shrink-0 font-semibold text-heading">メールアドレス：</dt>
                <dd>
                  <a href="mailto:aoyama.tech.exe@gmail.com" className={`${textLink} font-mono text-slate-900`}>
                    aoyama.tech.exe@gmail.com
                  </a>
                </dd>
              </div>
            </dl>
            <p className="text-sm leading-relaxed text-slate-600">
              当団体の所在地および代表者の氏名については、上記窓口へのご請求に応じて遅滞なく回答いたします。
            </p>
          </section>
        </article>

        <aside
          className="flex min-w-0 flex-col divide-y divide-slate-200 rounded-lg border border-slate-200 bg-white lg:sticky lg:top-6"
          aria-label="目次と関連リンク"
        >
          <nav aria-label="目次" className="flex flex-col gap-2.5 p-6">
            <h2 className="text-sm font-bold">目次</h2>
            <ol className="flex flex-col gap-1.5 text-sm text-slate-700">
              {TOC.map((item) => (
                <li key={item.id}>
                  <a href={`#${item.id}`} className={`${textLink} text-slate-700`}>
                    {item.label}
                  </a>
                </li>
              ))}
            </ol>
          </nav>
          <section className="flex flex-col gap-2 p-6">
            <h2 className="text-sm font-bold">お問い合わせ</h2>
            <p className="text-sm leading-relaxed text-slate-700">
              個人情報の取扱いに関するご質問は
              <Link href="/contact" className={`${textLink} mx-1 text-slate-900`}>
                お問い合わせフォーム
              </Link>
              からご連絡ください。
            </p>
          </section>
        </aside>
      </div>
    </main>
  );
}
