# 預付咖啡券核銷系統的資料一致性與可靠性設計

> 研究所作品集技術案例初稿。本文只根據目前 repository 的程式碼、測試、migration 與驗收紀錄整理；個人貢獻、設計動機與學習歷程仍需由申請者確認。

## 1. 專案背景與問題定義

CoffeeVoucher 是一個數位寄杯憑證 MVP。產品規格希望把紙本寄杯卡轉成可查詢、可核銷、可追溯的數位流程：

```text
店家建立寄杯 → 消費者持有 Voucher → 店員確認核銷 → 雙方看到相同剩餘杯數
```

本案例聚焦的工程問題不是畫面數量，而是核銷狀態的一致性：

- 同一杯不能因 retry 或 concurrent request 被扣兩次。
- 最後一杯同時被兩個 request 核銷時，不能產生負數或超額兌換。
- `Redemption` 與 Voucher 狀態必須以 transaction 一致地提交。
- 查詢到的 remaining cups 必須能由資料庫兌換紀錄重算。

這些問題來自 repository 的產品規格與實作範圍，而不是 production incident 或負載研究；真實使用者行為、商業損失與需求優先級仍屬「待申請者確認」。

## 2. 系統目標與 MVP 範圍

### 已實作並驗收的範圍

- 店家建立 `Purchase` 與 `Voucher`。
- 消費者透過 user-based list 查詢 Voucher。
- 店員每次確認核銷固定 1 杯。
- `remaining_cups` 由 `purchased_cups - SUM(redeemed_cups)` 推導。
- expired／exhausted Voucher 不可核銷。
- 同一 merchant 的 `Idempotency-Key` 不可重複建立 Redemption。
- PostgreSQL row locking、unique constraint race handling。
- Browser E2E 驗證 10 杯 → 9 杯 → 8 杯 → 7 杯，三次核銷使用不同 Idempotency-Key。
- Alembic 空白 schema 升級至 `7c2d9b8a4e11`，並完成含既有 Redemption 的 legacy backfill runtime verification。

### 明確不在目前 MVP

- Authentication / authorization
- QR code
- Payment、POS、多店家、多商品
- Voucher detail endpoint
- 完整 redemption history UI
- CI workflow、production deployment、production load test

相關產品限制可對照 [`docs/product-spec.md`](product-spec.md)、[`docs/user-flow.md`](user-flow.md) 與 [`docs/implementation-plan.md`](implementation-plan.md)。

## 3. 系統架構摘要

```mermaid
flowchart LR
    Browser[Next.js / React / TypeScript]
    API[FastAPI routes and Pydantic schemas]
    Session[SQLAlchemy Session]
    DB[(PostgreSQL)]
    Migration[Alembic]

    Browser -->|fetch JSON + CORS| API
    API --> Session
    Session --> DB
    Migration -. versioned schema .-> DB
```

目前 backend 沒有額外 service/repository layer；transaction 與 domain rule 直接位於 `backend/app/api.py`。這是目前 MVP 的實作事實，不代表未來架構必須維持如此。

## 4. 核心技術挑戰

### 4.1 Race condition：最後一杯不能超額

假設 Voucher 還剩 1 杯，兩個店員 request 同時進入。如果兩個 request 都先讀到 remaining = 1，再各自 insert Redemption，系統可能得到 2 杯兌換。

本專案把 Voucher row 作為 serialization point：核銷 transaction 先對 Voucher 執行 `SELECT ... FOR UPDATE`，拿到 lock 後才重新計算 Redemption 總數。第二個 transaction 必須等第一個 commit，再依最新狀態判斷。

### 4.2 Transaction consistency：不要留下半套資料

建立寄杯需要同時產生 Purchase 與 Voucher；核銷需要同時產生 Redemption 並在最後一杯更新 Voucher status。任何中途錯誤都不應留下只有一半的狀態。

### 4.3 Idempotency：retry 不等於新的兌換

網路 retry、使用者重按或 concurrent duplicate request 都可能送出相同的核銷意圖。application layer 先查詢 `(merchant_id, idempotency_key)`；database unique constraint 再作最後保護，並由 nested transaction 捕捉 `IntegrityError` race。

## 5. 設計方案與實作依據

