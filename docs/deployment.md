# 配置・運用環境ガイド

本番運用のための常駐化・HTTPS 化・他システムとの組み合わせ方です。インストール自体は [インストールガイド](installation.md) を参照してください。

- [構成の選び方](#構成の選び方)
- [Windows で常駐させる](#windows-で常駐させる)
- [Linux（systemd）で常駐させる](#linuxsystemdで常駐させる)
- [HTTPS 化（リバースプロキシ）](#https-化リバースプロキシ)
- [共有レンタルサーバー（Apache CGI）](#共有レンタルサーバーapache-cgi)
- [URL のパスを変える（/phonebook など）](#url-のパスを変えるphonebook-など)
- [定期実行（予定変更の適用・院外バックアップ）](#定期実行予定変更の適用院外バックアップ)
- [グループウェアへの組み込み](#グループウェアへの組み込み)
- [公開デモサイトを作る](#公開デモサイトを作る)

`deploy/` フォルダに設定例があります。

| ファイル | 用途 |
|---|---|
| `deploy/windows/start_windows.bat` | Windows の起動用バッチ |
| `deploy/systemd/naisennavi.service` | Linux の systemd 設定例 |
| `deploy/nginx/naisennavi.conf.sample` | nginx で HTTPS 化する設定例 |
| `deploy/cgi/index.cgi`, `deploy/cgi/htaccess.sample` | 共有レンタルサーバー（Apache CGI）用 |

## 構成の選び方

| 規模・環境 | おすすめ |
|---|---|
| 小規模（〜100床）、事務用PC 1台 | Windows ＋ `start_windows.bat` をタスクスケジューラで常駐 |
| 中規模以上、サーバーあり | Linux（または Windows Server）＋ waitress ＋ リバースプロキシで HTTPS |
| 既存の Apache 共有サーバーしかない | CGI（アクセスのたびにプロセスが起動するため、利用者が少ない場合のみ） |

どの構成でも、データは `NAISEN_DATA_DIR`（既定 `data/`）の SQLite ファイル1つです。

## Windows で常駐させる

1. [インストールガイド](installation.md) の手順でインストールし、一度 `python manage.py run` で起動して初期設定を済ませます
2. `deploy\windows\start_windows.bat` を開き、必要なら `python` を仮想環境のもの（例：`C:\naisennavi\.venv\Scripts\python.exe`）に書き換えます
3. 「タスク スケジューラ」→「タスクの作成」
   - 全般：「ユーザーがログオンしているかどうかにかかわらず実行する」、「最上位の特権で実行する」は不要
   - トリガー：「スタートアップ時」
   - 操作：プログラムの開始 → `C:\naisennavi\deploy\windows\start_windows.bat`
   - 設定：「タスクを停止するまでの時間」のチェックを外す
4. PC を再起動し、他のPCから `http://サーバーのIP:8088/` が開けることを確認します

同時アクセスが多い場合は `pip install waitress` しておくと自動で使われます。

## Linux（systemd）で常駐させる

```bash
# 専用ユーザーとフォルダ
sudo useradd --system --home /opt/naisennavi --shell /usr/sbin/nologin naisen
sudo git clone https://github.com/monou-jp/NaisenNavi.git /opt/naisennavi
sudo python3 -m venv /opt/naisennavi/.venv
sudo /opt/naisennavi/.venv/bin/pip install -r /opt/naisennavi/requirements.txt waitress
sudo mkdir -p /var/lib/naisennavi
sudo chown naisen:naisen /var/lib/naisennavi
sudo chmod 700 /var/lib/naisennavi

# サービス登録
sudo cp /opt/naisennavi/deploy/systemd/naisennavi.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now naisennavi
sudo systemctl status naisennavi
```

設定例では `127.0.0.1:8088` で待ち受け、前段の nginx から HTTPS で公開する想定です。
リバースプロキシを置かずに直接公開する場合は、`ExecStart` の `--host` を `0.0.0.0` にし、
`NAISEN_TRUSTED_PROXIES` と `NAISEN_COOKIE_SECURE` の行を削除してください。

ログは `journalctl -u naisennavi` で確認できます。

## HTTPS 化（リバースプロキシ）

院内LANでもパスワードやセッションが平文で流れないよう、HTTPS での運用をおすすめします。
内線ナビ自体は HTTPS を扱わないため、前段に nginx・IIS・Apache などのリバースプロキシを置きます。

アプリ側では次の環境変数を設定します。

| 変数 | 値 | 理由 |
|---|---|---|
| `NAISEN_COOKIE_SECURE` | `1` | ログイン Cookie を HTTPS でだけ送る |
| `NAISEN_TRUSTED_PROXIES` | リバースプロキシのIP（例 `127.0.0.1/32`） | 監査ログ・ログインなし閲覧の判定に、本当の接続元IPを使うため |

> `NAISEN_TRUSTED_PROXIES` を設定しないと、すべてのアクセスがリバースプロキシのIPから来たものとして扱われます。
> 逆に、プロキシ以外のIPを登録すると、`X-Forwarded-For` ヘッダーを偽装してIP制限を回避できてしまいます。
> **必ずリバースプロキシのIPだけを登録してください。**

- **nginx**：`deploy/nginx/naisennavi.conf.sample` を参照
- **IIS**：「URL Rewrite」と「Application Request Routing（ARR）」をインストールし、
  サーバーファームまたは書き換え規則で `http://127.0.0.1:8088/` へ転送します。
  ARR の「Preserve client IP in the following header」は `X-Forwarded-For` にします
- **Apache**：`mod_proxy` で `ProxyPass / http://127.0.0.1:8088/` と `ProxyPassReverse` を設定します

証明書は院内の認証局で発行したもの、または組織で利用している証明書を使ってください。

## 共有レンタルサーバー（Apache CGI）

常駐プロセスを動かせないサーバーでも、CGI として動かせます（予定変更の適用・自動バックアップ・デモの初期化は、
常駐プロセスに頼らず「アクセス時に判定」する方式です）。

1. アプリ一式を**公開ディレクトリの外**に置きます（例：`~/naisennavi/`）
2. サーバー上で `pip install --user -r requirements.txt`（またはサーバーの案内に従ってライブラリを入れる）
3. 公開ディレクトリにフォルダを作り（例：`~/public_html/naisen/`）、次の2つをコピーします
   - `deploy/cgi/index.cgi` → `index.cgi`（パーミッション **755**、改行コード **LF**）
   - `deploy/cgi/htaccess.sample` → `.htaccess`
4. `index.cgi` 内の `APP_DIR`（アプリの場所）と `NAISEN_BASE_PATH`（公開URLのパス）を環境に合わせて書き換えます
5. `https://ドメイン/naisen/` を開き、初期設定をします

- `data/` は Web から見えない場所に置いてください（`APP_DIR` を公開ディレクトリの外にすれば安全です）
- SQLite の WAL モードを使うため、`data/` は NFS などのネットワークファイルシステム上に置かないでください
- 先頭行の `#!/usr/bin/env python3` で Python 3.10 以上が起動しない場合は、フルパスに書き換えてください

## URL のパスを変える（/phonebook など）

`http://server/phonebook/` のようにパスの下で公開する場合は、環境変数 `NAISEN_BASE_PATH=/phonebook` を設定し、
リバースプロキシでは `/phonebook/` を内線ナビへ転送します（パスを付けたまま転送する場合は、`proxy_pass` の末尾の `/` に注意）。
WSGI の `SCRIPT_NAME` が正しく渡される環境（mount、CGI）では設定不要です。

## 定期実行（予定変更の適用・院外バックアップ）

予定変更の適用と自動バックアップは「その日最初のアクセス時」に行われます。
アクセスがなくても確実に動かしたい場合や、院外の媒体にバックアップを残したい場合は、OS の定期実行を使います。

**Linux（cron）**

```cron
# 毎日 0:05 に予定変更を適用、1:00 に別サーバーへバックアップ
5 0 * * *  naisen cd /opt/naisennavi && NAISEN_DATA_DIR=/var/lib/naisennavi .venv/bin/python manage.py apply-due
0 1 * * *  naisen cd /opt/naisennavi && NAISEN_DATA_DIR=/var/lib/naisennavi .venv/bin/python manage.py backup --dir /mnt/backup/naisennavi
```

**Windows（タスクスケジューラ）**

- プログラム：`C:\naisennavi\.venv\Scripts\python.exe`
- 引数：`manage.py backup --dir \\fileserver\backup\naisen`
- 開始（作業フォルダー）：`C:\naisennavi`

`--dir` で指定した場所のバックアップは世代管理（古いものの自動削除）の対象外です。保存先側で整理してください。
ランサムウェア対策として、少なくとも1つはネットワークから切り離した媒体に保管することをおすすめします。

## グループウェアへの組み込み

### 同じ Python プロセスにマウント（Bottle 製のグループウェアなど）

```python
from naisennavi import create_app
parent_app.mount("/phonebook/", create_app())
```

ログイン・権限は内線ナビ側のものを使います。

### iframe で埋め込む

URL に `?embed=1` を付けると、ヘッダー・フッターなしで表示します（`?embed=0` で解除）。

グループウェアが**別のホスト名・ポート**で動いている場合は、管理 → 設定 →
「iframe 埋め込みを許可する親サイト」にグループウェアのURL（例：`https://gw.example.local`）を登録してください。
登録したサイト以外からの埋め込みは、クリックジャッキング対策のため拒否されます。

> 別サイトの iframe 内では、ブラウザの仕様（SameSite Cookie）によりログイン状態が保持されない場合があります。
> その場合は「ログインなし閲覧」を院内ネットワークに限定して有効にするか、同じホスト名の下（リバースプロキシのパス）で公開してください。

### API で連携

[API リファレンス](api.md) を参照してください。

## 公開デモサイトを作る

インターネット上にデモサイトを公開する場合は、環境変数 `NAISEN_DEMO=1` を設定します。

- 架空のデータで自動的に初期化され、`NAISEN_DEMO_RESET_HOURS`（既定6時間）ごとに初期化し直します
- パスワード変更・デモアカウントの変更・バックアップのダウンロード・復元はできません
- ログイン画面にデモ用アカウントが表示されます
- 安全のため、デモ以外のデータを含むDBに対してはデモモードで起動しても初期化せず、エラーで停止します

> **本番データのあるサーバーでは絶対に `NAISEN_DEMO=1` を設定しないでください。** デモ用には必ず別の `NAISEN_DATA_DIR` を使ってください。
