# おがカレの利用ブラウザ数の計測

## 状態と目的

CloudflareのWorker/D1と非公開GitHub保存先を接続済み。
Workerの受付開始設定は2026-12-14 05:03:31 JST。公開アプリへの接続は2026-12-14に完了（v76、PR #85）。
初回レポートは同日05:08:37 JSTに取得・非公開保存し、ChatGPTから読めることを確認した。
初回は接続前で0件。開始前の利用状況を0とみなしてはならない。

目的は、管理者がChatGPTから「今日の利用状況」「先月との比較」を確認できること。
起動時の同意ダイアログ、バナー、確認ボタン、ログイン要求は追加しない。
計測の説明は既存の「設定・情報」に置く。v84から目的とCookie利用を説明する1文と「詳細」リンクを常に表示する。
v85では送信情報・送信先・利用目的を `analytics-details.html` に簡潔に掲載し、1回のリンク操作で確認できるようにする。詳細ページはサービスワーカーの事前キャッシュに含め、計測スクリプトは載せない。
停止済みの場合に限り説明の下に状態も表示する。保存期間・集計定義などの運用仕様はこの文書でも維持する。
v78から利用者の依頼によりアプリ内の停止・再開ボタンを削除。外部送信については説明を公表する方式とする。
旧版で保存された停止設定とブラウザのGPC/DNTは引き続き尊重し、計測を勝手に再開しない。
計測対象外でも運航情報・カレンダー・メモは同じように使える。

## 計測の意味

- `opens`: HTMLの読み込み回数。起動後30分以上経過してからの再表示も加算する。
  30分未満の背景/前景切替は加算しない。カレンダーの日付選択やタブ切替は送信しない。
  一般的なセッション数や全ページビュー数とは異なる。
- `browsers`: その期間内に観測した異なるCookie IDの数。**実人数ではない**。
- `new_browsers`: サーバーで初めて観測した日がその期間内のID数。
- `returning_browsers`: それより前の日に観測済みのID数。期間内では新規と再訪は排他的。
  同じ日に初訪問して再度開いても、その日の分類は新規のまま。
- 日・暦週（月曜開始）・暦月を日本時間で集計し、期間内のID重複を除外する。
  日別のブラウザ数を合計して週・月のブラウザ数とはしない。
- 直近7日・30日は当日を含む暦日。期間が計測開始より前にかかる場合は部分的な計測。
- 90日より古い任意期間の重複除外はできない。保存済みの日・暦週・暦月の集計を使い、
  それをまたぐ期間のブラウザ数を足し合わせて実人数のように報告しない。
- 日本からのアクセスだけを対象とし、Cloudflareの国判定を使う。国不明時は計測しない。
  国判定はIP由来の目安で、国籍・居住地の保証ではない。
- GPC/DNT、旧版での停止設定、Cookie拒否、通信切断、解析ブロッカーでは未計測になる。
  端末変更、ブラウザ変更、Cookie消去・失効では別IDとなる。共有ブラウザは同一ID。
  PWAと通常ブラウザでストレージが共有されるかはOS・ブラウザによる。
- 未認証の公開受信口であり、不正な送信や自動アクセスを完全には除外できない。
  Origin制限・厳密な入力検査・ブラウザIDごとのレート制限は実装するが、人数の証明には使わない。

## データの流れと保持

`analytics.js` → Cloudflare Worker → 非公開D1 → 認証付き `/report`
→ 非公開リポジトリ内のGitHub Actions（毎時23分 UTC）→ **非公開リポジトリ** `ogacale-analytics/latest.json`。
ChatGPTは接続済みGitHubから最後のファイルを読む。D1や個別IDへのアクセスは不要。

| 保存先 | 内容 | 保持 |
| --- | --- | --- |
| ブラウザCookie | ランダムUUID、Secure、SameSite=Lax、アプリのPathのみ | 発行から180日。自動延長しない |
| ブラウザlocalStorage | 旧版で保存された計測停止の選択だけ（新規保存しない） | 利用者による消去まで |
| D1 visitors | HMAC変換したID、初観測日、最終受信時刻 | 最終利用から180日 |
| D1 period_members | 期間ごとのHMAC IDと新規/再訪フラグ | 期間末から90日 |
| D1 events | 重複排除用HMACと受信時刻。ブラウザIDなし | 1日 |
| D1 period_totals | 番号を含まない日・週・月の集計値 | 継続保存 |
| 非公開GitHub | 集計値と集計日時だけ | Git履歴を含め継続保存 |

