# 開発者向けドキュメント

貢献の手順・ルールは [CONTRIBUTING.md](../CONTRIBUTING.md) を参照してください。ここでは構成と設計方針を説明します。

## 開発環境

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
python -m pip install -r requirements.txt
python manage.py run --demo          # http://localhost:8088/ （data/demo.db）
python -m unittest discover tests    # テスト（一時フォルダにデモDBを作って実行）
```

テストは外部ライブラリ不要の `unittest` で、WSGI アプリを直接呼んで画面・権限・予定変更・CSV・API・セキュリティ対策を確認します。
GitHub Actions（`.github/workflows/tests.yml`）で Windows / Linux × Python 3.10〜3.13 を自動テストします。

## ファイル構成

```text
manage.py                 起動・管理コマンド
requirements.txt          依存ライブラリ（Bottle / Peewee / Jinja2）
naisennavi/
  __init__.py             create_app()（組み込み用）
  config.py               環境変数
  models.py               テーブル定義（Peewee）・簡易マイグレーション
  engine.py               変更適用エンジン（予定変更・差分・スナップショット・仮適用）
  search.py               検索・逆引き
  timeslot.py             日中／夜間／休日、当直日の判定
  auth.py                 認証・権限・監査ログ
  csvio.py                CSV 入出力
  backup.py               バックアップ・復元
  demo.py                 デモデータ
  presets.py              初期値（印刷レイアウト・同義語・休日サンプル）
  settings.py             病院ごとの運用設定（DB）
  web.py                  共通処理・閲覧系の画面
  admin.py                編集・管理系の画面
  api.py                  JSON API
  templates/              画面（Jinja2）
  static/                 CSS・JS（Bootstrap 5・htmx を vendor/ に同梱）
