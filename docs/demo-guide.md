# CoffeeVoucher 展示指南

本文件提供研究所申請、技術交流與 GitHub walkthrough 使用的最小展示腳本。內容以目前 repository 的實作與既有驗收證據為準，不代表 production deployment 或 authentication 已完成。

## 展示目標

在約 5 分鐘內展示一個完整的可靠性閉環：

```text
建立 10 杯寄杯 → 查詢顯示 10 杯 → 核銷 1 杯 × 3
→ 9 杯 → 8 杯 → 7 杯
```

展示時應強調：`remaining_cups` 是由 `purchased_cups - Redemption` 總數推導，核銷由 backend transaction、PostgreSQL row lock 與 Idempotency-Key 保護。

## 展示前安全檢查

1. 確認使用的是本機 `coffee-postgres` container，以及 localhost 的 backend/frontend。
2. 開發資料庫 `coffee_voucher` 不可交給會執行 `drop_all()`、`create_all()`、truncate 或清空的 fixture。
3. PostgreSQL concurrency 與 Playwright E2E 僅能使用已確認可清除的獨立 `coffee_voucher_test`；這是測試資料庫，不是展示用的正式資料庫。
4. 不要把密碼、完整 connection string 或 secrets 放入截圖、文件或 Git。
5. 目前 endpoint 尚未有 authentication；展示時要明確說明 path/request 中的 merchant、user 識別值是 MVP 的暫時輸入，不是身份驗證。

## 本機展示步驟

服務啟動與資料庫安全規則請先依 [`docs/development.md`](development.md) 操作。展示前可先確認：

```text
Backend health: http://127.0.0.1:8000/health
Frontend:       http://localhost:3000
```

### 1. 建立寄杯

在 frontend 頁面輸入目前本機環境中已確認存在的店家與消費者 ID。畫面預設值 `1` 只是 local demo convenience，不是 authentication 或固定測試資料依賴。

填入：

- 商品名稱：美式咖啡
- 購買杯數：`10`
- 未來到期日

按下「建立寄杯並查詢」。預期 UI 顯示 Purchase/Voucher 建立成功，並在同一張 Voucher card 顯示商品、購買杯數、剩餘杯數、到期日與狀態。

### 2. 展示消費者查詢

按下「查詢寄杯」。預期：

- 查詢結果成功回傳 `200 OK`
- Voucher card 顯示 `購買 10 杯` 與 `剩餘 10 杯`
- 未到期且尚有餘額時，狀態顯示「可核銷」

### 3. 展示店員核銷

對同一張 Voucher 連續按三次「確認核銷 1 杯」，每次等待畫面完成前一個請求再進行下一次。預期：

| 次數 | 核銷 API | UI 剩餘杯數 | 交易結果 |
| --- | --- | ---: | --- |
| 第 1 次 | `201 Created` | 9 | 建立 1 筆 Redemption |
| 第 2 次 | `201 Created` | 8 | 再建立 1 筆 Redemption |
| 第 3 次 | `201 Created` | 7 | 再建立 1 筆 Redemption |

按鈕在請求進行中會 disabled；成功後 frontend 會重新查詢 user voucher list，讓畫面與 backend 的推導餘額一致。瀏覽器會為每次核銷產生不同的 `Idempotency-Key`。

## 瀏覽器 Network 證據

展示時可在 Chrome DevTools 的 Network 面板保留以下最小證據：

- 建立寄杯：`POST /merchants/{merchant_id}/purchases` → `201`
- 查詢寄杯：`GET /users/{user_id}/vouchers` → `200`
- 三次核銷：`POST /merchants/{merchant_id}/vouchers/{voucher_id}/redemptions` → 各 `201`
- 核銷 request headers 包含 `Idempotency-Key`
- 合法 frontend origin 的 CORS preflight 包含 `Content-Type` 與 `Idempotency-Key`

這些 Network 證據是輔助展示；完整的 row-lock、unique constraint 與 concurrent request 證據仍應引用 [`docs/portfolio-case-study.md`](portfolio-case-study.md) 與 PostgreSQL tests，而不是從單次瀏覽器操作推論。

## 實際展示截圖

以下圖片由 Google Chrome 透過 frontend UI 擷取，使用獨立 `coffee_voucher_test` 與合成的展示用商品資料；到期日固定為 `2027/12/31`，沒有使用模擬畫面，也沒有接觸 development database。

### 1. 建立寄杯成功

![建立 10 杯寄杯成功](showcase/screenshots/01-create-success.png)

### 2. 消費者查詢顯示 10 杯

![消費者查詢顯示剩餘 10 杯](showcase/screenshots/02-query-10-cups.png)

### 3. 核銷 1 杯後剩餘 9 杯

![核銷 1 杯後剩餘 9 杯](showcase/screenshots/03-after-one-redemption-9-cups.png)

### 4. 連續三次核銷後剩餘 7 杯

![連續三次核銷後剩餘 7 杯](showcase/screenshots/04-after-three-redemptions-7-cups.png)

截圖內容只保留產品 UI、測試用識別值與流程結果；沒有 connection string、密碼、token 或個人資料。若要重新擷取，仍必須先確認使用的是可安全清除的獨立測試資料庫，不得使用 development DB 作為 destructive fixture。

## 展示時的說明邊界

已能展示與驗證：

- Purchase + Voucher 同 transaction 建立
- user-based voucher list 查詢
- 店員固定核銷 1 杯
- expired／exhausted 阻擋
- derived remaining cups
- PostgreSQL row locking、idempotency unique constraint 與受控 concurrency tests
- 真實 Chrome 的 `10 → 9 → 8 → 7` 流程

尚未完成或不應宣稱已完成：

- Authentication / authorization
- Voucher detail endpoint、QR code 或獨立憑證驗證頁
- Redemption history API／完整歷史 UI
- Payment、POS、多分店、CI、production deployment、load test
- 正式資料庫升級與所有歷史資料分布的 backfill 保證

## 文件索引

| 主題 | 文件 |
| --- | --- |
| 產品目標與使用流程 | [`product-spec.md`](product-spec.md)、[`user-flow.md`](user-flow.md) |
| API contract | [`api.md`](api.md) |
| 資料模型 | [`data-model.md`](data-model.md) |
| 系統架構與測試分層 | [`architecture.md`](architecture.md) |
| 本機啟動、測試與資料庫安全 | [`development.md`](development.md) |
| Week 2 驗收證據 | [`implementation-plan.md`](implementation-plan.md) |
| 技術案例初稿 | [`portfolio-case-study.md`](portfolio-case-study.md) |
| RAG 研究規劃 | [`rag-research-plan.md`](rag-research-plan.md) |

## 既有驗收證據

本次不重跑已完成的開發測試；以下數字引用目前 repository 的里程碑紀錄：

- Backend pytest：`22 passed`
- PostgreSQL concurrency：`4 passed`
- Playwright browser E2E：`10 → 9 → 8 → 7`
- Frontend lint / TypeScript：通過
- Alembic blank-schema smoke check 與受控 legacy backfill runtime verification：通過

這些是既有 commit 的驗收證據，不是本次重新執行的結果。