期限切れ処理はWorker Cron（毎時17分 UTC）。実行障害時は削除が遅れる。
D1のTime Travel等、提供事業者のバックアップには別の保持期間がある。
HMACは仮名化であり、法令上の匿名加工情報であるとは扱わない。
ブラウザから送るJSONは `browser_id` と `event_id`、任意の `event_type` のみ。日時はサーバーで付ける。
メモ、選択した日付、氏名、メール、URLパラメータ、参照元を本文に含めない。
`referrerPolicy: no-referrer`、`credentials: omit`。IPやUser-Agentは通信に伴い
Cloudflareに届くが、このアプリのDBや集計ファイルには保存しない。
Worker Observabilityは無効、コードからリクエスト本文や秘密値をログ出力しない。

既存Cloudflare Web Analyticsのbeaconは切り替え時に外し、二重計測を避ける。
Cloudflareアカウント内の過去データは削除しない。従来の訪問回数と今回のID数は別指標。
**過去のアクセスを後から新規/再訪に分類することはできない**。

## 接続と有効化

アプリの公開リポジトリにトークン・個別ID・実測レポートをコミットしない。
以下は認証後に実施する手順であり、このPRを作るだけでは完了しない。
課金プランへの変更は行わない。利用枠を確認し、料金発生の変更が必要なら別途判断する。

1. 利用者の既存Cloudflareアカウントを選択。Worker/D1を利用できることを確認する。
2. `analytics/` で Wrangler 4.36.0以降を使い、`wrangler d1 create ogacale-analytics`。
   返されたdatabase IDを `wrangler.jsonc` に設定。Rate Limit namespace `18273` が
   他用途と重複していないことも確認する。
3. `wrangler d1 migrations apply ogacale-analytics --remote` でスキーマを作成。
4. Cloudflare Buildsの `node analytics/deploy.mjs` がHASH_SECRETを初回だけ生成・登録する。
   既存の鍵は維持する。秘密値はチャット・コード・ログへ貼らない。
   HASH_SECRETの変更は既存IDとの対応を失うため、集計の区切りとして扱う。
5. `COLLECTION_ENABLED=false` のまま `wrangler deploy`。実際の `workers.dev` URLを確認。
   `/report` は無認証401、`/config` は正しいOriginでも `enabled:false` であることを確認。
6. **非公開**のレポート用GitHubリポジトリを準備し、ChatGPTのGitHub接続に閲覧を許可。
   保存場所は `ogacale-analytics/latest.json`。この保存先リポジトリ名を運用記録へ記入する。
   公開リポジトリを指定するとexporterが拒否する。
7. 非公開の `ogasawara-app/ogacale-analytics` にWorkerとexporterを配置。
   `analytics/private-repository/analytics-export.yml` を保存先の
   `.github/workflows/analytics-export.yml` へ配置する。
   Actions Variable `ANALYTICS_ENDPOINT`（WorkerのHTTPS origin）と
   を設定する。レポート認証にはGitHub ActionsのOIDCを使い、共有秘密値は作らない。
   署名・発行者・宛先・有効期限、所有者ID・リポジトリID・非公開属性・main・export workflowを検証する。
   GitHubへの保存は、その非公開リポジトリ内の短時間有効な `GITHUB_TOKEN` を使う。
   保存先は `github.repository` 固定。長期の個人アクセストークンは作らない。
   公開版JSに秘密トークンは置かない。
8. 分離したローカルDBにブラウザから送信し、新規・再訪・重複除外・旧停止設定とGPC/DNTの尊重を検証。
   Cloudflare本番では認証付きレポート取得・非公開保存・ChatGPTからの読み取りを確認。
   検証用のアクセス数を本番集計へ混ぜない。国内実利用端末での受信は別の確認項目として区別する。
9. 公開する時刻を `MEASUREMENT_STARTED_AT`（タイムゾーン付きISO）へ設定し、
   `COLLECTION_ENABLED=true` としてWorkerを更新。`analytics-config.js` に実際のendpointを設定。
   Actions Variable `ANALYTICS_ENABLED=true` で定期保存を有効にする。
   フロントエンドのバージョン番号が他PRと競合していないことを確認して公開する。
10. 初回レポートが非公開保存され、ChatGPTから読めることを再確認する。
    `generated_at`、初観測時刻、Pages反映、Cookie発行、旧停止設定とGPC/DNTの尊重、Cron結果を確認して初めて
    「計測開始・ここから確認可能」と報告する。

