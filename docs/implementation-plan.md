# Week 2 實作計畫｜作品級可靠性驗收與文件整理

## 1. 計畫目的

本計畫延續已完成的 Vertical Slice 1、2，聚焦於作品級驗收、可重現測試與研究所作品集文件整理。

本週不重做既有的 Purchase、Voucher、Redemption、transaction、idempotency 或 PostgreSQL concurrency implementation，也不擴張目前 MVP 範圍。

目前基線：

- Vertical Slice 1 已完成並提交。
- Vertical Slice 2 已完成並提交。
- Vertical Slice 3 / Step 1 的 CORS 修正與 TestClient tests 已完成，但目前尚未提交。
- PostgreSQL concurrency fixture 使用 `TEST_DATABASE_URL` 指定的資料庫，並會對該資料庫執行 `Base.metadata.drop_all()` 與 `Base.metadata.create_all()`。
- 所有會清空資料表的測試，必須先確認目標是可安全清除的獨立測試資料庫。

## 2. 里程碑總覽

| 里程碑 | 主題 | 狀態 |
| --- | --- | --- |
| M1 | CORS 修正與 PostgreSQL 測試驗收 | 已完成 |
| M2 | 瀏覽器完整流程驗收 | 已完成 |
| M3 | Browser E2E smoke test | 已完成 |
| M4 | Alembic migration smoke check | 已完成 |
| M5 | 技術文件整理 | 已完成 |
| M6 | 研究所作品級技術案例 | 進行中 |
| M7 | RAG 題目探索 | 已完成規劃 |

---

## M1：CORS 修正與 PostgreSQL 測試驗收

### 工作目標

確認 frontend 核銷請求攜帶 `Idempotency-Key` 時，合法 frontend origin 的 CORS preflight 可以通過，並以獨立 PostgreSQL test database 驗證既有 concurrency tests。

### 工作範圍

- 保留既有 origins 與 methods。
- 在 CORS allowed headers 中加入 `Idempotency-Key`。
- 以 TestClient 驗證合法 origin 的 OPTIONS preflight。
- 驗證未授權 origin 不會取得有效的 `Access-Control-Allow-Origin`。
- 執行既有 4 個 PostgreSQL concurrency tests。
- 執行全部 backend tests。

### 不做事項

- 不重做 transaction、`SELECT FOR UPDATE` 或 idempotency implementation。
- 不修改 models、migration 或 redemption business logic。
- 不新增 authentication、Playwright 或新產品功能。

### 完成條件

- 合法 frontend origin 可以使用 `Content-Type` 與 `Idempotency-Key`。
- 未授權 origin 不會取得有效 CORS 授權。
- PostgreSQL concurrency tests 通過。
- 全部 backend tests 通過。
- 測試明確使用獨立 `coffee_voucher_test`，且未影響 `coffee_voucher`。
- `git diff --check` 通過。

### 測試與驗收方式

- `uv run pytest tests/test_health.py`
- `uv run pytest tests/test_redemption_postgres.py`
- `uv run pytest`
- `git diff --check`
- 唯讀檢查 Colima、既有 PostgreSQL container、database identity 與 fixture 清空範圍。

### 風險與依賴

- 依賴本機 Colima 與既有 `coffee-postgres` container。
- PostgreSQL 測試若無法安全確認 `TEST_DATABASE_URL`，必須停止，不得猜測連線資訊。
- browser-level CORS 行為仍需在 M2 的實際 frontend/backend 流程中驗證。

### 實際狀態

**已完成**。

驗收結果：

- PostgreSQL concurrency tests：4 passed。
- 全部 backend tests：22 passed。
- CORS 與 health tests：3 passed。
- `git diff --check`：通過。
- 既有 warning：Starlette/httpx deprecation warning，不影響測試結果。

---

## M2：瀏覽器完整流程驗收

### 工作目標

在實際啟動的 frontend、backend 與 PostgreSQL 環境中，驗證核心流程可以完成：

建立 10 杯 → 消費者查詢顯示 10 杯 → 商家核銷 1 杯 → 消費者查詢顯示 9 杯。

### 工作範圍

- 檢查 frontend 與 backend 可正常啟動。
- 以瀏覽器手動操作現有 UI。
- 驗證 CORS、API response、loading/error state 與畫面更新。
- 驗證核銷後重新查詢得到 9 杯。

### 不做事項

- 不新增 voucher detail、QR code、authentication 或 dashboard。
- 不改寫核心 redemption logic。

### 完成條件

