# 内線ナビ（NaisenNavi）— 院内電話帳・内線表システム

[![tests](https://github.com/monou-jp/NaisenNavi/actions/workflows/tests.yml/badge.svg)](https://github.com/monou-jp/NaisenNavi/actions/workflows/tests.yml)
[![License: AGPL-3.0-or-later](https://img.shields.io/badge/License-AGPL--3.0--or--later-blue.svg)](LICENSE)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)

部署異動や担当変更のたびに Excel で作り直している内線表・PHS番号表を Web 化し、
**いつでも最新の番号を検索**でき、必要なときは**印刷用の内線表をすぐ出せる**ようにするシステムです。
「〇〇の件はどこにかければいい？」にも答えられるよう、部署や個人に**担当業務キーワード**を登録して検索できます。

門王（[monou.jp](https://monou.jp)）が公開する医療機関向けオープンソースシリーズ
（インシデント管理・研修管理・委員会運営・院内文書管理・シフト管理・医療機器点検・サイバーセキュリティ対策管理 ほか）の一つです。
単体で動くほか、グループウェアの一機能として組み込めます。

- Python 3.10 以上 / Bottle・Peewee・SQLite・Jinja2（データベースサーバー不要）
- 院内LAN・閉域網で完結。CSS/JS（Bootstrap・htmx）は同梱し、外部CDN・外部APIへは一切通信しません
- 専用サーバー不要。事務用PC 1台でも動く軽さ（データは SQLite ファイル1つ）
- スマホ・タブレット・PC 対応（スマホでは下部タブで片手操作）

## 3分で試す

```bash
git clone https://github.com/monou-jp/NaisenNavi.git
cd NaisenNavi
python -m pip install -r requirements.txt
python manage.py run --demo
```

ブラウザで <http://localhost:8088/> を開き、`admin` / `demo-admin1` でログインします
（架空の「さくら台総合病院」のデータです。権限ごとのアカウントは [インストールガイド](docs/installation.md#4-まずデモで試す) を参照）。

本番で使うときは `--demo` を付けずに `python manage.py run` で起動し、表示される初期設定画面から始めます。

## 主な機能

### 検索
- 部署名・略称・個人名・ふりがな・番号の**部分一致**。ひらがな／カタカナ／半角カナ／全角数字の違いを吸収
- **担当業務キーワード検索**（「診断書」→医事課 文書窓口、「駐車場」→警備室 など）と**同義語辞書**（「給料」でも「給与」担当が出る）
- スペース区切りの絞り込み、入力中に結果が変わるライブ検索、スマホでは番号タップで発信
- **お気に入り**、**番号から逆引き**（内線・PHS・外線。以前その番号を使っていた部署も表示）

### 予定変更・履歴
- 編集画面の**適用日**に未来日を入れると予定変更として登録し、当日に自動で切り替え
- 部署更新担当からの**変更依頼と承認**（設定でOFF可）
- すべての変更を差分付きで履歴に保存。**過去の任意の日付の内線表**、予定変更を仮適用した**来月の内線表**も表示・印刷
- **CSV で一括更新**（人事異動）。取込前に差分・警告・エラーを確認

### 印刷
- A4 部署別2段組／A3 建物別4段組／医師・管理職 院内携帯一覧／**名札裏ポケット版（86×54mm）**／五十音順 部署索引／外部向け窓口一覧
- 用紙・段数・文字サイズ・グループ化・並び順・印刷項目・公開範囲を**レイアウトとして保存**。PDF はブラウザの「PDFに保存」で

### 公開範囲と権限
- 番号ごとに **外部案内可／院内／限定**（医師の院内携帯など）を設定し、役割（職員・交換受付・部署更新担当・管理者）で表示を制御
- **外部公開用の番号一覧**を HTML・CMS貼り付け用部品・CSV・JSON で書き出し

### 緊急・時間外
- 日中／夜間／休日を自動判定し、夜間・休日はホーム画面の先頭に当直と夜間窓口を表示
- **当直・オンコール**（日付切替時刻つき）、夜間窓口、**院内緊急コード**、**災害時緊急連絡網（ツリー）**、外部機関
- 当番表は画面登録・CSV取込・API取込（シフト管理システム連携）

### 管理
- 端末台帳（PHS・院内スマホの貸与・修理・交換履歴）
- 監査ログ（限定番号を含む画面の閲覧・印刷・CSV入出力など）、ログイン失敗ロック、CSRF 対策
- ログインなし閲覧（院内の共用端末向け、ネットワーク限定）
- バックアップ（手動・毎日自動・世代管理）と復元、データ点検（重複番号など）
- JSON API・グループウェアへのマウント／iframe 埋め込み

## ドキュメント

| ドキュメント | 内容 |
|---|---|
| [インストールガイド](docs/installation.md) | 必要なもの、インストール、デモ、初期設定、閉域網へのインストール、バージョンアップ |
| [配置・運用環境ガイド](docs/deployment.md) | Windows・Linux での常駐、HTTPS 化、CGI、定期実行、グループウェア組み込み |
| [運用ガイド](docs/operations.md) | 初期設定の流れ、役割と公開範囲、日々の運用、印刷、当直、バックアップ、監査ログ、管理コマンド |
| [設定リファレンス](docs/configuration.md) | 環境変数と管理画面の設定 |
| [CSV の形式](docs/csv-format.md) | 電話帳・当番表・端末台帳・休日 |
| [API リファレンス](docs/api.md) | 他システム連携用の JSON API |
| [セキュリティガイド](docs/security.md) | 導入時チェックリスト、実装している対策 |
| [開発者向けドキュメント](docs/development.md) | 構成、設計方針、テスト、リリース手順 |
| [変更履歴](CHANGELOG.md) | バージョンごとの変更点 |

## ライセンス

内線ナビは **デュアルライセンス** で提供しています。

- **オープンソース版**：[GNU Affero General Public License v3.0 以降](LICENSE)（AGPL-3.0-or-later）。無償で利用・改変・再配布できます。
  改変して利用者に提供する場合（ネットワーク越しの提供を含む）は、改変後のソースコードを公開する必要があります
- **商用ライセンス**：AGPL の条件（ソースコードの開示）を課さない有償ライセンスです。自社製品・サービスへの組み込みなどにご利用ください

詳しくは [COMMERCIAL_LICENSE.md](COMMERCIAL_LICENSE.md) を参照してください。
同梱の Bootstrap（MIT）・htmx（0BSD）はそれぞれのライセンスに従います（[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)）。

```text
Copyright (C) 2026 門王 (monou.jp)

This program is free software: you can redistribute it and/or modify it under the terms of the
GNU Affero General Public License as published by the Free Software Foundation, either version 3
of the License, or (at your option) any later version.

This program is distributed in the hope that it will be useful, but WITHOUT ANY WARRANTY;
without even the implied warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.
See the GNU Affero General Public License for more details.
```

## 貢献

不具合報告・改善提案・プルリクエストを歓迎します。[CONTRIBUTING.md](CONTRIBUTING.md) をお読みください。
プルリクエストには [コントリビューターライセンス契約（CLA）](CLA.md) への同意が必要です。
脆弱性は公開の Issue ではなく [SECURITY.md](SECURITY.md) の手順で報告してください。

## サポート・お問い合わせ

- 使い方の質問・不具合：[GitHub Issues](https://github.com/monou-jp/NaisenNavi/issues)
- 導入支援・カスタマイズ・既存 Excel 内線表からの移行代行・商用ライセンス：[門王（monou.jp）](https://monou.jp)
