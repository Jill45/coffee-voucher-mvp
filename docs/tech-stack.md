# 技術棧｜數位寄杯憑證系統 MVP

## 1. 文件目的

本文件定義數位寄杯憑證系統 MVP 的主要技術選型，以及每項技術的選擇理由。

本專案同時有兩個目標：

1. 快速完成可驗證的 MVP
2. 作為跨市場通用的工程作品集

因此技術選型不能只看開發速度，也需要能清楚展示：

- 前端產品實作能力
- API 設計
- 關聯式資料建模
- transaction
- concurrency
- idempotency
- testing
- deployment
- production readiness


## 2. 技術棧總覽

### Frontend

- Next.js
- React
- TypeScript

### Backend

- Python
- FastAPI

### Database

- PostgreSQL
- SQLAlchemy

### Testing

- pytest
- Playwright

### Infrastructure / Tooling

- Docker / Colima（本機 PostgreSQL runtime）
- GitHub Actions：規劃中；目前 repository 沒有 workflow

### Deployment

部署方向仍是規劃，repository 尚未完成 production deployment：

- Frontend：Vercel
- Backend：可部署至支援 Docker / Python 的平台
- Database：Managed PostgreSQL


## 3. Frontend：Next.js + React + TypeScript

### 為什麼選 React

React 具有高市場辨識度，也適合建立互動式 Web 產品。

本專案會有：

- 消費者端
- 店員端
- 多個互動流程
- MVP 目前以單頁 UI 驗證核心流程
- Mobile-first UI

QR 憑證、即時更新與分離的 consumer/merchant dashboard 仍是未來方向，不是目前已完成的 frontend 功能。

因此使用 React 可以清楚展示元件化與前端狀態設計能力。


### 為什麼選 Next.js

Next.js 提供完整的 Web application framework，可以處理：

- routing
- layout
- server / client rendering
- data fetching
- production build
- deployment integration

使用 Next.js 可以減少 MVP 初期的基礎設定成本，讓開發重點回到產品流程本身。


### 為什麼使用 TypeScript

TypeScript 的主要目的不是增加技術名稱，而是降低前後端資料介面錯誤。

例如：

- Voucher status
- API request / response
- Redemption data
- User / Merchant 資料

都適合使用明確型別描述。

在本專案中，TypeScript 應用來提高：

- 可讀性
- refactor 安全性
- API contract 清楚度
- IDE / Codex 開發體驗


### 作品集要展示的能力

Frontend 至少要展示：

- Mobile-first UI
- React component design
- TypeScript modeling
- API integration
- loading / error state
- form validation
- responsive layout
- consumer / merchant 不同使用流程


## 4. Backend：Python + FastAPI

### 為什麼使用獨立 Backend

本專案刻意不把所有 business logic 都放在 Next.js。

原因是作品集需要清楚展示：

- API design
- business rules
- transaction
- concurrency
- idempotency
- database access

Authentication/authorization 是後續 boundary，目前不在實作範圍。

如果全部放進前端 framework，這些後端能力比較不容易被看見。


### 為什麼選 Python

Python 語法相對簡潔，可以降低 MVP 開發成本。

同時 Python 在：

- Web backend
- AI
- automation
- data
- startup engineering

都有很高的可延伸性。

這也符合本作品集希望保留跨市場用途的目標。


### 為什麼選 FastAPI

FastAPI 適合快速建立型別清楚的 API。

主要優點：

- 與 Python type hints 整合
- request validation 清楚
- response schema 清楚
- 自動產生 OpenAPI 文件
- 適合 REST API
- 與 pytest 整合自然

對本專案而言，FastAPI 可以讓核心 business logic 集中在 Backend。


### Backend 主要責任

Backend 應負責：

- 建立寄杯
- 建立 Voucher
- 兌換寄杯
- 到期判斷
- Voucher status
- transaction
- concurrency
- idempotency

目前 API 也會依 merchant path 驗證 Voucher 歸屬，但 authentication/authorization 尚未實作；完整憑證驗證頁與 redemption history UI 尚未完成。


### 作品集要展示的能力

Backend 至少要展示：

- REST API design
- request validation
- domain logic
- error handling
- transaction
- concurrency control
- idempotent redemption
- API testing

Authentication/authorization、完整 audit UI 與 production observability 尚未納入目前 MVP。


## 5. Database：PostgreSQL

### 為什麼選關聯式資料庫

本產品核心資料具有明確關聯：

User
→ Purchase
→ Voucher
→ Redemption

同時兌換流程有高度資料一致性需求。

因此關聯式資料庫比單純 key-value 或 document database 更適合。


### 為什麼選 PostgreSQL

PostgreSQL 可以很好地支援：

