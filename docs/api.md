# API Reference

目前 backend 是 FastAPI REST API。這份文件只描述 repository 目前實作的 endpoint，不預先承諾尚未實作的 authentication、QR code、voucher detail 或 redemption history API。

## 共通規則

- Authentication / authorization 尚未實作。
- MVP 暫時由 path 與 request body 直接提供 `merchant_id`、`user_id`。
- `merchant_id`、`voucher_id`、`user_id` 必須為正整數；違反時 FastAPI 回傳 `422 Unprocessable Entity`。
- JSON validation 失敗時回傳 `422 Unprocessable Entity`。
- CORS 目前允許 `http://localhost:3000` 與 `http://127.0.0.1:3000`，methods 為 `GET`、`POST`，headers 包含 `Content-Type`、`Idempotency-Key`。

## `GET /health`

用途：確認 backend process 可回應。

Response `200 OK`：

```json
{
  "status": "ok"
}
```

## `POST /merchants/{merchant_id}/purchases`

用途：店員建立一筆寄杯。backend 會在同一 transaction 建立 `Purchase` 與 `Voucher`。

### Request body

```json
{
  "user_id": 1,
  "product_name": "美式咖啡",
  "purchased_cups": 10,
  "expires_at": "2100-01-01T16:00:00Z"
}
```

| 欄位 | 型別 | 規則 |
| --- | --- | --- |
| `user_id` | integer | 必填，`> 0` |
| `product_name` | string | 必填，長度 1～100 |
| `purchased_cups` | integer | 必填，`> 0` |
| `expires_at` | datetime | 必填、timezone-aware；代表排他性到期 instant，不得早於 backend 建立的 UTC `purchased_at` |

`purchased_at` 由 backend 使用 UTC 現在時間建立，不接受 client 傳入。

### 到期日與時區

MVP 固定使用商家時區 `Asia/Taipei`。使用者選擇的日期 `D` 代表當地最後有效日；client 必須將 `expires_at` 傳為 `D+1` 當地 `00:00` 的 UTC instant，且 `expires_at` 是排他性上界。例如選擇 `2099-12-31`，API 傳送 `2100-01-01T16:00:00Z`。backend 以 UTC instant 判斷：`now < expires_at` 仍可兌換，`now == expires_at` 或 `now > expires_at` 視為已過期。

### Response `201 Created`

```json
{
  "voucher_id": 1,
  "purchase_id": 1,
  "merchant_id": 1,
  "user_id": 1,
  "product_name": "美式咖啡",
  "purchased_cups": 10,
  "remaining_cups": 10,
  "expires_at": "2100-01-01T16:00:00Z",
  "status": "active"
}
```

### Errors

- `404 Not Found`：`merchant_id` 不存在，或 `user_id` 不存在。
- `422 Unprocessable Entity`：杯數小於等於 0、缺少欄位、欄位格式錯誤，或 `expires_at` 早於 `purchased_at`。
- `500 Internal Server Error`：資料庫中出現不符合既有 schema contract 的 Purchase，例如缺少 `expires_at`。

## `GET /users/{user_id}/vouchers`

用途：查詢指定消費者持有的寄杯列表。這是目前唯一的 voucher query endpoint，尚未提供 voucher detail endpoint。

### Response `200 OK`

```json
{
  "items": [
    {
      "voucher_id": 1,
      "purchase_id": 1,
      "merchant_id": 1,
      "user_id": 1,
      "product_name": "美式咖啡",
      "purchased_cups": 10,
      "remaining_cups": 10,
      "expires_at": "2099-12-31T23:59:59Z",
      "status": "active"
    }
  ]
}
```

### Errors

- `404 Not Found`：`user_id` 不存在。
- `422 Unprocessable Entity`：`user_id` 不是正整數。
- `500 Internal Server Error`：資料庫資料缺少 API 必要欄位，例如 Purchase 缺少 `expires_at`。

`remaining_cups` 不儲存於 `Voucher`，每次查詢概念上由下式推導：

```text
remaining_cups = purchased_cups - SUM(redemptions.redeemed_cups)
```

當 active Voucher 的 `expires_at` 已到期，query response 會顯示 `expired`；單純查詢不會持久化狀態變更。核銷時發現到期則會持久化後回傳 `409`。

## `POST /merchants/{merchant_id}/vouchers/{voucher_id}/redemptions`

用途：店員確認核銷 1 杯。

### Request

```http
POST /merchants/1/vouchers/1/redemptions
Idempotency-Key: redeem-2026-001
Content-Type: application/json
```

Request body 使用空 JSON `{}`；`redeemed_cups` 固定由 server 設為 `1`，client 不可指定。

`Idempotency-Key` 是必填 header，長度 1～255。唯一範圍是 `(merchant_id, idempotency_key)`。

### Response `201 Created`

```json
{
  "redemption_id": 1,
  "voucher_id": 1,
  "merchant_id": 1,
  "user_id": 1,
  "redeemed_cups": 1,
  "remaining_cups": 9,
  "status": "active",
  "redeemed_at": "2026-11-03T10:00:00Z"
}
```

### Idempotency responses

- 同一 merchant、同一 key、同一 Voucher 重送：不新增 Redemption，回傳當下重新計算的結果，HTTP `200 OK`。
- 同一 merchant 的 key 用於不同 Voucher：HTTP `409 Conflict`。
- PostgreSQL unique constraint race：以 nested transaction 捕捉 `IntegrityError`，再查詢既有 Redemption；若能對應同一 Voucher，視為 `200 OK` replay，否則回 `409`。

### Errors

- `404 Not Found`：Voucher 不存在，或 Voucher 不屬於 path 指定的 merchant。
- `409 Conflict`：Voucher 已 expired、已 exhausted、剩餘杯數不足、key 用於不同 Voucher，或 idempotency key conflict。
- `422 Unprocessable Entity`：缺少或不符合長度規則的 `Idempotency-Key`，或 path ID 不合法。
- `500 Internal Server Error`：資料庫資料不完整，例如 Voucher 對應的 Purchase 不存在／缺少到期日，或 Redemption 缺少 `redeemed_at`。

核銷 transaction 的檢查與寫入順序為：

1. `SELECT ... FOR UPDATE` 鎖定指定 Voucher。
2. 檢查既有 idempotency key。
3. 檢查 expired／exhausted。
4. 重新計算 redeemed total 與 remaining cups。
5. 建立 Redemption。
6. 最後一杯時將 Voucher status 設為 `exhausted`。
7. 同一 transaction commit。

## 尚未實作的 API

目前沒有以下 endpoint，文件不將它們視為已完成：

- authentication / authorization
- voucher detail
- QR code generation or scanning
- redemption history list
- payment、POS 或多店家管理 API
