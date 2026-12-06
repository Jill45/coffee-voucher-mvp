# RAG 研究規劃｜CoffeeVoucher 研究所申請準備

> 研究規劃版本：2026-11-22。本文只規劃研究，不新增 CoffeeVoucher 產品功能、不開發第二套系統、不建立 UI。

## 1. 研究定位

CoffeeVoucher 已完成預付寄杯核銷流程的 transaction、idempotency 與 PostgreSQL concurrency 驗收。RAG 研究不再重做產品，而是延伸研究一個與現有作品互補的問題：

> Retrieval 是否能讓系統更可靠地回答資料一致性、併發控制與安全邊界問題，並提供可追溯的證據？

研究輸出應服務於技術理解與研究所面試說明，不宣稱已完成 production RAG 系統。

## 2. 候選資料來源比較

| 候選來源 | 可取得性與授權注意 | 實作難度 | 可量化評估 | 與 CoffeeVoucher 互補性 | 預估時間 |
| --- | --- | --- | --- | --- | --- |
| PostgreSQL 官方文件 | 官方 HTML、主題集中；本 prototype 固定 PostgreSQL 19 並記錄抓取日期 | 低至中 | locking / isolation 問答的 retrieval recall、答案正確性、引用支援率 | 高：直接對應 `SELECT FOR UPDATE`、transaction 與 concurrency | 2～4 天 |
| OWASP Cheat Sheet Series | 官方安全指南，內容短且易於建立問題集；需保留授權與來源連結 | 低 | IDOR / authorization 問答正確性、unsupported-claim rate、拒答準確率 | 中至高：可把目前尚未實作的 authorization 風險轉成研究問題，但不能假裝產品已具備 auth | 1～2 天 |
| arXiv CS.DB / CS.SE 論文 | 官方 API 可查詢 metadata；全文資料量大、授權與 PDF 解析成本較高 | 高 | citation recall、跨論文 retrieval、答案正確性與 evidence coverage | 高：具研究深度，但容易超出 11 月底時間與目前 MVP 主題 | 5～10 天以上 |

來源查閱：