- relational modeling
- constraints
- foreign keys
- transaction
- locking
- concurrency
- indexing

尤其本專案最重要的情境：

> 剩最後 1 杯時，同時收到兩個兌換要求。

這類問題正好適合透過 PostgreSQL 的 transaction 與 locking 機制處理。


### 作品集要展示的能力

Database 部分至少要展示：

- schema design
- primary / foreign key
- constraint
- migration
- transaction
- query design
- concurrency safety
- index 選擇


## 6. ORM：SQLAlchemy

### 為什麼使用 SQLAlchemy

SQLAlchemy 是 Python 生態成熟的 ORM / SQL toolkit。

使用目的：

- 對應 domain model 與 database schema
- 管理 transaction
- 提高 query 可讀性
- 保留必要時使用 SQL 的彈性

本專案不應因 ORM 而忽略 SQL 與 transaction 本身的行為。


## 7. Testing：pytest

### 為什麼選 pytest

pytest 適合 FastAPI / Python backend 的測試。

主要測試：

- Voucher 建立
- Voucher 到期
- 正常兌換
- 0 杯兌換
- 重複兌換
- concurrent redemption
- merchant ownership check
- transaction rollback


### 作品集目標

測試不應只測 happy path。

必須特別展示 business rule testing。


## 8. End-to-End Testing：Playwright

### 為什麼使用 Playwright

pytest 主要驗證 Backend 與 business logic。

Playwright 則驗證使用者實際操作流程。

例如：

店員建立 10 杯寄杯
→ 消費者看到 10 杯
→ 消費者出示憑證
→ 店員確認兌換
→ 消費者看到 9 杯

這能證明前端、後端、資料庫整條流程真的可以一起工作。


## 9. Docker

### 為什麼使用 Docker

Docker 的目的不是展示複雜 infrastructure，而是讓開發環境可重現。

目前 Docker/Colima 只用於本機既有 PostgreSQL container；repository 尚未提供 Dockerfile 或 `docker compose` workflow。完整 containerized startup 是未來改善方向。

目前本機啟動方式是：

- `colima start`
- `docker start coffee-postgres`
- `uv run uvicorn ...`
- `npm run dev`

這樣可以在不虛構尚未存在的 infrastructure 設定下保留可重現的開發步驟。


### 作品集價值

可以展示：

- environment isolation
- reproducible development
- service configuration
- environment variables


## 10. GitHub Actions（規劃中）

repository 目前沒有 `.github/workflows`，因此 CI 不是已完成能力。未來若加入 CI，預計執行：

- lint
- type check
- backend tests
- frontend tests

後續如果穩定，可以加入：

- E2E test
- build verification


### 預期目的

未來讓作品集呈現：

> 程式不是只有本機可以跑，而是有基本的工程品質流程。


## 11. 為什麼目前不選其他技術

### 不使用微服務

MVP 規模不足以合理化微服務。

目前單一 backend service 即可。

避免增加：

- service communication
- deployment complexity
- distributed transaction
- observability complexity


### 不加入 Redis

目前沒有明確需求。

如果未來真的出現：

- caching
- rate limiting
- distributed locking
- queue

再依需求導入。


### 不加入 Kafka

目前沒有 event streaming 需求。

為了作品集強行加入 Kafka 會增加不必要複雜度。


### 不加入 Kubernetes

目前不需要 multi-service production orchestration。

Docker/Colima 目前只支援本機 PostgreSQL runtime；可重現的完整 container deployment 尚未建立。


### 不以 Supabase 取代 Backend

Supabase 可以大幅加快 MVP 開發，但本作品集希望明確展示：

- backend ownership
- API design
- transaction
- concurrency
- 未來可加入 authorization boundary

因此目前採用獨立 FastAPI backend。


## 12. 技術選型原則

本專案的選型原則：

1. 技術必須服務產品需求。
2. 優先選市場辨識度高的技術。
3. 必須能展示工程能力，而不是只追求功能完成。
4. 不為作品集刻意堆疊不需要的技術。
5. 每新增一項 dependency，都應有明確問題需要解決。
6. MVP 優先維持簡單架構。
7. 技術複雜度應隨真實需求成長。


## 13. 預期作品集訊號

完成後，希望這個專案可以向面試官傳達：

> 我能從產品問題開始，設計使用流程、資料模型與 API，
> 使用 React / TypeScript 建立 mobile-first 前端，
> 使用 FastAPI / PostgreSQL 實作可靠的交易邏輯，
> 處理 concurrency 與 idempotency，
> 並透過測試與可重現的本機環境把 MVP 做到可驗證。

Authentication/authorization、CI、production deployment 與完整 QR 流程仍屬後續工作，不應被目前 repository 視為已完成。
