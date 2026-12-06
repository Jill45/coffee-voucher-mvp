# CoffeeVoucher

CoffeeVoucher 是一個數位寄杯憑證 MVP，用來驗證店家建立寄杯、消費者查詢憑證，以及店員核銷後同步剩餘杯數的完整流程。

本專案刻意把重點放在可驗證的資料一致性：`Purchase` 與 `Voucher` 的交易建立、`Redemption` 的 idempotency、PostgreSQL 併發核銷，以及瀏覽器到資料庫的端到端驗收。

## 目前已完成的 MVP

- 店家建立寄杯：同一 transaction 建立 `Purchase` 與 `Voucher`
- 消費者以 user-based list 查詢寄杯
- 店員核銷固定 1 杯
- `remaining_cups` 由購買杯數減去兌換總數推導
- expired／exhausted Voucher 的核銷阻擋
- `Idempotency-Key` 與 `(merchant_id, idempotency_key)` unique constraint
- PostgreSQL `SELECT ... FOR UPDATE` 與 concurrency tests
- CORS 允許 frontend 使用 `Idempotency-Key`
- Playwright browser smoke test：10 杯 → 9 杯 → 8 杯 → 7 杯
- Alembic 空白 schema migration smoke check 至 head

目前里程碑狀態：M1～M5 已完成；M6 技術案例仍等待申請者 Review；M7 研究規劃已完成，獨立 RAG prototype 第一階段已實作，但不屬於 CoffeeVoucher MVP。

完整里程碑與驗收證據記錄於 [`docs/implementation-plan.md`](docs/implementation-plan.md)。

## 技術棧

- Frontend：Next.js、React、TypeScript、Tailwind CSS
- Backend：Python、FastAPI、Pydantic
- Persistence：PostgreSQL、SQLAlchemy、Alembic
- Testing：pytest、FastAPI TestClient、Playwright
- Local runtime：Colima、Docker、既有 `coffee-postgres` container

## Retrieval Prototype

Repository 另包含一個獨立的研究 prototype，題目是 **Evidence-grounded RAG for Transaction and Concurrency Explanations**。它不會被 CoffeeVoucher frontend/backend 呼叫，也不修改產品 transaction、model 或 migration。

- Corpus：PostgreSQL 19 官方文件與 repository evidence，共 85 chunks
- Evaluation set：24 題，其中 20 題 answerable、4 題 out-of-corpus
- Retrieval：BM25 keyword retrieval、TF-IDF vector baseline
- Answer：extractive citation-aware composer，不使用 LLM 或 neural embedding
- RAG tests：公開 clone 在未準備 ignored corpus 時為 `7 passed, 1 skipped`；歷史 prepared-corpus 驗收為 `8 passed`，相同輸入重跑兩次的五項指標一致

目前結果為探索性 source-ID 粒度指標，不是 production accuracy，也沒有人工答案正確性結論：

| System | Recall@3 | MRR | Citation precision | Citation recall | Abstention accuracy |
| --- | ---: | ---: | ---: | ---: | ---: |
| No retrieval | 0.000 | 0.000 | 0.000 | 0.000 | 0.125 |
| BM25 | 0.425 | 0.500 | 0.405 | 0.425 | 0.875 |
| TF-IDF | 0.381 | 0.357 | 0.357 | 0.381 | 0.792 |

尚未實作 LLM generation、neural embedding、hybrid retrieval，也尚未完成逐題人工 `answer_correctness` 與 `unsupported_claim_rate` 評估。詳見 [`rag/README.md`](rag/README.md) 與 [`docs/rag-research-plan.md`](docs/rag-research-plan.md)。

## 系統架構

```mermaid
flowchart LR
    Browser[Next.js / React browser UI]
    API[FastAPI REST API]
    ORM[SQLAlchemy Session]
    DB[(PostgreSQL)]

    Browser -->|HTTP + CORS| API
    API --> ORM
    ORM --> DB
    Alembic[Alembic migrations] -. schema changes .-> DB
```

目前 frontend 是單頁 MVP；authentication、QR code、付款、POS、多店家與完整管理後台尚未實作。

## 核心流程

```text
店家建立 10 杯
  → Purchase + Voucher 同 transaction commit
  → 消費者查詢顯示 10 杯
  → 店員連續核銷 3 杯
  → Redemption 建立、剩餘杯數依序為 9、8、7 杯
```

核銷時 backend 對 Voucher 使用 PostgreSQL row lock，重新計算兌換總數，並以資料庫 unique constraint 作為 idempotency race 的最後保護。

## 功能展示

以下畫面來自獨立 `coffee_voucher_test` 的真實 Chrome E2E，使用合成測試資料；到期日固定為 `2027/12/31`，沒有使用 development database、秘密或真實個資。

![建立 10 杯寄杯成功](docs/showcase/screenshots/01-create-success.png)

![查詢顯示剩餘 10 杯](docs/showcase/screenshots/02-query-10-cups.png)

![核銷 1 杯後剩餘 9 杯](docs/showcase/screenshots/03-after-one-redemption-9-cups.png)

![連續三次核銷後剩餘 7 杯](docs/showcase/screenshots/04-after-three-redemptions-7-cups.png)

## 本機啟動

Prerequisites：已安裝 Python/`uv`、Node/npm、Colima、Docker，以及既有的 `coffee-postgres` container。