下表將重要技術主張與 repository 證據、證明範圍、非證明範圍放在一起。

| 技術主張 | Repository 證據 | 能證明什麼 | 無法證明什麼 |
| --- | --- | --- | --- |
| Purchase 與 Voucher 原子建立 | `backend/app/api.py:118-155`，`create_purchase` 使用 `with db.begin()`、兩次 `flush()`；`backend/tests/test_purchase_voucher_flow.py:178-209`，`test_purchase_and_voucher_are_rolled_back_when_voucher_flush_fails` | Purchase 取得 ID 後 Voucher flush 失敗時，兩者都 rollback | 所有資料庫故障、網路故障或 production recovery 情境 |
| Remaining cups 由 Redemption 推導 | `backend/app/api.py:40-46` 的 `remaining_cups`；`backend/app/api.py:296-312` 的 user voucher query | 查詢與核銷 response 使用 `purchased_cups - SUM(redeemed_cups)` | 大量歷史資料下的效能、index tuning、長期聚合成本 |
| PostgreSQL row lock 控制同 Voucher 併發 | `backend/app/api.py:173-181` 的 `redeem_voucher` 使用 `.with_for_update()`；`backend/tests/test_redemption_postgres.py:122-153` 的 `test_postgres_concurrent_last_cup_cannot_overredeem` | 最後一杯的兩個 concurrent request 只有一個成功，資料庫不超額 | 任意分散式部署、跨資料庫 transaction、production traffic pattern |
| Idempotency key 防止重複扣杯 | `backend/app/api.py:189-202`、`:236-263`；`backend/app/models/redemption.py:9-24` | 同 key 同 Voucher replay 不新增 Redemption；unique race 不變成未處理 500 | client 是否永遠保存並重送正確 key、跨 merchant 的產品語義 |
| Database constraint 是最後保護 | `backend/app/models/redemption.py:11-16` 的 `uq_redemptions_merchant_idempotency_key`；`backend/migrations/versions/7c2d9b8a4e11_add_redemption_idempotency_key.py:35-39` | `(merchant_id, idempotency_key)` 在 DB 層唯一 | constraint 本身不能決定 replay response，仍需 application handling |
| expired 狀態可在 409 前持久化 | `backend/app/api.py:213-217`、`:275-279`；`backend/tests/test_redemption_flow.py:169-187` 的 `test_expired_voucher_is_persisted_and_not_redeemed` | active Voucher 到期時先 flush/commit，再回傳 409，且不建立 Redemption | 背景排程、自動 expiry job 或查詢時持久化狀態 |
| API validation 保護建立寄杯 | `backend/app/schemas.py:6-10`；`backend/tests/test_purchase_voucher_flow.py:110-147` | `purchased_cups > 0`、expiry 規則與錯誤 status 有測試 | schema 之外的 authentication、authorization 或 client misuse |

### 5.1 建立寄杯 transaction

`create_purchase` 在 `backend/app/api.py:126-153` 開啟 transaction：先驗證 merchant/user，建立 Purchase 並 flush 取得 ID，再建立 Voucher 並 flush。離開 `with db.begin()` 才 commit。rollback 測試刻意讓第二次 flush 失敗，確認 Purchase 不會單獨留下。

### 5.2 核銷 transaction

`redeem_voucher` 在 `backend/app/api.py:173-273` 完成：

1. `SELECT ... FOR UPDATE` 鎖定屬於指定 merchant 的 Voucher。
2. 檢查既有 idempotency key。
3. 檢查 `expired`、`exhausted` 與 `now >= expires_at`。
4. 以 `remaining_cups` 重新聚合 Redemption。
5. 建立固定 `redeemed_cups = 1` 的 Redemption。
6. 最後一杯時將 status 設為 `exhausted`。
7. transaction commit；若是 expired/exhausted state error，commit 後才回傳 409。

### 5.3 Schema evolution

Alembic chain 位於 `backend/migrations/versions/`：

- `35bb885f32de_create_initial_tables.py` 建立五張核心 tables。
- `7c2d9b8a4e11_add_redemption_idempotency_key.py` 新增 nullable 欄位、將既有 null 值填為 `legacy-<id>`、改為 NOT NULL，再建立 unique constraint。