停止はWorkerの `COLLECTION_ENABLED=false`。アプリ操作には影響しない。
公開設定のendpointを空にして再公開すると送信自体を止められる。
計測停止と過去集計の削除は別操作とする。

## ChatGPTが集計を回答する際

1. 非公開保存先の `ogacale-analytics/latest.json` をその都度読む。会話の記憶の数値を再利用しない。
2. `schema`、`measurement_started_at`、`generated_at` を確認。
   生成から2時間30分以上古ければ「最新ではない」と伝える。Actionsの定時実行に遅延はあり得る。
3. 「日本時間、対象期間、最終集計日時、利用ブラウザ数、起動・再表示回数」を明示する。
   計測開始前をゼロとしない。記録がない期間は未計測や障害の可能性があり、利用ゼロと断定しない。
4. 当日・今週・今月は途中集計。新規と再訪の定義と対象範囲を保つ。
   日ごとのbrowser数を単純合計して期間内uniqueとは言わない。
5. GitHubが未接続・閲覧不能なら集計値を推測しない。初回接続確認後にのみ利用可能とする。

## 検証

```
npm ci --prefix analytics --ignore-scripts
node --test analytics/test-*.mjs
python -m unittest test_analytics_export.py
node test_analytics_browser.cjs
bash scripts/check.sh full
node test_offline_browser.cjs
```

WorkerテストはNode.js 24のSQLiteで本番SQL・トリガー・重複排除・rollbackを検証。
ブラウザテストは通信先をローカルのWorker実装へ接続し、外部の実測DBには送らない。
本番のCloudflare D1/Worker、実端末PWA、認証情報、定時保存の実稼働は接続後の検証が必要。

## 方式選択の参考

- 個人情報保護委員会・総務省のガイドライン解説（第7章）:
  https://www.ppc.go.jp/files/pdf/230616_telecom_GLs_description.pdf
  第51条第1項・第5項の通知・公表と、第6項の同意・オプトアウトは別の対応方式。
  公表方式を維持するため、停止ボタンの削除と同時に送信内容・送信先・利用目的の説明を削除しない。
  この判断は日本向けの現行計測に関するもので、広告利用・実名照合・海外展開等を追加するときは再検討する。

- 個人情報保護委員会: https://www.ppc.go.jp/all_faq_index/faq1-q8-3/
  個人関連情報の第三者提供で同意確認が必要となる条件。氏名等との照合を行わない設計。
- 外部送信についての総務省の説明（国会会議録）:
  https://www.shugiin.go.jp/Internet/itdb_kaigiroku.nsf/html/kaigiroku/009420820220510016.htm
  通知・公表等の選択肢。今回の送信項目・送信先・目的は設定画面に公表する。
- D1 atomic batch: https://developers.cloudflare.com/d1/worker-api/d1-database/
- Rate Limit: https://developers.cloudflare.com/workers/runtime-apis/bindings/rate-limit/

これは限定したデータ処理の設計であり、あらゆる地域・利用形態について同意不要と保証するものではない。
対象地域や広告連携、収集項目を拡大する場合は再確認する。

## 接続作業の記録（2026-12-13）

- Cloudflareログインを確認。無料枠、D1 0/10から1件作成。
- D1 `ogacale-analytics`: `f11a4613-4a6b-4f32-836c-d5af42ef3225`。
  Asia Pacificを指定。`0001.sql` と同じ4テーブル・3索引・1トリガーの作成成功。
- 非公開GitHub: `ogasawara-app/ogacale-analytics`、ID `1495050069`。
- ChatGPT Codex Connectorへの追加は本人承認後に保存済み。コネクターから非公開属性を確認。
- 2026-12-14: 明示的な本人承認とGitHub再認証を経て、Cloudflare GitHub Appを計測専用リポジトリ1件だけに接続済み。Cloudflare側の一覧で確認。
- Worker配置成功: https://ogacale-analytics.ogasawara-app.workers.dev 。計測はまだ無効。
- Cloudflare build tokenはWorkers Scripts Edit、D1 Read、Account Settings Readへ縮小済み。
  対象はこのCloudflareアカウント。Zone/User等の権限は除去。