- [PostgreSQL 19 Explicit Locking](https://www.postgresql.org/docs/19/explicit-locking.html)
- [PostgreSQL 19 Concurrency Control](https://www.postgresql.org/docs/19/mvcc.html)
- [OWASP Insecure Direct Object Reference Prevention](https://cheatsheetseries.owasp.org/cheatsheets/Insecure_Direct_Object_Reference_Prevention_Cheat_Sheet.html)
- [arXiv API User's Manual](https://info.arxiv.org/help/api/user-manual.html)
- [arXiv Bulk Data Access](https://info.arxiv.org/help/bulk_data_s3.html)

## 3. 優先研究方向

### 題目

**Evidence-grounded RAG for transaction and concurrency explanations**

第一階段以 PostgreSQL 官方文件為主要外部 corpus，並以 CoffeeVoucher 自有的 `docs/`、API、測試與 migration 說明作為本地案例 corpus。OWASP 文件列為第二階段可選擴充，不在第一階段同時引入多個外部 corpus。

### 研究問題

1. 加入 retrieval 後，模型對 `SELECT FOR UPDATE`、transaction boundary 與 isolation semantics 的回答正確性是否提升？
2. retrieval 結果是否能支援回答中的重要技術主張，並降低無證據推論？
3. 當問題超出 corpus 或 CoffeeVoucher 尚未實作的 authentication 範圍時，系統能否正確標示「資料不足」而不是產生看似合理的答案？

### 最小資料範圍

- PostgreSQL：Explicit Locking、Concurrency Control、transaction / isolation 相關章節。
- Repository：`docs/architecture.md`、`docs/data-model.md`、`docs/api.md`、`docs/development.md`、`docs/portfolio-case-study.md`、相關 API 與測試名稱。
- 每個 chunk 保留來源 URL 或 repository path、章節／行號與版本或查閱日期。

## 4. 評估設計

### 問題集

先建立 20～30 題人工標註問題，分成：

- 定義題：row-level lock、READ COMMITTED、idempotency。
- 案例題：為何 CoffeeVoucher 鎖 Voucher row，而不是只查 Redemption。
- 邊界題：SQLite 能證明什麼、不能證明什麼。
- 反事實題：若沒有 unique constraint，concurrent same-key request 可能發生什麼事。
- 拒答題：authentication、production load、所有歷史 backfill 是否已被本 repository 證明。

### 指標

- **Retrieval Recall@k**：gold evidence 是否出現在前 k 個 passages。
- **MRR**：第一個正確 evidence 的排名。
- **Answer correctness**：由 rubric 評分技術事實、條件與限制是否正確。
- **Citation support precision / recall**：引用是否真的支持主張，以及重要主張是否都有證據。
- **Unsupported-claim rate**：答案中無 corpus 支持的技術主張比例。
- **Abstention accuracy**：遇到 corpus 沒有證據時，是否正確標示無法判定。
- Latency 與 token cost 只作次要工程指標，不在第一階段做 production SLA 宣稱。

比較至少包含：

1. no-retrieval baseline
2. keyword / metadata filtering baseline
3. vector retrieval 或 hybrid retrieval prototype

## 5. 11 月底前的最小工作分解

1. 固定 PostgreSQL 官方文件版本與來源清單。
2. 整理 repository evidence manifest，不改動產品程式。
3. 建立 20～30 題問題與 gold passages。
4. 定義答案與 citation rubric。
5. 先做小型 retrieval evaluation，不開發 UI。
6. 將結果、限制與下一步寫入研究紀錄。

## 6. 明確不做事項

- 不把 RAG 接入 CoffeeVoucher frontend 或 backend。
- 不加入第二套產品系統、登入、付款或 dashboard。
- 不使用未確認授權的大型全文資料集。
- 不把小型 corpus 實驗結果描述成通用模型能力或 production 效能。

## 7. 待申請者確認

- 是否以 PostgreSQL 官方文件作為唯一第一階段外部 corpus。
- 問題集是否要加入 OWASP authorization 題目。
- 使用的 embedding / LLM、成本上限與是否允許外部 API。
- 評分 rubric 與「足以支持研究所申請」的最低 evidence 標準。

## 8. Prototype 實作紀錄（2026-11-22）

狀態：**第一階段 prototype 已完成；研究結論尚未完成**。

### 已完成

- 建立獨立 `rag/` 目錄，不修改 CoffeeVoucher production code、database 或 frontend。
- 以 PostgreSQL 19 官方 documentation 的 Explicit Locking、Transaction Isolation、Concurrency Control 與 Transactions tutorial 為外部 corpus，並加入 repository architecture、API、data model、development、case study、redemption code 與 PostgreSQL tests 作為本地 evidence。
- 建立可重複的 `rag/scripts/prepare_corpus.py`：記錄準備時間、source URL、resolved URL、版本標記、取得方式與 chunk 數量；使用約 180 words、35 words overlap。
- 完成 BM25 keyword retrieval 與純 Python TF-IDF cosine vector retrieval。
- 完成 citation-aware extractive answer composer；引用只來自實際 retrieved chunk，低 query-term coverage 時拒答。
- 建立 24 題初步 evaluation set，包含 20 題 answerable 與 4 題 out-of-corpus 題目。

### 實際初步結果

本次產生 85 chunks。以 top-k=3 執行：

| System | Recall@3 | MRR | Citation precision | Citation recall | Abstention accuracy |
| --- | ---: | ---: | ---: | ---: | ---: |
| No retrieval | 0.000 | 0.000 | 0.000 | 0.000 | 0.125 |
| Keyword BM25 | 0.425 | 0.500 | 0.405 | 0.425 | 0.875 |
| Vector TF-IDF | 0.381 | 0.357 | 0.357 | 0.381 | 0.792 |

指標以 source ID 為 gold evidence 粒度；citation precision / recall 是 retrieval evidence proxy，不等同於人工語意支持判定。`answer_correctness` 與 `unsupported-claim rate` 尚未有人工 claim-level annotation，因此沒有填入或推估數字。out-of-corpus smoke check 已能拒答，但 top-k 仍可能出現泛用相關段落，顯示後續需要更好的 reranking、query classification 或人工標註。

本次 audit 確認問題集沒有直接複製 corpus 原文，gold label 使用 source ID 而非 chunk ID；但目前沒有獨立 validation/test split。evidence gate 曾依 out-of-corpus smoke query 做人工調整，因此 abstention 與 citation 指標只能視為探索性結果，不能當作無偏泛化估計。No Retrieval 是同一問題集上的空 evidence abstention negative control，不是自由生成答案模型。

TF-IDF abstention accuracy 的歷史值 `0.833` 來自較寬鬆的 evidence gate；加入 query-term coverage 與 stopword gate 後，最終值為 `0.792`。這是拒答門檻行為改變，不是 TF-IDF retrieval 公式改變；Recall@3 與 MRR 維持不變。

### 執行與限制

`rag/tests`：`8 passed`；相同 corpus 與問題集重跑兩次，五項數值指標完全一致。第一階段不使用 LLM、付費 API 或 embedding model；因此尚未比較自由生成答案的 correctness，也尚未加入 hybrid retrieval。人工評估欄位模板位於 `rag/human-evaluation-template.md`，目前保持空白。官方文件的 raw HTML 僅存在本機被忽略的 `rag/data/raw/`，repository 只保存 source manifest、pipeline、問題集與方法文件。