- 瀏覽器可以完成一次完整流程。
- 瀏覽器 console 與 network 沒有 CORS 或未處理錯誤。
- 重新查詢後畫面顯示 9 杯。

### 測試與驗收方式

- 啟動既有 backend/frontend。
- 使用合法 frontend origin 手動完成核心流程。
- 記錄操作步驟、API status code 與畫面結果。

### 風險與依賴

- 依賴既有 PostgreSQL 開發環境與 seed data。
- Authentication 尚未實作，驗收仍使用目前 MVP 的 `merchant_id` 與 `user_id`。

### 狀態

**已完成**。

### 實際驗收紀錄

已使用真實瀏覽器完成完整流程：

- 建立具識別性的 M2 merchant/user 測試資料。
- 透過既有 frontend 的查詢操作載入 Voucher #1。
- UI 顯示剩餘 10 杯。
- 核銷前的 CORS preflight `OPTIONS` 回傳 `200 OK`。
- 核銷 `POST` 回傳 `201 Created`。
- 核銷後重新查詢 `GET` 回傳 `200 OK`。
- UI 顯示「已核銷 1 杯，剩餘 9 杯」與 `9 杯剩餘`。
- Database 確認 Voucher #1 只有 1 筆 Redemption，redeemed total 為 1。

為完成 browser query，新增了最小的「查詢寄杯」按鈕，呼叫既有的 user voucher list API；沒有新增產品功能或改動核心交易邏輯。

在瀏覽器驗收前，已先將 development database 由 `35bb885f32de` 升級至既有 Alembic head `7c2d9b8a4e11`。升級前建立並驗證了本機 backup，且確認既有 Purchase、Voucher 與 Redemption 資料未遺失。

---

## M3：Browser E2E smoke test

### 工作目標

加入最小必要的 Playwright smoke test，讓核心流程可以被重複驗證。

### 工作範圍

- 評估現有 frontend/backend 啟動方式。
- 建立一個最小 browser test。
- 驗證建立 10 杯、看到 10 杯，連續核銷三次並看到 9、8、7 杯。
- 確認測試可重複執行，且只使用獨立的 `coffee_voucher_test`。
- 使用 Playwright 控制真實 Google Chrome，不以 API 呼叫取代 UI 流程。

### 不做事項

- 不建立完整 E2E test suite。
- 不測試未實作的 QR code、authentication 或完整歷史頁。

### 完成條件

- Playwright smoke test 在乾淨測試環境中可重複通過。
- 測試資料不使用 development 或 production database。

### 測試與驗收方式

- Playwright smoke test。
- 失敗時保留足夠的 browser/network diagnostics。
- 實際驗收：`10 杯 → 查詢 10 杯 → 核銷 1 杯 → 查詢 9 杯 → 核銷 1 杯 → 查詢 8 杯 → 核銷 1 杯 → 查詢 7 杯` 通過。
- 測試資料庫安全檢查拒絕非 `coffee_voucher_test`，並由 setup 動態建立 merchant/user。
- frontend lint 與 TypeScript check 通過；完整 backend pytest `22 passed`。

### 風險與依賴

- 依賴 M2 的實際瀏覽器流程先驗收成功。
- 需要本機既有 Google Chrome 與 PostgreSQL container。
- 測試使用固定的 localhost ports 8000/3000，若已有服務佔用會拒絕執行。

### 狀態

**已完成**。

---

## M4：Alembic migration smoke check

### 工作目標

驗證全新、獨立的 PostgreSQL 測試資料庫可以從空白 schema 升級至 Alembic head。

### 工作範圍

- 使用明確隔離的測試 database。
- 執行 Alembic upgrade 至 head。
- 唯讀檢查 revision、tables、constraints 與必要欄位。
- 評估既有 Redemption 資料從 `35bb885f32de` 升級至 `7c2d9b8a4e11` 的 backfill 行為。

### 不做事項

- 不操作 `coffee_voucher` 開發資料庫。
- 不操作正式資料庫。
- 不在本里程碑修改 migration 內容。

### 完成條件

- 空白 test database 可成功升級至 head。
- schema 與 SQLAlchemy models／API 所需欄位一致。
- 測試完成後保留或清理由明確安全策略管理的 test database，不影響其他 database。
- 不對 development 或 backend/E2E test database 執行清空操作。

### 測試與驗收方式

