# 利用ブラウザ計測の実装・検証記録

2026-12-14更新。基準コミット: `c2a6cb5`。PR #85を統合し、公開版v76への反映を確認済み。

## 変更

- 起動時の同意画面・バナー・追加操作なし。既存設定画面に説明と任意の停止操作を追加。
- Cookie IDの180日保存、追跡拒否/GPC/DNT、Cookie拒否、保存不能、通信失敗時の停止。
- 日本判定が得られた場合だけCookieを発行。endpoint未設定・受信側未有効化では発行しない。
- Worker/D1で日・週・月および直近7/30日の重複除外。トランザクションと重複送信排除。
- DBはIDをHMACに変換。メモ・氏名・URL・IPを集計保存しない。認証なしの集計閲覧を拒否。
- 毎時の集計保存用Actions。保存先が非公開であることを検証し、集計項目だけを書き込む。
- 運航データ・PWA識別情報・メモ形式・noindexを維持。フロントエンド番号は76。
- 旧オフラインテストのv74固定比較と、オンライン復帰時の進行中リクエストとの競合を修正。
  検査対象の本体ロジック・期待する運航時刻は変更していない。

## 完了したローカル検証

| 検証 | 結果 |
| --- | --- |
| Worker + SQLite、認証、秘密鍵維持 | 同一/別ブラウザ、再送、JST日・週・月境界、集計重複除外、保持期限、rollback、入力/認証/地域/GPC/DNT/レート制限を通過 |
| export Python、7テスト | 非公開先の強制、項目許可リスト、古い集計の拒否、失敗時の旧レポート保護を通過 |
| 実ブラウザ計測統合 | 起動時の追加画面なし、Cookie継続、別ブラウザ、停止、送信中の停止、GPC、Cookie拒否、対象外地域、通信失敗、メモ非送信を通過 |
| 既存frontend/backend | frontend一式とPython 81テストを通過 |
| 既存ブラウザ配置・操作 | 複数画面幅、カレンダー、メモ、画面復帰、模擬更新を通過 |
| 実Service Workerのオフライン検査 | 初回、圏外リロード、ブラウザ再起動、メモ追加/編集/削除、確定情報保持、通信復旧、503、更新失敗からの復帰を通過 |
| 画像比較 | ホーム/カレンダー/はは丸、320/390/768pxの9組で変更前後が一致 |
| PWA manifest | 基準版とバイト単位で一致 |
| Workerビルド | Wrangler 4.173.1の `deploy --dry-run` 成功。D1・Rate Limit設定を認識。本番送信なし |

ブラウザはnpm配布の `@sparticuz/chromium` を使い、Playwrightから実行。
Cloudflareとの通信はテスト内で本番WorkerコードとSQLiteへ接続し、実利用の集計は送信していない。

## 接続・公開の確認

- Cloudflare Worker/D1を配置。HASH_SECRETはCloudflare Builds内で初回だけ生成し、その後は維持。
- Cloudflare GitHub Appは本人承認済みの計測専用リポジトリ1件に限定。Build tokenはWorkers Scripts Edit、D1 Read、Account Settings Readへ縮小し、配置成功も確認。
- report認証はGitHub OIDC。署名、発行者、宛先、有効期限、所有者/リポジトリID、非公開属性、main、専用workflowを検査。新しいimmutable subject形式に対応。共有REPORT_TOKENは使わない。
- 秘密鍵を維持する更新と、読取先が信頼できない場合の拒否を追加検証。
- 初回の実Cloudflareレポート取得→非公開GitHub保存→ChatGPTによる読取成功（run `49157659093`）。
- 実Workerのconfig 200/enabled=true、preflight 204、不正JSON 400、無認証report 401、別Origin 403を確認。テスト用IDは本番へ送っていない。
- PR head `96e8124` のAnalytics/Offline/Schedule/Healthチェックはすべて成功。
- main統合 `303a1cd`、Pages run `49158137069` 成功。公開HTML/JS/endpoint/SW v76とPWA manifest維持を確認。

## 残る確認・制約

- Android/iPhoneの実機PWAおよび国内の実利用端末での受信は未確認。ブラウザ→Worker→SQLの計数は分離環境で検証済み。
- 定時実行の遅延はGitHubに依存。保存日時を見て回答し、古い集計を最新としない。
- Cronによる長期保持期限の経過は未観測。削除SQLと集計値保持はテストで検証済み。
- 以前のCloudflare Web Analyticsの集計は削除していない。新方式で計測前の新規/再訪を復元できない。

手順・指標・保持期間は `docs/ANALYTICS.md` を参照。
