# CoffeeVoucher RAG Prototype

研究題目：**Evidence-grounded RAG for Transaction and Concurrency Explanations**。

這是一個獨立的研究 prototype，不會被 CoffeeVoucher frontend/backend 呼叫，也不修改產品 transaction、database model、migration 或測試流程。第一階段刻意不使用付費 API、外部 LLM 或需要下載的 embedding model。

## 研究目標

驗證小型、可追溯的 retrieval 是否能支援 transaction、isolation、explicit locking 與 CoffeeVoucher concurrency 設計的技術說明，並在 corpus 沒有證據時拒答。

目前 prototype 的 generation 是 extractive citation-aware composer：回答只組合檢索到的 chunk 摘要，引用實際產生的 chunk ID，不自行發明來源。這不是通用 LLM answer quality 的結論。

## Corpus

來源清單位於 [`corpus/sources.json`](corpus/sources.json)：

- PostgreSQL 19 官方文件：Explicit Locking、Transaction Isolation、Concurrency Control、Transactions tutorial。
- Repository evidence：architecture、API、data model、development、portfolio case study，以及 redemption implementation / PostgreSQL tests。

官方 PostgreSQL 頁面固定使用 `/docs/19/` URL；每次準備時會記錄 resolved URL、文件版本標記、取得時間與 chunk 數量到 `rag/data/manifest.json`。下載後的 corpus 不納入 Git，避免把官方文件鏡像進 repository；只提交來源 manifest 與準備程式。

## Chunking 與 Citation

- 每個來源切成約 180 words，overlap 35 words。
- 每個 chunk 有穩定的 `chunk_id`、source ID、locator、URL 或 repository path。
- Citation 只引用實際 retrieved chunk，例如 `[pg-explicit-locking::chunk-0001]`。
- 低於 confidence threshold 時回答「目前 corpus 沒有足夠證據回答此問題」。

## Retrieval

### Keyword Retrieval

使用純 Python BM25 baseline，參數 `k1=1.5`、`b=0.75`。

### Vector Retrieval

使用純 Python TF-IDF cosine vector baseline。這不是 neural embedding；沒有模型下載、GPU 或 API 成本，適合本階段建立可解釋的比較基準。

### Hybrid Retrieval

本階段尚未實作 hybrid retrieval；先保留 BM25 與 TF-IDF 的可重現比較。

## Evaluation

`questions.jsonl` 包含 24 題：定義、isolation、CoffeeVoucher case study、testing、migration、多證據與 out-of-corpus 拒答題。每題人工指定 `gold_source_ids`，作為 retrieval evaluation 的 ground truth；這不是模型自動產生的答案。

目前計算：

- Retrieval Recall@k：gold source 是否出現在 top-k retrieved source，按每題命中的 gold source 比例計算。
- MRR：第一個命中 gold source 的 reciprocal rank，對 answerable questions 平均。
- Citation precision：回答引用的 source IDs 中，屬於該題 gold source 的比例。
- Citation recall：該題 gold source 中，被回答引用的比例。
- Abstention accuracy：answerable / unanswerable 標籤與 generator 是否拒答相符的比例。

`answer_correctness` 與 `unsupported_claim_rate` 不會由 prototype 假造；它們需要逐題、逐 claim 的人工標註。結果檔會明確保留為未完成或待人工評估。

人工審查欄位與評分建議見 [`human-evaluation-template.md`](human-evaluation-template.md)；目前所有人工欄位保持空白。

評估不是 supervised train/test 實驗：BM25 與 TF-IDF 會在完整 corpus 建立 retrieval index，這是 retrieval 的正常 index 建立方式；問題集的 gold 只到 source ID 粒度，沒有使用 chunk ID。另一方面，evidence gate 曾依 out-of-corpus smoke query 做過人工調整，因此 abstention 與 citation 指標目前是 exploratory evidence，不是 blind holdout estimate。

## Reproduce

從 repository root 執行：

```bash
python -m rag.scripts.prepare_corpus
python -m rag.evaluate --output rag/results/evaluation.generated.json
python -m rag.ask "Why does CoffeeVoucher lock the Voucher row before recalculating redeemed cups?"
```