- 在獨立 PostgreSQL database 執行 `alembic upgrade head`。
- 執行唯讀 schema inspection。
- `coffee_voucher_migration_test` 已由空白 schema 升級至 `7c2d9b8a4e11`。
- 已確認 `alembic_version`、五張 domain tables、`idempotency_key NOT NULL` 與 unique constraint。
- Backend SQLite/API tests：`18 passed, 1 skipped`；未執行會清空既有 `coffee_voucher_test` 的 PostgreSQL fixture。

### 風險與依賴

- 需要獨立且可安全初始化的 PostgreSQL database。
- 任何 schema migration 變更都必須先停止並提出方案。
- Legacy backfill runtime verification 已在獨立新資料庫完成；正式資料庫升級與完整歷史資料分布仍未驗證。

### 狀態

**已完成**。

### 最後工程驗收紀錄（2026-11-22）

- 建立獨立 `coffee_voucher_backfill_test`，確認 host 為 localhost、database identity 正確，未操作 `coffee_voucher` 或 `coffee_voucher_test`。
- 以現有 Alembic 將新資料庫升級至 `35bb885f32de`，插入兩筆可辨識的 legacy Redemption，再執行 `alembic upgrade head`。
- 驗證 legacy Redemption 數量維持 2 筆、既有欄位資料保留、`idempotency_key` backfill 為 `legacy-9501` / `legacy-9502`、欄位為 NOT NULL、unique constraint 可拒絕重複 key，且 `alembic_version = 7c2d9b8a4e11`。
- Playwright 使用獨立 `coffee_voucher_test` 與動態 seed 的 merchant/user，透過真實 Chrome UI 完成 `10 → 9 → 8 → 7`；三次核銷 POST 均為 `201`，每次使用不同 Idempotency-Key，最後 remaining 為 7。
- 本次沒有修改既有 migration、models 或核心 transaction/concurrency logic。

---

## M5：技術文件整理

### 工作目標

讓 README 與 docs 可以支援作品展示、開發重現與技術審查。

### 工作範圍

- README
- API 規格
- 系統架構圖
- 資料模型
- Transaction / Idempotency 設計說明
- 開發與測試操作文件
- 已完成與未完成範圍的明確標示

### 不做事項

- 不新增未實作的 API 或產品承諾。
- 不以文件掩蓋尚未驗證的功能。

### 完成條件

- 文件與 repository 實作一致。
- 開發者可以依文件啟動服務並執行測試。
- 清楚標示已完成、未完成與已知限制。
- README、API、data model、architecture 與 development guide 已互相連結。
- 文件不宣稱 authentication、付款、QR code、多店家、CI 或正式資料庫升級已完成。

### 測試與驗收方式

- 依文件逐步執行主要指令。
- 核對 endpoint、status code、schema 與實際程式。
- 交叉檢查 FastAPI routes/schemas、SQLAlchemy models、Alembic revisions、frontend fetch、SQLite tests、PostgreSQL tests 與 Playwright E2E。
- 執行 markdown/內容一致性檢查與 `git diff --check`。

### 風險與依賴

- 依賴 M2～M4 的驗收證據。
- Mermaid renderer 與不同 GitHub Markdown viewer 的細節差異仍需在實際展示頁面確認。

### 狀態

**已完成**。

---

## M6：研究所作品級技術案例

### 工作目標

將本專案整理成可用於研究所作品集或面試說明的技術案例。

### 工作範圍

- 問題背景
- 技術挑戰
- 架構設計
- 重要技術決策
- 測試與驗證證據
- 已知限制
- 後續改善方向

### 不做事項

- 不誇大未完成或未驗證的功能。
- 不把測試結果描述成 production load test。

### 完成條件

- 能清楚說明為何使用 PostgreSQL row locking、unique constraint 與 idempotency。
- 能以測試結果支持可靠性主張。
- 明確區分 MVP 限制與未來方向。

### 測試與驗收方式

- 使用 M1～M4 的實際 command、結果與限制作為證據。

### 風險與依賴

- 依賴前述驗收資料完整且可重現。

### 狀態

**進行中，等待申請者技術 Review**。

### 初稿紀錄

已新增 `docs/portfolio-case-study.md`，以 repository 的 backend implementation、SQLAlchemy models、Alembic migrations、SQLite/API tests、PostgreSQL concurrency tests 與 Playwright E2E 作為證據。

初稿明確區分：

- 程式與測試能證明的 behavior。
- 測試沒有涵蓋的 production、效能與分散式保證。
- Legacy Redemption backfill 已完成受控 runtime verification，但正式資料庫升級與完整歷史資料分布仍未驗證。
- Authentication、payment、QR code、CI 與 production deployment 尚未完成。
- 個人貢獻、設計動機、debugging 歷程與 AI 協作範圍待申請者確認。