- Build command: `npm ci --prefix analytics --ignore-scripts`。
- Deploy command: `node analytics/deploy.mjs`。watch paths: `analytics/**`。
- Preview buildsとpreview URLsは無効。GitHub側の対象は計測専用リポジトリ1件のみ。
- 認証はGitHubのimmutable subject（所有者・リポジトリID入り）へ固定。
- 初回export成功: Actions run `49157659093`。2026-12-14 05:08:37 JSTの0件レポートを
  非公開 `ogacale-analytics/latest.json` に保存、GitHubコネクターで読取成功。
- 国内実利用端末での受信は未確認。ブラウザ操作→Worker→SQLiteの送信・集計は分離環境で確認。
- 非公開リポジトリのWorkerが配信元の正本。公開リポジトリのanalytics/は設計・検証用の写し。
- 集計レポートの更新で再配置されないよう、Build watch pathsは `analytics/**` のみ。

## 公開確認（2026-12-14）

- PR #85を `303a1cdeec4fe946dc3374642d99e87905e64193` でmainへ統合。
- 最終PR head `96e8124` のAnalytics/Offline/Schedule/Healthの4チェック成功。
- GitHub Pages run `49158137069` 成功。公開HTML v76、計測endpoint、JS、SW v76、manifest一致を確認。
- 実Workerへconfig 200/enabled=true、preflight 204、不正JSON 400、無認証report 401、別Origin 403を確認。
- 有効なテスト用ブラウザIDは本番へ送信していない。国内の実利用端末・実機PWAの受信確認は未実施。

## ホーム画面への追加と利用（2026-12-16、v86）

閲覧数と同じ非公開レポートに、次の2項目を日・暦週・暦月・直近7日/30日で併記する。

| 項目 | JSON | 数え方 |
| --- | --- | --- |
| 新規追加数（検知分） | `installs` | 対応ブラウザの `appinstalled` 通知を受信した回数。再送は除外する |
| ホーム画面から使った利用環境数 | `standalone_browsers` | standalone表示またはiOSの `navigator.standalone` で観測したCookie ID数。期間内で重複を除く |

- 追加ボタンのクリック、追加確認の表示、受諾だけを新規追加として送信しない。AndroidのWebAPKでは `appinstalled` がOS側の配置完了より先に通知される場合があるため、「検知分」と表記する。
- iPhoneは追加通知に対応しないため、新規追加数に含められない。ホーム画面から起動した後の利用環境数には含める。以前から追加済みのアプリを開いても、新規追加数は増やさない。
- 同じ文書の追加通知は1回。再追加・Cookie削除・別ブラウザ・OSによる保存領域の分離で数字が増える場合がある。人数、現在インストール済みの台数、全ダウンロード数ではない。
- `schema: 2` と `pwa_measurement_started_at` を追加。新指標の開始前だけの期間は `null`（未計測）。開始をまたぐ週・月・直近期間は開始後の部分集計。旧版のキャッシュが残る端末や未起動の追加済みアプリは計測できない。
- 回答では閲覧数とこの2項目を一緒に示す。旧 `schema: 1` や新指標の開始時刻が `null` のレポートでは、追加・利用環境数を0としない。更新日時・対象期間は従来どおり日本時間で示す。
- 受信JSONには任意の `event_type`（`open` / `install` / `standalone`）だけを追加。従来の2フィールドの閲覧送信も受け付ける。国判定、GPC/DNT、既存の停止設定、Cookie拒否、レート制限、本文サイズ制限を継承する。オフライン履歴を保存・再送しない。
- D1では既存の期間集計・重複排除・保持期限を利用する。新指標は `pwa_install:` / `pwa_standalone:` の名前空間へ分け、閲覧数や初訪問日の判定を変えない。レポートには統合した集計値だけを出す。DB移行や秘密鍵の変更は不要。
- `/config` の `pwa_enabled` が真のときだけ新イベントを送る。Worker更新後に公開アプリを更新する。exporterはschema 1/2両方を許可し、移行中も集計保存を継続する。
- 新イベント受信後は旧Workerへ戻すと名前空間を区別できないため、フロントエンドだけ戻すか、新指標の設定を無効にした現行Workerを使う。過去データは消さない。
- 検証は `node --test analytics/test-*.mjs`、`python -m unittest test_analytics_export.py`、公開リポジトリの `node test_analytics_browser.cjs`。PWA表示モード・追加通知はブラウザ上で模擬し、Android/iPhone実機での追加完了の証明とは区別する。本番に検証用のIDやイベントは送らない。
