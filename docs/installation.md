# インストールガイド

内線ナビを自分のPC・サーバーにインストールして試し、本番運用を始めるまでの手順です。

- [1. 必要なもの](#1-必要なもの)
- [2. ダウンロード](#2-ダウンロード)
- [3. インストール](#3-インストール)
- [4. まずデモで試す](#4-まずデモで試す)
- [5. 本番用に起動して初期設定する](#5-本番用に起動して初期設定する)
- [6. 他のPCからアクセスする](#6-他のpcからアクセスする)
- [7. インターネットにつながらないサーバーへのインストール](#7-インターネットにつながらないサーバーへのインストール)
- [8. バージョンアップ](#8-バージョンアップ)
- [9. アンインストール](#9-アンインストール)
- [困ったとき](#困ったとき)

## 1. 必要なもの

| 項目 | 内容 |
|---|---|
| OS | Windows 10/11・Windows Server 2016 以降、Linux、macOS のいずれか |
| Python | **3.10 以上**（[python.org](https://www.python.org/downloads/) から入手） |
| ディスク | アプリ 1MB 程度＋データ（数千件規模で数十MB、バックアップ世代分を加算） |
| メモリ | 256MB 程度の空き |
| ブラウザ | Edge・Chrome・Safari・Firefox の最新版（スマホ・タブレットも可） |

データベースは SQLite（ファイル1つ）を使うため、別途データベースサーバーは不要です。

> **Windows で Python をインストールするとき**は、インストーラーの最初の画面で
> 「**Add python.exe to PATH**」にチェックを入れてください。

インストールできたか確認します（コマンドプロンプト・PowerShell・ターミナルで）。

```bash
python --version      # Python 3.10.x 以上と表示されればOK（Linux/macOS では python3 の場合あり）
```

## 2. ダウンロード

### Git を使う場合

```bash
git clone https://github.com/monou-jp/NaisenNavi.git
cd NaisenNavi
```

### Git を使わない場合

1. [GitHub のページ](https://github.com/monou-jp/NaisenNavi) の「Code」→「Download ZIP」、
   または [Releases](https://github.com/monou-jp/NaisenNavi/releases) から最新版の ZIP をダウンロード
2. 任意の場所に展開します（例：`C:\naisennavi`、`/opt/naisennavi`）
3. コマンドプロンプト等で展開したフォルダに移動します

   ```bat
   cd C:\naisennavi
   ```

## 3. インストール

仮想環境（venv）を作ってから必要なライブラリを入れることをおすすめします。

**Windows（コマンドプロンプト / PowerShell）**

```bat
python -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
```

> PowerShell で「スクリプトの実行が無効」と表示された場合は、`.venv\Scripts\activate` の代わりに
> `.venv\Scripts\python.exe` を直接使うか、`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` を実行してください。

**Linux / macOS**

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

インストールされるのは Bottle・Peewee・Jinja2 の3つ（と依存ライブラリ）だけです。

同時に使う人が多い場合（目安：常時数十人以上）は、高速なサーバー waitress も入れておくと自動的に使われます。

```bash
python -m pip install waitress
```

## 4. まずデモで試す

架空の病院「さくら台総合病院」のデータで、すべての機能を試せます。
デモ用のデータは `data/demo.db` に作られ、本番用のデータには影響しません。

```bash
python manage.py run --demo
```

ブラウザで <http://localhost:8088/> を開き、次のアカウントでログインします。

| ユーザー | パスワード | 権限 | 試せること |
|---|---|---|---|
| admin | demo-admin1 | 管理者 | すべての機能・管理画面 |
| operator | demo-oper1 | 交換・受付 | 限定番号（医師の院内携帯など）の閲覧、端末台帳 |
| editor | demo-edit1 | 部署更新担当（3階病棟） | 自部署の番号の変更依頼 |
| staff | demo-staff1 | 職員 | 検索・印刷・お気に入り |

試してみる操作の例：

- 検索で「駐車場」「給料」「診断書」（担当業務キーワード・同義語）、「3階 師長」（絞り込み）、「1201」（番号）
- 「逆引き」で `0000-00-1200`
- 「印刷」で「ポケット内線表（名札裏）」、時点に来月1日を指定して「来月の内線表」
- `staff` と `operator` で同じ人を検索し、見える番号の違いを確認
- `editor` で3階病棟の番号を変更 → `admin` で承認

停止するには `Ctrl + C` を押します。デモモードでは6時間ごとにデータが初期化されます。

## 5. 本番用に起動して初期設定する

```bash
python manage.py run
```

ブラウザで <http://localhost:8088/> を開くと **初期設定画面** が表示されます。
病院名・診療時間・土曜の扱い・当直の日付切替時刻・最初の管理者アカウントを登録してください。

> **重要**：初期設定画面は、管理者が1人も登録されていない間は誰でも開けます。
> 他のPCから接続できる状態で起動する場合は、**起動したらすぐに初期設定を済ませてください。**

初期設定後の作業（既存の Excel 内線表の取込、ユーザー登録、休日マスタの確認など）は
[運用ガイド](operations.md#初期設定) を参照してください。

データは `data/naisennavi.db` に保存されます。保存先を変える場合は [設定リファレンス](configuration.md) を参照してください。

## 6. 他のPCからアクセスする

既定では、起動したPC自身（localhost）からしか開けません。院内LANの他のPC・スマホから使うには、
すべてのネットワークで待ち受けるように起動します。

```bash
python manage.py run --host 0.0.0.0 --port 8088
```

他のPCからは `http://サーバーのIPアドレス:8088/` で開けます。

- **Windows**：初回起動時に「Windows セキュリティの重要な警告」が出たら「プライベート ネットワーク」へのアクセスを許可します。
  出ない場合は「Windows Defender ファイアウォール」で TCP 8088 の受信を許可してください
- **Linux**：`firewalld` や `ufw` で TCP 8088 を院内LANからだけ許可してください
- サーバーの IP アドレスは固定にしてください（DHCP で変わるとブックマークが使えなくなります）

常駐（PC起動時に自動起動）、HTTPS 化、Apache・IIS・nginx との組み合わせは [配置・運用環境ガイド](deployment.md) を参照してください。

> インターネットに直接公開することは想定していません。院外から使う必要がある場合は VPN 経由にしてください。
> 詳しくは [セキュリティガイド](security.md) を参照してください。

## 7. インターネットにつながらないサーバーへのインストール

閉域網のサーバーでは、インターネットにつながる別のPC（**サーバーと同じ OS・同じ Python のバージョン**）で
ライブラリをダウンロードして持ち込みます。

```bash
# インターネットにつながるPCで
python -m pip download -r requirements.txt -d wheels
# （waitress も使う場合）
python -m pip download waitress -d wheels
```

`wheels` フォルダと内線ナビ一式をサーバーにコピーして、

```bash
python -m pip install --no-index --find-links wheels -r requirements.txt
```

内線ナビは実行中に外部へ通信しません（画面の CSS・JavaScript も同梱しています）。

## 8. バージョンアップ

1. **バックアップを取ります**（管理 → バックアップ →「今すぐバックアップ」、または `python manage.py backup`）
2. サーバーを停止します
3. 新しいバージョンのファイルで上書きします（`git pull`、または ZIP を展開して上書き）。
   **`data/` フォルダは消さないでください**
4. ライブラリを更新します：`python -m pip install -r requirements.txt`
5. サーバーを起動します。新しいバージョンで追加された列は、起動時に自動でデータベースに追加されます

変更点は [CHANGELOG.md](../CHANGELOG.md) で確認できます。問題があった場合は旧バージョンのファイルに戻し、
手順1のバックアップから復元してください（`python manage.py restore バックアップファイル`）。

## 9. アンインストール

1. サーバーを停止し、常駐の設定（タスクスケジューラ・systemd）を削除します
2. 必要ならデータを保管します（`data/` フォルダ、またはバックアップファイル）
3. 内線ナビのフォルダを削除します

データには職員の氏名・番号が含まれます。PC・サーバーを廃棄する場合は、データを確実に消去してください。

## 困ったとき

| 症状 | 対処 |
|---|---|
| `python` が見つからない | Windows では `py` コマンドを試すか、Python を「Add python.exe to PATH」付きで再インストール |
| `No module named bottle` など | 仮想環境を有効にしていない、または `pip install -r requirements.txt` をしていない |
| `Address already in use` / ポートが使用中 | `--port 8089` のように別のポートを指定 |
| 他のPCから開けない | `--host 0.0.0.0` で起動しているか、ファイアウォールで許可しているか確認 |
| 「デモモードが有効ですが…初期化を中止しました」 | 環境変数 `NAISEN_DEMO=1` が設定されています。本番では設定しないでください |
| 管理者のパスワードを忘れた | サーバー上で `python manage.py create-admin 新しいユーザー名` で管理者を追加し、その管理者で元のアカウントのパスワードを再設定 |
| ログインできない（ロック） | 連続失敗でロックされています（既定15分）。管理者が「ユーザー」画面でロック解除できます |

解決しない場合は [Issues](https://github.com/monou-jp/NaisenNavi/issues) でご相談ください（個人情報は書かないでください）。
