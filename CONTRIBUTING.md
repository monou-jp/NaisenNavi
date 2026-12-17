# 貢献ガイド（Contributing）

内線ナビへの関心をお寄せいただきありがとうございます。不具合報告・改善提案・プルリクエストを歓迎します。

## はじめに必ずお読みください

### コントリビューターライセンス契約（CLA）への同意

内線ナビは **AGPL-3.0-or-later** と **有償の商用ライセンス** のデュアルライセンスで提供しています
（[COMMERCIAL_LICENSE.md](COMMERCIAL_LICENSE.md)）。
いただいた貢献を両方のライセンスで提供できるよう、プルリクエストには [CLA](CLA.md) への同意が必要です。

- プルリクエストのテンプレートにある **CLA への同意のチェックボックス** をオンにしてください
- あわせて、CLA Assistant（bot）がコメントで署名をお願いします。初回のみ、指示されたコメント
  （`I have read the CLA Document and I hereby sign the CLA`）を投稿してください。以降のプルリクエストでは不要です
- 会社の業務として貢献する場合は、事前に会社の承諾を得てください（CLA 第5条）
- CLA に同意いただけない場合、そのプルリクエストは取り込めません

### 個人情報・病院の内部情報を含めない

Issue・プルリクエスト・スクリーンショット・サンプルデータに、**実在する患者・職員の氏名や電話番号、
病院の内部情報を絶対に含めないでください**。再現用のデータは `python manage.py run --demo` のデモデータ
（架空の病院）を使ってください。

### 脆弱性は公開の Issue に書かない

セキュリティ上の問題は [SECURITY.md](SECURITY.md) の手順で非公開で報告してください。

## 不具合報告・機能提案

[Issues](https://github.com/monou-jp/NaisenNavi/issues) からテンプレートを選んで登録してください。
次の情報があると調査が早くなります。

- 内線ナビのバージョン（画面下部に表示）、Python のバージョン、OS
- 起動方法（`manage.py run`、waitress、CGI、リバースプロキシの有無など）
- 再現手順（デモデータで再現できるとベストです）と、期待した動作・実際の動作
- エラー画面・ログ（個人情報は伏せてください）

## 開発環境

```bash
git clone https://github.com/monou-jp/NaisenNavi.git
cd NaisenNavi
python -m venv .venv
# Windows: .venv\Scripts\activate   Linux/macOS: source .venv/bin/activate
python -m pip install -r requirements.txt
python manage.py run --demo        # http://localhost:8088/  admin / demo-admin1
python -m unittest discover tests  # テスト
```

構成・設計方針は [docs/development.md](docs/development.md) を参照してください。

## プルリクエストの流れ

1. 大きな変更は、先に Issue で方針を相談してください（取り込めない変更に時間を使わないため）
2. `main` からブランチを作成します（例：`fix/lookup-partial-match`、`feat/vcard-export`）
3. 変更し、テストを追加・更新します
4. `python -m unittest discover tests` がすべて成功することを確認します
5. 利用者に影響する変更は [CHANGELOG.md](CHANGELOG.md) の「未リリース」に追記します
6. プルリクエストを作成し、テンプレートの項目（CLA への同意を含む）を埋めます

### コードの方針

- **外部通信をしない**：CDN・外部API・テレメトリーを追加しないでください（閉域網での利用が前提です）
- **依存ライブラリを増やさない**：追加が必要な場合は Issue で相談してください。追加する場合は AGPL と両立し、
  かつ商用ライセンスでの提供を妨げないライセンス（MIT・BSD・Apache-2.0 等）に限ります
- **病院ごとのルールをコードに書かない**：診療時間・休日・呼び名などは設定・マスタで扱います
- **権限の確認を忘れない**：番号を表示する処理は必ず `Viewer.can_see()` を通し、限定番号が漏れないようにします
- **DB の列を追加するときは `default` か `null=True` を付ける**（既存DBへ自動で列が追加されます。
  列の削除・型変更が必要な場合は移行処理を別途書いてください）
- 新しいファイルの先頭には次のライセンス表示を入れてください

  ```python
  # SPDX-License-Identifier: AGPL-3.0-or-later
  # Copyright (C) 2026 門王 (monou.jp)
  ```

- Python 3.10 以上で動くこと。文字コードは UTF-8、改行は LF です

## 行動規範

互いに敬意を持って、建設的にやりとりしてください。医療現場の利用者が多いプロジェクトです。
専門用語には補足を添え、初めての方にもわかりやすい説明を心がけてください。
