# 資料模型

本文件描述目前 SQLAlchemy models 與 Alembic schema 的實際資料模型。MVP 只支援單一店家與單一商品流程；下圖的關係來自目前的 foreign keys 與 unique constraints，並不代表尚未實作的 auth 或 QR domain。

## Entity relationship

```mermaid
erDiagram
    USER ||--o{ PURCHASE : owns
    MERCHANT ||--o{ PURCHASE : creates
    PURCHASE ||--|| VOUCHER : produces
    USER ||--o{ VOUCHER : holds
    MERCHANT ||--o{ VOUCHER : issues
    VOUCHER ||--o{ REDEMPTION : has
    USER ||--o{ REDEMPTION : receives
    MERCHANT ||--o{ REDEMPTION : confirms

    USER {
        int id PK
        string display_name
        string email UK
        datetime created_at
        datetime updated_at
    }
    MERCHANT {
        int id PK
        string name
        datetime created_at
        datetime updated_at
    }
    PURCHASE {
        int id PK
        int merchant_id FK
        int user_id FK
        string product_name
        int purchased_cups
        datetime purchased_at
        datetime expires_at
        datetime created_at
        datetime updated_at
    }
    VOUCHER {
        int id PK
        int purchase_id FK,UK
        int user_id FK
        int merchant_id FK
        string status
        datetime created_at
        datetime updated_at
    }
    REDEMPTION {
        int id PK
        int voucher_id FK
        int merchant_id FK
        int user_id FK
        string idempotency_key
        int redeemed_cups
        datetime redeemed_at
        datetime created_at
    }
```

目前 SQLAlchemy models 使用 foreign key columns，但沒有宣告 ORM `relationship()`；上圖表達的是資料庫關聯，不是可直接呼叫的 ORM relationship API。

## Entities and constraints

### User

消費者的最小識別資料：

- `id`：primary key
- `display_name`：必填，最多 100 字元
- `email`：nullable、unique，最多 255 字元
- `created_at`、`updated_at`

### Merchant

發行與確認核銷的店家：

- `id`：primary key
- `name`：必填，最多 100 字元
- `created_at`、`updated_at`

目前沒有多分店或店員權限模型。

### Purchase

原始寄杯購買紀錄：

- `id`：primary key
- `merchant_id`：foreign key → `merchants.id`
- `user_id`：foreign key → `users.id`
- `product_name`：必填，最多 100 字元
- `purchased_cups`：integer；API validation 要求 `> 0`
- `purchased_at`：由 backend 使用 UTC 建立
- `expires_at`：datetime
- `created_at`、`updated_at`

API 的 `expires_at` 必填且不得早於 `purchased_at`。目前歷史 model/migration 將 database column 定義為 nullable，這是 schema 的相容性現況；API 不接受缺少 expires_at，若資料庫出現缺值，response 會視為內部資料錯誤。

建立寄杯時，`Purchase` 先 flush 取得 ID，再與對應 `Voucher` 在同一 transaction commit。

### Voucher

消費者持有的數位憑證：

- `id`：primary key
- `purchase_id`：foreign key → `purchases.id`，unique；因此一筆 Purchase 對應一張 Voucher
- `user_id`：foreign key → `users.id`
- `merchant_id`：foreign key → `merchants.id`
- `status`：目前使用 `active`、`expired`、`exhausted`
- `created_at`、`updated_at`

Voucher 沒有 `remaining_cups` 欄位，也不是剩餘杯數的唯一真相來源。

### Redemption

一次由店家確認成立的 1 杯核銷：

- `id`：primary key
- `voucher_id`：foreign key → `vouchers.id`
- `merchant_id`：foreign key → `merchants.id`
- `user_id`：foreign key → `users.id`
- `idempotency_key`：必填，最多 255 字元
- `redeemed_cups`：由 server 固定為 `1`
- `redeemed_at`、`created_at`

資料庫 constraint：

```text
uq_redemptions_merchant_idempotency_key
UNIQUE (merchant_id, idempotency_key)
```

這個 constraint 是同一 merchant 的 idempotency key 最終保護；application layer 會處理 `IntegrityError` race，避免 concurrent same-key request 變成未處理的 500。

## Remaining cups

目前不儲存 `remaining_cups` database column。API 每次依據 Redemption 聚合推導：

```text
remaining_cups = purchased_cups - SUM(redemptions.redeemed_cups)
```

核銷時先鎖定 Voucher，再重算 redeemed total，確認 remaining 不小於 1 後才建立 1 筆 Redemption。成功核銷最後一杯時，Voucher status 會在同一 transaction 設為 `exhausted`。

## Voucher status behavior

正常狀態轉換：

```text
active → expired
active → exhausted
```

- `now >= expires_at` 時不得核銷。
- active Voucher 在核銷時發現已過期，會先持久化 `expired`，commit 後回傳 `409 Conflict`。
- 查詢 API 若發現 active Voucher 已到期，會回傳顯示狀態 `expired`；單純查詢不負責持久化狀態。
- `exhausted` 或 `expired` 不可再次核銷，也不會回到 `active`。

## Migration history

目前 Alembic revision chain：

```text
35bb885f32de → 7c2d9b8a4e11 (head)
```

- `35bb885f32de`：建立五張核心 tables。
- `7c2d9b8a4e11`：新增 `redemptions.idempotency_key`，將既有 null 值 backfill 為 `legacy-<id>`，改為 NOT NULL，並建立 unique constraint。

M4 已在全新獨立 database 驗證空白 schema 可升級至 head；本次另在獨立 `coffee_voucher_backfill_test` 建立含兩筆既有 Redemption 的 pre-head database，確認升級後數量、欄位資料、`legacy-<id>` backfill、NOT NULL 與 unique constraint 均正確。這不代表正式資料庫升級或所有歷史資料分布都已驗證。

## Current scope and omissions

目前沒有 authentication、authorization、QR code、payment、POS、轉讓、退款、展延、多分店或完整 redemption history UI 的資料模型。這些屬於未來規劃，不應被視為目前 schema 已支援的功能。