### MVP 缺口盤點（2026-11-22）

本次以 `docs/product-spec.md`、`docs/user-flow.md`、目前 frontend/backend、schemas、tests 與本 M6 初稿交叉檢查。以下分類描述的是目前 repository 的實作與驗收缺口，不代表所有產品規格中的未實作項目都必須立即加入 MVP。

#### P0：核心驗收或安全邊界

- **核心可靠性流程已具備驗收證據**：Purchase + Voucher 原子建立、expired/exhausted 檢查、Redemption、derived remaining cups、idempotency、PostgreSQL row locking 與 concurrency tests 已完成；瀏覽器也已驗證 `10 → 9 → 8 → 7`。本次沒有發現可在不修改核心 transaction/concurrency 的前提下需要立即修正的 P0 production code。
- **Authentication / authorization 尚未實作，是實際部署前的安全阻塞**：目前 `merchant_id`、`user_id` 由 path/request 直接提供，不是呼叫者身份證明。加入此能力會改變 API boundary 與授權規則，依 AGENTS.md 不在本次自行實作，需由申請者確認身份模型與下一個里程碑。
- **正式資料庫升級仍未驗證**：本次已在獨立、可拋棄的 `coffee_voucher_backfill_test` 完成含兩筆既有 Redemption 的 backfill runtime verification；這不等於正式資料庫升級或完整歷史資料分布驗證。

#### P1：明顯改善展示完整度，但不是目前可靠性閉環的必要條件

- **Voucher detail endpoint / detail view**：目前 user-based voucher list 已支援核心查詢與核銷後重新查詢，但尚未提供單筆 detail route；產品文件要求的單筆檢視尚未完整呈現。
- **數位憑證展示與獨立驗證流程**：目前 UI 直接使用列表中的 `voucher_id` 觸發店員核銷，backend 會檢查 voucher 與 merchant 的關聯；但沒有「出示憑證」畫面、掃描/輸入流程或獨立驗證頁。這是 UX/展示缺口，不應在未確認憑證形式前自行加入 QR code。
- **Redemption history**：資料庫已保留 Redemption，測試也驗證建立結果，但目前沒有 history API 或消費者歷史 UI。這會降低作品展示完整度，尚不影響剩餘杯數正確性驗收。
- **`expires_at` 的資料層約束較寬鬆**：API schema 要求 `expires_at`，但目前 `Purchase` model 與 initial migration 仍允許 NULL；現有 API happy path 會驗證並拒絕無效日期，因此不影響本次流程，但若要把此 invariant 提升到 database layer，需另行提出 migration 方案。
- **店員驗證、確認、結果的角色分離**：目前單頁以「確認核銷 1 杯」按鈕與結果訊息完成最小流程，尚未拆成產品規格列出的多個畫面。是否需要拆分應依展示目的決定，不應先擴張 UI 架構。
- **瀏覽器重複三次的證據已補足**：Playwright 現在透過 UI 驗證 `10 → 9 → 8 → 7`，並檢查三個不同 Idempotency-Key 與每次 `201`；這仍不是 production load test。

#### P2：可延後的產品或工程方向

- QR code、付款、POS、多分店、多商品、轉讓、贈送、退款、展延、會員點數與完整 dashboard。
- CI、production deployment、observability、load testing 與大資料量下的 remaining aggregate 效能研究。
- 任何未被目前 MVP 驗收條件要求的品牌視覺、動畫或完整後台。

### 本次工程處理

- 未修改 production transaction、models、migration 或 concurrency logic；本次只調整 Playwright 驗收腳本、Next.js 測試啟動設定與相關文件。
- 保留 `docs/portfolio-case-study.md` 初稿，並維持 M6「進行中，等待申請者技術 Review」；不宣告 M6 完成。
- 本次沒有可安全且不改變規格的 P0 程式補強；已將需要人工決策的安全與產品邊界記錄於本節。

### 開始下一步前需人工確認

1. Authentication / authorization 的身份來源、merchant/user 授權邊界，以及是否列為作品必要功能。
2. Voucher detail、數位憑證展示／驗證、Redemption history 是否要在目前 MVP 內完成，或保留為 P1 展示方向。
3. 若要進入正式資料庫升級，需另行確認 backup、rollback、監控與執行窗口；不得直接沿用本次測試資料庫操作。

---

### 最後 MVP 展示檢查（2026-11-22）

