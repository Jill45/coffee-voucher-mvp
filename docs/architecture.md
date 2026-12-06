# 系統架構與可靠性設計

本文件只描述目前 repository 已實作並驗證的架構。Authentication、QR code、付款、POS、多店家與完整 dashboard 不在目前架構中。

## 1. 系統架構

```mermaid
flowchart LR
    Browser[Next.js / React / TypeScript]
    CORS[CORS middleware]
    API[FastAPI API routes]
    Session[SQLAlchemy Session dependency]
    PG[(PostgreSQL)]
    Alembic[Alembic]

    Browser -->|fetch JSON| CORS
    CORS --> API
    API --> Session
    Session --> PG
    Alembic -. versioned schema .-> PG
```

- Browser 是目前唯一 frontend client；畫面集中在單頁 MVP。
- FastAPI 提供 request validation、response schema、交易邊界與 domain checks。
- SQLAlchemy 負責 session 與 query；PostgreSQL 是 production-like consistency test 的資料庫。
- Alembic 管理版本化 schema；目前 revision head 為 `7c2d9b8a4e11`。
- CORS 目前只允許本機 frontend origins `localhost:3000` 與 `127.0.0.1:3000`。

## 2. 建立寄杯資料流

```mermaid
sequenceDiagram
    participant B as Browser
    participant A as FastAPI
    participant S as SQLAlchemy Session
    participant D as PostgreSQL

    B->>A: POST /merchants/{merchant_id}/purchases
    A->>A: validate user, cups, expires_at
    A->>S: begin transaction
    S->>D: INSERT Purchase
    D-->>S: Purchase.id
    S->>D: INSERT Voucher(active)
    S->>D: COMMIT
    A-->>B: 201 VoucherItem, remaining_cups = purchased_cups
```

`purchased_at` 由 backend 以 UTC 建立；client 不能覆寫。Purchase 與 Voucher 必須同 transaction commit，避免只建立半套資料。

## 3. 核銷資料流與 transaction boundary

```mermaid
flowchart TD
    Request[POST redemption + Idempotency-Key]
    Begin[Begin PostgreSQL transaction]
    Lock[SELECT Voucher FOR UPDATE]
    Existing{Existing key?}
    Replay[Return existing result, 200]
    Check[Check merchant, expired, exhausted, remaining]
    Insert[INSERT Redemption redeemed_cups = 1]
    Last{Remaining becomes zero?}
    Exhaust[Set Voucher.status = exhausted]
    Commit[Commit transaction]
    Conflict[409 Conflict]
    Result[201 Created]

    Request --> Begin --> Lock --> Existing
    Existing -->|same Voucher| Replay --> Commit
    Existing -->|different Voucher| Conflict
    Existing -->|none| Check
    Check -->|invalid state| Conflict
    Check -->|valid| Insert --> Last
    Last -->|yes| Exhaust --> Commit --> Result
    Last -->|no| Commit --> Result
```

實作位置目前在 `backend/app/api.py`；沒有另外抽出 service layer。這是 MVP 的刻意取捨，讓 endpoint 的 transaction 與 domain rule 可以直接被閱讀與測試。

## 4. PostgreSQL `SELECT FOR UPDATE`

核銷會以 `SELECT ... FOR UPDATE` 鎖定目標 Voucher row。當兩個 request 同時核銷同一 Voucher：

1. 第一個 transaction 取得 row lock。
2. 第二個 transaction 等待該 lock。
3. 第一個 transaction 重新計算 redeemed total、建立 Redemption 並 commit。
4. 第二個 transaction 取得 lock 後重新讀取狀態與 redeemed total，再決定成功、exhausted 或 conflict。

這避免兩個 transaction 都根據同一個過期的 remaining snapshot 扣杯。SQLite tests 不具備 PostgreSQL row-lock semantics，因此 concurrency tests 必須使用 PostgreSQL。

## 5. Idempotency 與 unique constraint

應用層先查詢：

```text
(merchant_id, idempotency_key)
```

若已存在：

- 同一 Voucher：不新增 Redemption，回傳當下重新計算的結果。
- 不同 Voucher：回傳 `409 Conflict`。

資料庫仍保留最後保護：

```text
UNIQUE (merchant_id, idempotency_key)
```

兩個同 key request 可能同時通過 application-level lookup；其中一個 insert 會先成功，另一個遇到 `IntegrityError`。實作以 nested transaction 捕捉該錯誤，再查詢既有 row，將它視為 replay 或 conflict，不讓 unique race 變成未處理的 500。

## 6. Race condition 的解法與限制

目前已處理：

- 同一 Voucher 剩最後一杯的 concurrent redemption
- 同一 Voucher + 同一 key 的 concurrent request
- 同一 merchant + 同一 key 對不同 Voucher 的衝突
- 最後一杯成功時 status 設為 `exhausted`

限制：

- 沒有 authentication，因此 merchant path ID 目前不是身份授權證明。
- `remaining_cups` 是每次聚合計算，不是 materialized counter；大量資料的效能與 index tuning 尚未做 production load validation。
- PostgreSQL concurrency tests 依賴本機獨立 test database，fixture 會 `drop_all/create_all`，不是 production-like CI pipeline。
- legacy idempotency backfill 已在獨立 `coffee_voucher_backfill_test` 的含既有 Redemption pre-head database runtime 驗證；正式資料升級與完整歷史資料分布仍未驗證。

## 7. 測試層級與責任

| 層級 | 位置 | 驗證責任 |
| --- | --- | --- |
| SQLite / FastAPI TestClient | `backend/tests/test_health.py`, `test_purchase_voucher_flow.py`, `test_redemption_flow.py` | request validation、status code、transaction rollback、建立、查詢、一般核銷與錯誤情境 |
| PostgreSQL concurrency | `backend/tests/test_redemption_postgres.py` | `SELECT FOR UPDATE`、unique constraint race、同 key idempotency、不能超額核銷 |
| Playwright browser E2E | `frontend/e2e/voucher-flow.mjs` | 真實 Chrome UI 從建立 10 杯、查詢 10 杯、連續核銷 3 杯到查詢 7 杯；驗證每次 201、不同 Idempotency-Key 與 browser CORS flow |
| Alembic migration smoke check | M4 的獨立 `coffee_voucher_migration_test` | 空白 PostgreSQL schema 由 Alembic 升級至 head，檢查 revision、tables、欄位與 constraint |

TestClient 不等於 Browser E2E：前者不會驗證 Next.js rendering、瀏覽器 fetch、CORS preflight 或 frontend state 更新；Playwright 才負責這段整合流程。

## 8. Trade-offs 與未來架構方向

目前選擇簡單、可讀的單體 backend 與單頁 frontend，換取 MVP 的快速端到端驗證。這代表：

- 沒有 service/repository/command bus 等額外抽象。
- 沒有 auth provider、message queue、cache 或 event sourcing。
- 沒有將 remaining cups 反正規化成獨立欄位，以避免與 Redemption history 不一致。
- Playwright harness 使用本機固定 ports 與既有服務，尚未形成 CI workflow。

未來若要進入 production hardening，仍應處理 authentication/authorization、正式資料升級 runbook、CI 中的隔離 PostgreSQL、observability、load testing 與完整 UI；這些都不是目前已完成的功能。