```bash
colima start --cpu 2 --memory 2
docker start coffee-postgres
```

啟動 backend：

```bash
cd backend
uv run uvicorn app.main:app --reload
```

啟動 frontend（另一個 terminal）：

```bash
cd frontend
npm run dev
```

預設網址：backend `http://127.0.0.1:8000`，frontend `http://localhost:3000`。

資料庫連線必須由環境變數提供；程式碼中的 fallback 只是不含帳號密碼的本機 placeholder。請在本機 shell 暫時設定實際連線，不要將密碼寫入 README、shell history 或 Git：

```bash
export DATABASE_URL='postgresql+psycopg://<local-user>:<local-password>@localhost:5432/coffee_voucher'
```

## 測試

Backend SQLite/API tests（不設定 `TEST_DATABASE_URL`）：

```bash
cd backend
env -u TEST_DATABASE_URL uv run pytest
```

PostgreSQL concurrency tests 必須使用可安全清除的獨立 `coffee_voucher_test`，因 fixture 會執行 `Base.metadata.drop_all()` / `create_all()`：

```bash
cd backend
TEST_DATABASE_URL='<isolated coffee_voucher_test connection>' uv run pytest tests/test_redemption_postgres.py
```

Frontend lint/type check：

```bash
cd frontend
npm run lint
npx next typegen
npx tsc --noEmit
```

日期修正與最新 E2E 驗收結果：

- `2027-12-31`（Asia/Taipei 最後有效日）轉為 exclusive `expires_at = 2027-12-31T16:00:00Z`。
- Backend SQLite/API tests：`21 passed, 1 skipped`；skip 是未設定 PostgreSQL test URL 時的 integration module。
- PostgreSQL concurrency tests：`4 passed`，只使用獨立 `coffee_voucher_test`。
- Frontend 日期 helper tests：`3 passed`。
- Playwright Chrome E2E：`10 → 9 → 8 → 7`，並驗證日期 payload 與畫面顯示 `2027/12/31`。

Playwright E2E 只使用獨立 `coffee_voucher_test`，會重置該測試庫並啟動暫時 backend/frontend，不能指向 development 或 production database：

```bash
cd frontend
E2E_DATABASE_URL='<isolated coffee_voucher_test connection>' npm run test:e2e
```

Migration smoke check 使用第三個全新 database，且只透過 Alembic，不以 `Base.metadata.create_all()` 取代；完整步驟見 [`docs/development.md`](docs/development.md)。

## 可靠性設計摘要

- 建立寄杯：`Purchase` 與 `Voucher` 在同一 transaction 內 flush/commit。
- 核銷：`SELECT ... FOR UPDATE` 鎖定 Voucher，再重算 `Redemption` 總數。
- Idempotency：同一 merchant 的 key unique；重送同一 Voucher 回傳既有結果，不重複扣杯。
- 錯誤處理：expired、exhausted、無效 Voucher 與 key conflict 有明確 HTTP status。
- 測試分層：SQLite/API、PostgreSQL concurrency、Playwright browser、Alembic migration smoke check 各自驗證不同責任。

## 已知限制與未來方向

- Authentication/authorization 尚未實作，目前 endpoint 直接使用 `merchant_id` 與 `user_id`。
- 尚無 voucher detail、QR code、完整 redemption history UI 或 dashboard。
- 不支援付款、POS、多分店、多商品、退款、轉讓與展延。
- PostgreSQL concurrency fixture 會清除指定 test database；目前沒有 CI workflow。
- Alembic legacy Redemption backfill 已在獨立 `coffee_voucher_backfill_test` 以含既有資料的 pre-head database 完成 runtime verification；不代表正式資料升級或所有歷史資料分布都已驗證。
- 測試證據不是 production load test，也未宣稱 production deployment 已完成。

## AI-assisted development

本專案採用 AI-assisted development workflow。使用者／申請者負責問題定義、MVP 範圍、核心資料一致性規則、驗收方向、研究問題，以及對程式、測試結果與技術主張的理解和驗證。AI Agent 協助 repository 盤點、架構方案建議、程式碼與測試實作、文件整理及驗收執行。這份聲明不將所有程式碼描述為申請者完全獨立手寫；個人實際貢獻、設計動機與學習歷程應由申請者在申請文件與面試中進一步說明。

## 文件索引

- [`docs/product-spec.md`](docs/product-spec.md)：產品目標與 MVP 規格
- [`docs/user-flow.md`](docs/user-flow.md)：消費者、店員、系統流程
- [`docs/api.md`](docs/api.md)：目前實作的 API contract
- [`docs/data-model.md`](docs/data-model.md)：資料表、關聯與一致性規則
- [`docs/architecture.md`](docs/architecture.md)：架構、transaction、locking、idempotency 與測試分層
- [`docs/tech-stack.md`](docs/tech-stack.md)：技術選型與目前實作狀態
- [`docs/development.md`](docs/development.md)：本機啟動、測試與 migration 操作
- [`docs/implementation-plan.md`](docs/implementation-plan.md)：Week 2 里程碑與驗收證據
- [`docs/demo-guide.md`](docs/demo-guide.md)：作品展示腳本、Network 證據與截圖清單
- [`rag/README.md`](rag/README.md)：Retrieval Prototype 的 corpus、方法、結果與限制
- [`docs/rag-research-plan.md`](docs/rag-research-plan.md)：RAG 研究問題與評估規劃
