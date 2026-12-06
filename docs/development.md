# Local Development

這份文件描述目前 repository 可重現的本機啟動、測試與 migration smoke check。所有連線字串只應透過暫時環境變數提供，不要把密碼或 secrets 寫入文件、shell history 或 Git。

## 1. Prerequisites

- Python 3.13 與 `uv`
- Node.js/npm
- Colima 與 Docker
- 既有 `coffee-postgres` container
- Google Chrome（執行 Playwright E2E）

本機 PostgreSQL 的資料庫用途必須分離：

| Database | 用途 | 可否由 destructive fixture 清除 |
| --- | --- | --- |
| `coffee_voucher` | development database | 不可 |
| `coffee_voucher_test` | PostgreSQL concurrency / Playwright E2E | 只有在明確確認資料可清除時才可 |
| `coffee_voucher_migration_test` | M4 Alembic blank-schema smoke check | 不重用、不清除；另建全新名稱重跑 |

`backend/tests/test_redemption_postgres.py` 與 `frontend/e2e/voucher-flow.mjs` 都不應指向 development 或正式資料庫。PostgreSQL fixture 與 E2E setup 會執行 `Base.metadata.drop_all()` / `create_all()`，因此執行前必須確認 database identity。

## 2. Start Colima and PostgreSQL

```bash
colima start --cpu 2 --memory 2
docker start coffee-postgres
docker ps
```

只使用既有 container，不要為了測試刪除或重建 container。需要 schema migration 時，先確認目標 database、建立 backup 並取得明確授權；不要對 `coffee_voucher` 執行未審查的 upgrade、drop 或 truncate。

## 3. Start Backend

```bash
cd backend
uv run uvicorn app.main:app --reload
```

Backend：`http://127.0.0.1:8000`

Health check：`http://127.0.0.1:8000/health`

Backend 的資料庫連線應由 `DATABASE_URL` 提供。程式碼中的 fallback 只是不含帳號密碼的本機 placeholder，不應依賴它執行資料庫操作。請在本機 shell 暫時設定 development database 的實際連線；不要把密碼寫入文件、shell history 或 Git：

```bash
export DATABASE_URL='postgresql+psycopg://<local-user>:<local-password>@localhost:5432/coffee_voucher'
```

不要把 development database 的連線設定複製到 destructive test command。

## 4. Start Frontend

在另一個 terminal：

```bash
cd frontend
npm run dev
```

Frontend：`http://localhost:3000`

目前 frontend 是單頁 MVP，直接呼叫既有 FastAPI endpoint；authentication 尚未實作。

## 5. Backend tests

### SQLite / API tests

不設定 `TEST_DATABASE_URL` 時，PostgreSQL module 會 skip，其他 SQLite/TestClient tests 可安全執行：

```bash
cd backend
env -u TEST_DATABASE_URL uv run pytest
```

這組測試涵蓋 request validation、建立與查詢、核銷、錯誤情境及 rollback。SQLite 不代表 PostgreSQL row-lock semantics。

### PostgreSQL concurrency tests

只有在已確認 `TEST_DATABASE_URL` 指向可清除的獨立 `coffee_voucher_test` 後才執行：

```bash
cd backend
TEST_DATABASE_URL='<isolated coffee_voucher_test connection>' uv run pytest tests/test_redemption_postgres.py
```

fixture 會在 module setup/teardown 執行：

```text
Base.metadata.drop_all(test_engine)
Base.metadata.create_all(test_engine)
```

因此禁止把 `TEST_DATABASE_URL` 指向 `coffee_voucher`、正式資料庫或含需保留資料的 database。這些 tests 驗證 PostgreSQL `SELECT ... FOR UPDATE`、idempotency unique race、同時核銷與不超額兌換。

## 6. Frontend lint and type check

```bash
cd frontend
npm run lint
npx next typegen
npx tsc --noEmit
```

## 7. Playwright browser E2E

Playwright 使用真實 Google Chrome 操作 UI，不以 TestClient 或直接 API call 取代使用者流程。它會：

1. 使用獨立 `coffee_voucher_test`。
2. 只在確認 database name 後 reset 該測試庫並 seed fresh merchant/user。
3. 啟動暫時 backend/frontend process。
4. 建立 10 杯、查詢 10 杯、連續核銷 3 杯，查詢結果依序為 9、8、7 杯。
5. 在核銷流程中驗證 browser 可送出 `Idempotency-Key`。

```bash
cd frontend
E2E_DATABASE_URL='<isolated coffee_voucher_test connection>' npm run test:e2e
```

E2E 使用固定 localhost ports `8000`、`3000`；已有服務佔用時會拒絕執行。測試資料與 connection string 都不應寫入 repository。

## 8. Alembic migration smoke check

M4 使用第三個獨立 database，例如已驗證的 `coffee_voucher_migration_test`；它與 development/test database 分離。每次要重新驗證 blank schema 時，先選擇尚不存在的新 database name，唯讀確認不存在後建立它；不要 drop、truncate 或重用已有資料的 database。

對 migration database 使用暫時 `DATABASE_URL`：

```bash
cd backend
DATABASE_URL='<local blank migration database connection>' uv run alembic history
DATABASE_URL='<local blank migration database connection>' uv run alembic heads
DATABASE_URL='<local blank migration database connection>' uv run alembic upgrade head
DATABASE_URL='<local blank migration database connection>' uv run alembic current
```

接著以唯讀 PostgreSQL query 確認：

- `alembic_version` 等於 `7c2d9b8a4e11`
- `merchants`、`users`、`purchases`、`vouchers`、`redemptions` 存在
- `redemptions.idempotency_key` 為 NOT NULL
- `uq_redemptions_merchant_idempotency_key` 存在

Migration smoke check 必須使用 Alembic；不可用 `Base.metadata.create_all()` 取代。`7c2d9b8a4e11` 的 legacy Redemption backfill 已在獨立 `coffee_voucher_backfill_test` 以兩筆可辨識的既有 Redemption 完成 runtime verification；這不等於正式資料庫升級或完整歷史資料分布驗證。

## 9. Stop local services

停止 backend/frontend process：在各自 terminal 按 Control+C。

需要停止既有 PostgreSQL/Colima 時：

```bash
docker stop coffee-postgres
colima stop
```