samples/                  CSV サンプル（電話帳・当番表・休日）
deploy/                   Windows・systemd・nginx・CGI 用の設定例
docs/                     ドキュメント
tests/                    テスト
```

## 設計上の判断

- **変更はすべて「操作リスト（ChangeSet）」を通す**：画面編集・CSV取込・変更依頼・予定変更を同じ仕組みで扱い、
  差分履歴・承認・予約・仮適用（未来日のプレビュー）を一貫させています。1件でもエラーがあれば全体を巻き戻すので、
  CSV取込で半端な状態になりません
- **削除は無効化**：異動・退職・廃止はデータを消さず無効にし、変更履歴と過去の内線表から参照できるようにしています
- **過去の内線表はスナップショット方式**：変更があった日にだけ全体を JSON で保存（数百〜数千件なら1日数十KB）。
  テーブルごとの時系列管理より単純で、帳票の再現が確実です
- **検索はメモリ索引**：数千件規模なら SQL の LIKE よりも、かな正規化・同義語・スコアリングを Python で行う方が速く柔軟。
  データ更新時に自動で作り直します
- **制度・病院ルールはコードに持たない**：診療時間、土曜の扱い、当直の切替時刻、休日、緊急コードの名称、番号種別の呼び名、
  公開範囲の運用はすべて設定・マスタです。休日・緊急コード・同義語などの初期値は**サンプル**です
- **権限は「番号ごとの公開範囲」×「役割」**：番号を表示する処理は必ず `auth.Viewer.can_see()` を通します。
  検索の照合や変更履歴の差分でも、表示権限のない番号は使わない・出さないようにしています
- **外部通信ゼロ**：Bootstrap・htmx は同梱。フォントは OS 標準（BIZ UDPゴシック／ヒラギノ／メイリオ）を使います
- **CGIでも動く**：予定変更の自動適用・自動バックアップ・デモ初期化は常駐プロセスに頼らず「アクセス時に判定」する方式です

### 要件に加えて実装した機能

| 機能 | 理由 |
|---|---|
| 同義語辞書 | 現場は「給料」「給与」「ボーナス」と言い方がばらばら。キーワード登録だけでは取りこぼすため |
| 時間帯の自動判定とホーム画面の切替 | 夜間に開いたとき、探すより先に当直・夜間窓口が見えてほしい |
| 当直の日付切替時刻 | 深夜2時に「今日の当直」を見ると翌日の当番が出てしまう、という当直表あるあるの防止 |
| 逆引きで「以前その番号を使っていた部署」 | 番号変更後もしばらくは旧番号で問い合わせが来るため |
| 未来日の内線表（予定変更の仮適用） | 異動前に新しい内線表を印刷・掲示したいという要望が多い |
| 変更依頼と承認 | 各部署の更新担当に任せつつ、総務が最終確認できるように（設定でOFF可） |
| 名札裏ポケット版（カード分割・切り取り線） | 1枚に収まらない場合は自動で複数カードに分割 |
| 院内緊急コード・外部機関の枠 | 時間外に必要な番号は人だけではないため（コードブルー、消防、保守窓口など） |
| データ点検（重複番号・番号のない部署） | Excel 移行直後に起きやすい誤りを見つけるため |
| ログインなし閲覧（IP制限つき） | ナースステーションの共用端末でいちいちログインしなくても引けるように |
| 限定番号を含む画面の閲覧ログ | 医師の院内携帯など個人番号の閲覧を事後に追えるように |
| 外部公開用一覧の JSON・HTML部品 | CMS・静的サイトのどちらにも渡しやすくするため |
| tel: リンク（ON/OFF・外線発信番号） | 院内スマホからタップで発信。PBX の発信番号の違いを設定で吸収 |
| iframe 埋め込みモード | グループウェアのポータルに置きたいという想定 |

### 見送った機能

| 機能 | 理由 |
|---|---|
| PBX・ナースコール・PHS交換機との直接連携 | メーカー・機種ごとに仕様が異なるため。CSV／APIで受けられる形にとどめた |
| サーバー側でのPDF生成 | 追加の変換ソフト（日本語フォント含む）が必要になり「専用サーバー不要・軽量」と両立しにくい。ブラウザの「PDFに保存」で十分な品質になるよう印刷CSSを調整 |
| Active Directory／LDAP・SSO | 小規模病院では AD がないことも多く、必須にすると導入が重くなる。将来の拡張候補 |
| 祝日の自動計算 | 祝日は法律・政令で変わるため、計算式をコードに持たずマスタ管理とした |
| 番号のQRコード・vCard出力 | 院内スマホへの連絡先一括登録はMDM側の運用に依存するため |
| 写真・顔写真 | 個人情報の範囲が広がり、電話帳の目的に対して必要性が低いため |
| 多言語対応 | 院内利用が前提のため |
| シフト管理機能そのもの | シリーズのシフト管理システムに任せ、本システムは当番表の取込に徹する |

## データベースの変更

- 列の追加は、起動時に `models.migrate_columns()` が既存DBへ自動で追加します。**新しい列には必ず `default` か `null=True` を付けてください**
- 列の削除・型変更・データの移行が必要な場合は、`migrate_columns()` の後に個別の移行処理を追加し、CHANGELOG に明記してください
- テーブルを追加した場合は `models.ALL_MODELS` に加えてください

## リリース手順（メンテナー向け）

1. `naisennavi/config.py` の `VERSION` を更新
2. `CHANGELOG.md` の「未リリース」を新しいバージョンの見出しに変更
3. テストが通ることを確認してコミットし、`git tag vX.Y.Z` → `git push --tags`
4. GitHub の Releases でリリースノートを作成

## リポジトリの初期設定（メンテナー向け）

GitHub で公開する際に、次を設定してください。

- **CLA Assistant**：`.github/workflows/cla.yml` が署名を `cla-signatures` ブランチに保存します。
  初回に空のブランチを作成してください

  ```bash
  git switch --orphan cla-signatures
  git commit --allow-empty -m "CLA signatures"
  git push origin cla-signatures
  git switch main
  ```

  署名を不要にするアカウント（メンテナー自身など）は `cla.yml` の `allowlist` に追加します。
  Settings → Actions → General → Workflow permissions は「Read and write permissions」にしてください
- **ブランチ保護**：Settings → Branches で `main` に「Require status checks」（`tests`、`CLA Assistant`）を設定
- **脆弱性報告**：Settings → Security → 「Private vulnerability reporting」を有効化
- **Dependabot alerts** を有効化