若本機 Python CA 憑證設定無法直接下載 HTTPS，可先用系統的 `curl` 將同一批官方頁面放入被忽略的 raw cache，再執行相同 pipeline；不要使用 `--insecure`：

```bash
mkdir -p rag/data/raw
for source in explicit-locking transaction-iso mvcc tutorial-transactions; do
  curl --fail --silent --show-error --location \
    "https://www.postgresql.org/docs/19/${source}.html" \
    -o "rag/data/raw/pg-${source}.html"
done
python -m rag.scripts.prepare_corpus --raw-dir rag/data/raw
```

如果環境沒有 repository root 的 Python path，可使用：

```bash
PYTHONPATH=. python -m rag.scripts.prepare_corpus
PYTHONPATH=. python -m rag.evaluate --output rag/results/evaluation.generated.json
```

測試：

```bash
PYTHONPATH=. uv run --project backend pytest rag/tests
```

Corpus preparation 會連線下載 PostgreSQL 官方 HTML，並讀取本 repository 文件；不會連線 CoffeeVoucher PostgreSQL database，也不需要 `DATABASE_URL`。

## 實際結果與限制

截至 `2026-11-22`，使用 85 chunks 與 24 題問題（其中 20 題有 gold source、4 題為 out-of-corpus）完成一次實驗。`rag/results/evaluation.generated.json` 是本機 ignored output，會保存完整逐題紀錄；摘要如下：

公開 clone 未提交下載後的 ignored corpus，因此直接執行 `rag/tests` 時為 `7 passed, 1 skipped`；skip 是需要 `rag/data/corpus.jsonl` 的 corpus-copy audit。歷史 prepared-corpus 驗收為 `8 passed`。相同 corpus 與問題集重跑兩次，五項數值指標完全一致；只有 `evaluated_at` 時間欄位不同。

| System | Recall@3 | MRR | Citation precision | Citation recall | Abstention accuracy |
| --- | ---: | ---: | ---: | ---: | ---: |
| No retrieval | 0.000 | 0.000 | 0.000 | 0.000 | 0.125 |
| Keyword BM25 | 0.425 | 0.500 | 0.405 | 0.425 | 0.875 |
| Vector TF-IDF | 0.381 | 0.357 | 0.357 | 0.381 | 0.792 |

這些是 source-ID 粒度的 prototype 指標，不是人工判定的答案正確率。`answer_correctness` 與 `unsupported_claim_rate` 仍為未完成，因為尚未逐題、逐 claim 建立人工 rubric；不得把它們解釋成零錯誤。歷史上較寬鬆的 evidence gate 曾得到 TF-IDF abstention accuracy `0.833`；加入 query-term coverage 與 stopword gate 後，最終值為 `0.792`。這不是 retrieval 公式修正，Recall/MRR 未變，而是更嚴格的拒答門檻讓部分 answerable 題目也拒答。一次 answer smoke check 確認 out-of-corpus throughput 問題會明確拒答，但其 top-k 仍可能包含泛用的 isolation 段落，這是目前 retrieval / abstention gate 的已知限制。

不要把尚未執行的結果寫成通過，也不要把小型 corpus 的結果解釋成 production accuracy、load test 或通用模型能力。

目前限制：

- 沒有 LLM generation，因此尚未比較 no-retrieval / retrieval 對自由生成答案 correctness 的影響。
- TF-IDF 是透明 baseline，不等同於語意 embedding。
- gold evidence 以 source ID 為粒度，尚未做到人工標註到精確段落與 claim。
- 問題集與 corpus 同時服務於探索性研究，沒有獨立 validation/test split；gate 參數的 post-hoc 調整可能使 abstention/citation 指標偏樂觀或偏保守。
- 只有 24 題初步 evaluation set，尚不足以支持泛化結論。
- PostgreSQL 官方文件目前固定為 19；若研究要升級版本，需修改 source manifest、重新準備 corpus，並保存新的 manifest 與結果。
- 未加入 OWASP、arXiv 或其他第二外部 corpus。
