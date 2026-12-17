# サードパーティ製ソフトウェア

## 同梱しているもの（`naisennavi/static/vendor/`）

| ソフトウェア | バージョン | ライセンス | ライセンス文 |
|---|---|---|---|
| [Bootstrap](https://getbootstrap.com/) | 5.3.8 | MIT | [LICENSE.bootstrap](naisennavi/static/vendor/LICENSE.bootstrap) |
| [htmx](https://htmx.org/) | 2.0.11 | 0BSD（Zero-Clause BSD） | [LICENSE.htmx](naisennavi/static/vendor/LICENSE.htmx) |

院内LAN・閉域網で外部CDNに接続せずに動かすため、ファイルをそのまま同梱しています。
更新する場合は公式配布物の `*.min.js` / `*.min.css` と LICENSE を差し替え、この表のバージョンも更新してください。

## 実行時に pip でインストールするもの（`requirements.txt`）

同梱はしていません。利用時に各自でインストールされます。

| ソフトウェア | ライセンス |
|---|---|
| [Bottle](https://bottlepy.org/) | MIT |
| [Peewee](https://github.com/coleifer/peewee) | MIT |
| [Jinja2](https://jinja.palletsprojects.com/)（依存: MarkupSafe） | BSD-3-Clause |
| [waitress](https://github.com/Pylons/waitress)（任意） | ZPL 2.1 |

いずれも AGPL-3.0 と組み合わせて利用できるライセンスです。