M4 已在全新 `coffee_voucher_migration_test` 驗證 blank schema 可到 head。本次另在獨立 `coffee_voucher_backfill_test` 建立兩筆可辨識的既有 Redemption，從 `35bb885f32de` 升級至 head，確認數量、欄位資料、`legacy-<id>` backfill、NOT NULL 與 unique constraint。這不代表正式資料升級或所有歷史資料分布都已驗證。

## 6. 測試策略與驗收結果

### 6.1 SQLite / FastAPI TestClient

測試位置：

- `backend/tests/test_health.py`
- `backend/tests/test_purchase_voucher_flow.py`
- `backend/tests/test_redemption_flow.py`

責任：request validation、HTTP status、建立／查詢、核銷、expired/exhausted、錯誤路徑與 rollback。既有驗收結果為 `18 passed, 1 skipped`；未設定 `TEST_DATABASE_URL` 時 PostgreSQL module 會 skip。

SQLite 能快速驗證 application behavior，但不代表 PostgreSQL row lock 或 isolation semantics。

### 6.2 PostgreSQL concurrency

測試位置：`backend/tests/test_redemption_postgres.py`。

四個測試：

- `test_postgres_concurrent_last_cup_cannot_overredeem`
- `test_postgres_concurrent_same_key_uses_unique_constraint_without_500`
- `test_postgres_ten_parallel_redemptions_never_go_below_zero`
- `test_postgres_concurrent_same_voucher_same_key_is_idempotent`

本次驗收紀錄為 4 passed。fixture 需要明確指定獨立 `TEST_DATABASE_URL`，並會對該 database 執行 `Base.metadata.drop_all()` / `create_all()`；本次只使用已確認可拋棄的 `coffee_voucher_test`。

### 6.3 Playwright browser E2E

測試位置：`frontend/e2e/voucher-flow.mjs`，入口為 `frontend/package.json` 的 `test:e2e`。

測試透過真實 Google Chrome UI 完成：

```text
建立 10 杯 → 查詢 10 杯 → 核銷 1 杯 → 查詢 9 杯 → 核銷 1 杯 → 查詢 8 杯 → 核銷 1 杯 → 查詢 7 杯
```

測試會觀察 browser response status：建立 `201`、查詢 `200`、三次核銷各為 `201`，並驗證 UI 依序顯示 9、8、7 杯；同時確認三次 Idempotency-Key 不同。本次測試通過。

這證明本機 frontend/backend/PostgreSQL 串接流程可用，不證明跨瀏覽器、CI、production network 或負載情境。

### 6.4 Alembic migration smoke check

M4 在獨立 `coffee_voucher_migration_test` 執行現有 Alembic chain，確認：

- `alembic_version = 7c2d9b8a4e11`
- 五個 domain tables 存在
- `redemptions.idempotency_key` 為 NOT NULL
- `uq_redemptions_merchant_idempotency_key` 存在

這同時包含 blank schema migration evidence 與受控 fixture 的 legacy backfill runtime evidence；不代表正式資料升級或完整歷史資料分布驗證。

## 7. 技術選擇與 Trade-offs

### PostgreSQL + row locking

選擇 PostgreSQL 是因為問題需要 transaction、foreign key、unique constraint 與 row lock。`SELECT FOR UPDATE` 讓同一 Voucher 的核銷請求序列化。

Trade-off：測試環境較重，SQLite 無法取代 concurrency evidence；需要本機獨立 PostgreSQL database 與安全 fixture lifecycle。

### Derived remaining cups，而非 materialized column

不增加 `remaining_cups` 欄位，讓 Redemption history 成為杯數扣除的依據，避免 counter 與歷史紀錄不同步。

Trade-off：每次查詢需要 aggregate，資料量增長後可能需要索引、counter strategy 或其他效能設計；目前沒有 production load data 支持任何效能結論。

### Database unique constraint + application handling

application lookup 提供可讀的 replay/conflict behavior，DB constraint 處理 lookup 與 insert 之間的 race。

Trade-off：需要處理 `IntegrityError` 與 nested transaction；只有 application lookup 沒有 database constraint 不足以保證 concurrent same-key safety。

### 單體 backend 與單頁 frontend

目前沒有微服務、queue、cache、event sourcing 或 service layer。這降低 MVP 複雜度，讓 transaction boundary 可以直接閱讀與測試。

