# API リファレンス

グループウェア・シフト管理システムなど他システムとの連携用の JSON API です。

## 認証

管理 → APIトークン でトークンを発行し、HTTP ヘッダーで送ります。

```http
Authorization: Bearer nn_xxxxxxxxxxxxxxxx
```

（`X-API-Key: nn_xxxx` でも可）

トークンは発行時に一度だけ表示されます。DB にはハッシュ値だけを保存しています。漏れた場合は「無効化」して発行し直してください。

| 範囲（scope） | 読める番号 | 書き込み |
|---|---|---|
| `read_public` | 外部案内可のみ | — |
| `read_internal` | 院内まで | — |
| `read_all` | 限定も含むすべて | — |
| `duty_write` | 院内まで | 当番表の取込 |

ログイン中のブラウザからは、トークンなしでもセッションで GET の API を呼べます（同一オリジンのグループウェア向け。権限はログインユーザーのもの）。

API の利用はすべて監査ログに記録されます。

> API トークンは院内システムのサーバーにだけ保存し、HTTPS で通信してください（[セキュリティガイド](security.md)）。

## エンドポイント

| メソッド | パス | 内容 |
|---|---|---|
| GET | `/api/v1/directory?as_of=YYYY-MM-DD` | 電話帳（`as_of` 省略時は今日。過去・未来の日付も可） |
| GET | `/api/v1/search?q=…` | 検索（最大30件） |
| GET | `/api/v1/lookup?number=…` | 番号から逆引き |
| GET | `/api/v1/duty?date=YYYY-MM-DD` | 当番（`date` 省略時は当直の「今日」） |
| POST | `/api/v1/duty/import` | 当番表CSVの取込（`duty_write` のみ） |

### GET /api/v1/directory

```json
{
  "as_of": "2026-12-17",
  "mode": "current",
  "count": 83,
  "numbers": [
    {"id": 1, "number": "0000-00-1000", "kind": "rep", "kind_label": "代表", "label": "代表電話",
     "visibility": "public", "dept_code": "INFO", "dept_name": "総合案内・代表", "dept_short": "代表",
     "building": "本館", "floor": "1F", "person_no": "", "person_name": "", "person_title": "", "note": ""}
  ]
}
```

`mode` は `current`（今日）／`past`（スナップショット）／`future`（予定変更を仮適用）／`missing`（その日より前のスナップショットなし）。

### GET /api/v1/search?q=駐車場

```json
{"q": "駐車場", "results": [
  {"type": "dept", "name": "警備室", "title": "", "reasons": ["担当業務:駐車場ゲート"],
   "numbers": [{"label": "警備室", "kind": "ext", "number": "1999"}, {"label": "警備 PHS", "kind": "phs", "number": "7999"}]}
]}
```

`type` は `dept`／`person`／`number`／`duty`／`contact`。

### GET /api/v1/lookup?number=1201

```json
{"number": "1201",
 "matches": [{"match": "exact", "number": "1201", "label": "連携室", "department": "地域医療連携室", "person": ""}],
 "duty": [], "past": []}
```

`past` は、現在は使われていないが以前その番号を使っていた部署・人（番号変更後の問い合わせ対策）です。

### GET /api/v1/duty

```json
{"date": "2026-12-17", "duty": [
  {"code": "NAI", "name": "内科当直", "category": "night", "time": "17:15〜翌8:30（休日は8:30〜翌8:30）", "shared_number": "7001",
   "assignees": [{"name": "原田 誠", "staff_no": "D008", "number": "7001", "note": ""}]}
]}
```

### POST /api/v1/duty/import

当番表CSV（[形式](csv-format.md#当番表csv)）を multipart の `file`、またはリクエスト本文で送ります。

```bash
curl -H "Authorization: Bearer nn_xxxx" -F file=@duty.csv https://naisen.example.local/api/v1/duty/import
```

```json
{"imported": 62, "errors": []}
```

エラーのある行があった場合はステータス `207` で、取り込めた件数とエラーの内容を返します。

## エラー

エラー時は `{"error": "メッセージ", "status": 401}` の形の JSON を返します。

| ステータス | 意味 |
|---|---|
| 401 | トークンがない・無効 |
| 403 | 範囲（scope）が足りない |
| 404 | パスが存在しない |
| 207 | 当番表の一部の行を取り込めなかった |