- Frontend Voucher card 已展示商品名稱、原始購買杯數、剩餘杯數、到期日與狀態；本次只將 `active`、`expired`、`exhausted` 轉為清楚的使用者文字。
- 核銷操作已有確認按鈕、核銷中 disabled state、成功／錯誤訊息、Idempotency-Key 與核銷後重新查詢；未修改 redemption transaction。
- Redemption History 目前沒有對應 API 或 schema，無法只靠 frontend 安全補上；列為 P1 阻塞，等待產品決策，不在本次新增 endpoint。
- 本次展示補強未加入 authentication、付款、QR code、dashboard 或其他 MVP 外功能。

### 作品展示素材整理（2026-11-22）

狀態：**已完成**。

- 新增 [`docs/demo-guide.md`](demo-guide.md)，整理 5 分鐘展示腳本、瀏覽器 Network 證據、文件索引與截圖說明。
- 新增四張真實 Chrome UI 截圖：建立成功、查詢 10 杯、核銷後 9 杯、連續三次核銷後 7 杯，位於 `docs/showcase/screenshots/`。
- 截圖流程只使用已確認可清除的 `coffee_voucher_test`；重新準備測試資料時未操作 `coffee_voucher` development database。
- 瀏覽器驗收確認建立 `201`、查詢 `200`、三次核銷各 `201`，三個 Idempotency-Key 不重複，剩餘杯數為 `10 → 9 → 8 → 7`。
- 本次未重跑完整 backend／concurrency／既有 Playwright test suite；其他測試數字沿用已提交里程碑紀錄：Backend `22 passed`、PostgreSQL concurrency `4 passed`、frontend lint / TypeScript 通過。

---

## M7：RAG 題目探索

### 工作目標

探索與本專案或研究方向相關的 RAG 題目，暫不進入 UI 或產品開發。

### 工作範圍

- 比較 PostgreSQL 官方文件、OWASP Cheat Sheet Series 與 arXiv 論文資料來源。
- 定義與 CoffeeVoucher 可靠性互補的 RAG 研究問題。
- 規劃 retrieval、答案正確性、citation coverage 與 abstention 指標。
- 記錄資料授權、可取得性、實作難度與 11 月底時間成本。
- 產出 `docs/rag-research-plan.md`。

### 不做事項

- 暫不開發 UI 或第二套系統。
- 不將 RAG 功能加入 CoffeeVoucher MVP。
- 不新增第三方服務或複雜 dependency。
- 不把研究規劃描述成已完成 RAG 實作。

### 完成條件

- 已比較 2～3 種資料來源並說明取捨。
- 有明確題目、資料來源、研究問題與可衡量指標。
- 有 11 月底前可執行的最小研究步驟與待確認決策。

### 測試與驗收方式

- 文件化研究假設、資料限制與評估方法。

### 風險與依賴

- 資料來源的授權、品質與可取得性需先確認。

### 狀態

**進行中：第一階段 prototype 已完成，等待研究 Review**。

### Prototype 實作紀錄（2026-11-22）

- 已建立獨立 `rag/` 目錄，未修改 CoffeeVoucher production code、database、frontend 或既有測試。
- 已完成 PostgreSQL 官方文件 corpus preparation、BM25 keyword retrieval、TF-IDF vector retrieval、citation-aware extractive answer 與 24 題 evaluation set。
- 初步 corpus 為 85 chunks；BM25 Recall@3 `0.425`、MRR `0.500`；TF-IDF Recall@3 `0.381`、MRR `0.357`。
- 已完成 evaluation audit 與人工評估模板；gold 以 source ID 為粒度，沒有使用 chunk ID，且明確標示 No Retrieval 是 abstention negative control。
- `answer_correctness` 與 `unsupported-claim rate` 尚未人工標註，不宣稱已完成答案品質研究；目前沒有獨立 validation/test split，abstention/citation 指標仍是探索性結果。TF-IDF abstention accuracy 由歷史 `0.833` 變為最終 `0.792`，原因是 evidence gate 收緊，Recall/MRR 未變。hybrid retrieval、LLM generation 與第二外部 corpus 仍未實作。

---

## 3. 里程碑執行原則

- 一次只進入一個里程碑。
- 未完成目前里程碑前，不自行開始下一個里程碑。
- 任何涉及 schema migration、資料刪除、核心 transaction/concurrency、authentication/authorization 或重大架構調整的工作，都必須先停止並提出方案。
- 測試結果必須區分「通過」、「跳過」、「未驗證」與「阻塞」。
- 每個里程碑完成後，回報變更摘要、測試結果、已知風險、尚未驗證項目與重要學習觀念。