Trade-off：責任集中於 `api.py`，未來若 domain 變大可能需要分層；目前沒有足夠需求支持提前抽象化。

以上是從目前實作與文件可觀察的 trade-off。若要在申請文件中描述「當時為何做此決策」或比較過哪些替代方案，請標記並補上「待申請者確認」的個人經驗。

## 8. 已知限制

### 已由 repository 證明的限制

- Authentication / authorization 尚未實作；path 中的 `merchant_id`、`user_id` 不是身份證明。
- 沒有 QR code、payment、POS、多店家、多商品、退款、轉讓或展延。
- 沒有 voucher detail endpoint 或完整 redemption history UI。
- PostgreSQL fixture 會清空指定 test database；目前沒有 CI workflow。
- Playwright 使用本機 Chrome 與固定 ports `8000/3000`。
- M4 legacy backfill 已在獨立、可拋棄的 `coffee_voucher_backfill_test` runtime 驗證；正式資料升級仍未執行。
- 測試不是 production load test，也沒有 production deployment evidence。

### 不應從目前測試推論的事項

- 不能推論任意數量使用者下的吞吐量、延遲或可用性。
- 不能推論跨 region、跨 service 或 distributed transaction safety。
- 不能推論 authentication、authorization、密鑰管理或正式資料保護已完成。
- 不能推論 legacy data backfill 在真實歷史資料分布下必然成功。

## 9. 後續研究與改善方向

以下是待確認的研究／工程方向，不是目前已實作功能：

1. 將本次受控 backfill 驗證整理成可重複的 migration test command，並另行評估正式資料升級的 backup、rollback 與監控 runbook。
2. 加入 authentication/authorization，重新定義 merchant/user identity 與 endpoint contract。
3. 建立 CI 中的隔離 PostgreSQL service，讓 concurrency tests 可重複自動執行。
4. 用 benchmark 或 load test 量測 aggregate remaining query、row lock contention 與 connection pool behavior。
5. 研究 remaining counter、索引與 history table growth 的 trade-off。
6. 再評估 QR code、完整 voucher detail 與 redemption history UI 是否真的屬於 MVP 必要範圍。

研究問題、資料來源、評估指標與實際改善優先級均需申請者確認，不能由 repository 單方面推定。

## 10. 面試說明重點

### 60 秒版本

> 我做的是一個數位寄杯 MVP，核心問題是預付杯券在 retry 與併發核銷下不能被重複扣除。實作上，我把 Voucher row 當作 PostgreSQL 的 serialization point，先用 `SELECT FOR UPDATE` 鎖定，再重算 Redemption 總數；同時用 `(merchant_id, idempotency_key)` unique constraint 處理 application lookup 與 insert 之間的 race。建立寄杯與核銷都以 transaction 保持一致，並用 SQLite API tests、PostgreSQL concurrency tests、Playwright E2E 與 Alembic smoke check 分層驗證。這些測試證明的是明確情境，不是 production load 或完整安全性。

### 可深入追問的題目

- 為什麼鎖 Voucher，而不是只鎖 Redemption？
- 如果兩個 request 使用同一 key，application lookup 同時查不到時會怎麼辦？
- 為什麼 remaining cups 不儲存成 Voucher 欄位？聚合成本如何處理？
- SQLite test 與 PostgreSQL concurrency test 分別能／不能證明什麼？
- 最後一杯成功與 `exhausted` status 如何保持同 transaction？
- Migration 的 legacy backfill 如何處理既有資料？本次 runtime evidence 的邊界與正式升級時還需要哪些保護？
- 如果加入 auth，哪些 endpoint contract 與資料邊界需要改變？

### 申請材料使用注意

本案例由 repository evidence 整理，不能自動等同於申請者完全獨立手寫或獨立完成。以下內容請補充並標記「待申請者確認」：

- 申請者實際負責的程式、測試、文件與 review 範圍。
- 每個技術選擇的個人設計動機與曾考慮的替代方案。
- 遇到的實際 bug、debugging 步驟與學到的概念。
- 哪些部分由 AI Agent 協助產生，申請者如何閱讀、驗證、修正與承擔結果。
- 若要主張學習成果，需補上申請者自己的理解、實驗或口頭說明證據。
