# おがカレの編集・確認・公開

## 変更箇所の早見表

| 対象 | ファイル | 確認の目安 |
| --- | --- | --- |
| ホーム・カレンダー・メモ・初期画面・追加案内 | `index.html` | frontend、操作変更時はChromeテスト |
| キャッシュ・本体の更新 | `sw.js`、`index.html` | frontend、更新・復帰の確認 |
| アプリの識別情報・アイコン | `manifest.json`、`icon-*.png` | 既存インストールへの影響、実機 |
| 共有QR | `share-qr.svg`、`index.html` 内の共有URL | QR復号とリンク先、追加案内 |
| 公式情報の取得・解析 | `ogamaru_updater.py` | backend |
| データ健全性の監視 | `schedule_health.py`、`.github/workflows/health.yml` | backend |
| 自動更新とGitへの保存 | `.github/workflows/update.yml`、`scripts/push_schedule.sh` | backend、Actions結果 |
| 生成された運航情報 | `schedule_data.json` | 通常は手編集せず取得・解析元を直す |

公開パス・テストの参照先を保つため、アプリ本体や既存テストは移動しない。

## 作業の始め方

1. `AGENTS.md` を読む。最新の `origin/main` と作業中の差分を確認する。
2. 既存作業を上書きしないよう、必要なら別ブランチ・worktreeを用意する。
3. 変更範囲に合わせて下記の確認を選ぶ。色だけの変更などは不要な検査を省略してよい。
4. 変更と確認結果をPRに記載する。運航データの自動更新と競合した場合は最新状態を読み直し、強制pushしない。

## まとめて検査

Python 3.11以上、Node.js 22を目安とする。Python側の依存は `python -m pip install -r requirements-dev.txt` で準備する（Actionsと共通）。

```bash
bash scripts/check.sh frontend  # JS・キャッシュ周り
bash scripts/check.sh backend   # 解析・保存・監視
bash scripts/check.sh           # 両方
```

これらは既存テストをまとめて呼ぶ。公式データの更新・公開処理は実行しない。失敗したら終了コードが非ゼロになる。

画面操作・配置・PWA案内を変えた場合は、追加で既存のブラウザテストを使う。
初回のみ `npm install --no-save --no-package-lock playwright` で準備する。
Google Chromeを使用する（CIと同じ）。Chromeがない環境では
`npx playwright install chromium` で準備し、`OGACALE_BROWSER_CHANNEL= bash scripts/check.sh browser` とするとPlaywrightのChromiumを使える。

```bash
bash scripts/check.sh browser  # ブラウザ検査のみ
bash scripts/check.sh full     # 通常の検査とブラウザ検査
```

ローカルサーバーは空いているポートで起動し、検査終了・失敗時に終了する。別ターミナル操作や固定ポートの確保は不要。

このChromeテストはPRのActionsでも実行される。インストール確認イベントは模擬しているため、Android・iPhone実機で追加完了したという証明にはならない。

## 公開完了の確認

- アプリ本体変更時は `index.html` の `ogacale-release` と `sw.js` の `CACHE_NAME` の番号を両方増やす。文書・開発用スクリプトだけなら増やさない。
- `manifest.json?v=13`、manifestの `id`・`start_url`・名前は維持する。
- PRの検査成功後にマージ。マージだけで「公開完了」とは言わない。
- 対象変更を含むGitHub Pagesの実行結果が成功したことを確認する。待機・キャンセル・失敗は区別する。
- アプリ変更時は対象コミットを含む作業フォルダーから以下を実行し、公開HTMLの番号も照合する。

```bash
python scripts/check_published.py
```

終了コードは一致=0、不一致=1、通信失敗・検証不能=2。これは公開HTMLの確認であり、利用者端末のキャッシュ更新や実機インストールを保証しない。
文書だけの変更は番号が変わらないため、この照合で文書の公開確認を代用しない。
公開待ちの場合はその旨を伝え、完了通知を依頼されていれば追跡を継続する。

## 維持する仕様と注意点

- 初期画面未設定ならおが丸カレンダー。明示的な選択は尊重する。
- 新しいQR・共有URLは `install=1` で追加案内を表示する。通常起動・追加済みアプリには繰り返し案内しない。
- LINE内ではChrome/Safariへの案内、対応ブラウザではユーザー操作からインストール確認を開く。端末側の確認は省略できない。
- 検索掲載停止の `noindex` を維持する。
- はは丸の片方向だけの報告は、監視上 `haha_unknown` になることがある。正常と決めつけるために検査を無効化しない。
- 最終報告は変更点・確認済み範囲・未確認の制約・公開状況を短く正確に伝える。

## 確定情報と確認日時

- `schedule_data.json` のトップレベルは取得・解析結果で、監視の根拠として残す。
- `confirmed_view` は表示用の確定情報。船ごとに確認不能・変更時刻未定の場合は前回の確定情報を保持する。時刻を持たない確定欠航は反映する。
- 画面の最終更新は `confirmed_updated_iso`。未確定情報を含む取得では進めない。トップレベルの `updated_iso` は取得処理・公開遅延監視に使い、混同しない。
- 未確定から時刻確定への復帰、通信失敗、確定欠航、前回時刻の保持を `test_regressions.py` / `test_resilience.cjs` で確認する。
- 2026-12-09のおが丸の一時表示自体は再現できていない。再現したのは「変更・未定」等の文字だけで時刻なしの汎用警告を生成する経路。原因特定済みとは説明しない。

## 原文を公開保存しない運用（2026-12-11）

- 公開JSONは `notice_schema: 2`。`public_snapshot` の許可項目だけを書き出す。本文・原題・備考原文・次回運航の文章・記事一覧・過去履歴は公開しない。解析中の文章はメモリ内だけで扱う。
- `confirmed_view` も同じ処理を通す。未確定・取得失敗時に前回の確定日時・便・欠航を保つ。過去対象日は保存から除き、将来の確定情報は維持する。
- `schedule_history.csv` は削除済み。再生成・蓄積しない。古いサービスワーカーのCSVキャッシュも更新時に除く。Gitの過去コミットは変更しない。
- 既存JSONの移行は `python scripts/minimize_snapshot.py`。公式へ接続せず、取得日時・確定日時も進めない。自動更新との競合時は最新mainのJSONを取り直して移行する。
- 自動取得は日本時間6・10・14・18時（UTC 21・1・5・9時）。push・PR・手動実行では公式取得せず検証のみ。GitHubの実行遅延はあり得る。
- 更新停止は各予定時刻から60分、公開遅延は未公開データの最初のGit保存から20分。次の予定時刻の猶予で既存の停止警告を解除しない。
- `test_source_minimization.py` と `.cjs` は原文除去、確定保持、翌日整理、変更便のみの表示、到着予定から2時間後の消去を検証する。ChromeテストでもPythonの変換結果を実際に読み込む。
- ローカルに展開したChromeも `OGACALE_BROWSER_EXECUTABLE=/path/to/chrome bash scripts/check.sh browser` で利用できる。
- 公開確認ではHTML番号と公開JSONの形式・原文項目不在を確認し、旧CSVが404になることも確認する。Android/iPhoneの実機インストールは別途実機で確認する。
