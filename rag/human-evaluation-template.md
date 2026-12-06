# Human Evaluation Template

本模板只提供人工審查欄位，不預填任何人工結果。`Ground Truth / Evidence` 可以先填入問題集中的 gold source ID；`Answer Correctness`、`Unsupported Claims`、`Citation Quality` 與 `Reviewer Notes` 必須由審查者實際閱讀答案與來源後填寫。

## 評分建議

- **Answer Correctness**：`correct` / `partially_correct` / `incorrect` / `abstain_appropriate` / `abstain_inappropriate`
- **Unsupported Claims**：列出每個沒有被 evidence 支持的主張；沒有則填 `none`。
- **Citation Quality**：`supports_claim` / `partially_supports` / `not_supporting` / `missing`
- **Reviewer Notes**：記錄判定理由，不要把模型推測當成 repository 或 PostgreSQL 文件事實。

## Review table

| Question ID | Question | Ground Truth / Evidence | Retrieved Chunks | Generated / Extracted Answer | Answer Correctness | Unsupported Claims | Citation Quality | Reviewer Notes |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
|  |  |  |  |  |  |  |  |  |
|  |  |  |  |  |  |  |  |  |
|  |  |  |  |  |  |  |  |  |

建議從 `rag/results/evaluation.generated.json` 複製每題的 question、retrieved chunks、answer 與 citations，再由人工逐題填寫空白欄位。這份模板刻意不宣稱任何人工評估已完成。
