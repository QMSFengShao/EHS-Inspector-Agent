# EHS 现场安全检查 Harness v0.1：架构与边界

## 一、适用范围

- 处理包含安全检查表和逐行关联现场照片的 DOCX 预检查文档。
- 视觉模型只输出可见事实和风险候选，不独立给出最终危险源、违规或合规性认定。
- 本地优先保存客户证据，最终结论由具名人员审核。
- 使用 OOXML 局部修改方式生成新 DOCX，客户源文件保持不变。

## 二、执行阶段

1. `ingest`（导入）：识别检查表，为检查项建立唯一 ID，提取嵌入在对应行的图片，记录 SHA-256。
2. `vision`（可选视觉分析）：调用兼容 `/chat/completions` 的多模态端点，只生成候选观察结果。
3. `law-verify`（规划中）：核验法规条款、版本、适用范围与生效日期。当前原型实际提供的是有限的本地目录匹配命令 `law-match`。
4. `review`（人工复核）：由具名审核人员确认结论并填写依据。
5. `export`（导出）：仅将已确认的结论写入**新的** DOCX，其他压缩包组件保持一致。

## 三、必须执行的质量门禁

- 导出前核对源文件完整性。
- 没有图片就没有视觉识别结果，不能据此认定“安全”。
- 单张图片无法证明隐蔽的电气接地、压力或尺寸、证件有效性、机械内部状态或法规适用性。
- 源文件中的法规引用在核验前均属于 `UNVERIFIED_SOURCE_TEXT`（尚未独立核验的源文引用）。
- 模型可以提出建议，但不能直接设置“符合”或“不符合”的最终状态。
- 不得静默将客户现场照片传输到外部服务。
- 不得原地修改客户提供的 DOCX。

## 四、未来可拆分的专业 Skills

- `ehs-docx-intake`：DOCX 结构与证据来源追踪。
- `ehs-visual-observation`：工业设备可见风险观察与识别局限。
- `ehs-law-grounding`：法规版本、条款原文及适用性核验。
- `ehs-human-review`：人工确认、修改理由与审计记录。
- `ehs-ooxml-export`：严格控制 OOXML 修改范围及版面回归检查。

## 五、未来的 MCP 方案（v0.1 不依赖）

可信本地 MCP 服务首先提供只读工具：`get_check_item`、`list_evidence`、`search_verified_clauses`。修改结论及导出等写入操作必须经过明确人工批准。不能把未经校验的网页抓取内容当作具有权威性的法规依据。

## 六、真实场景评测方案

由具有相关资质或经验的专业人员建立参考标签，按设备类型、风险类别、照片可见程度分组。分别统计：图片与检查项关联准确率、漏检率、误检率、缺乏证据的断言比例、引用条款的版本及适用性准确率、DOCX 版式保真度。“无法确认”必须是合法的模型输出。
## Agent v0.2 orchestrator

`agent-pilot`: parse immutable evidence -> visual scene classifier -> open scan ->
local checklist retrieval -> guided scan -> validate IDs and coverage -> candidate review queue.
Each inferential pass is logged. The scene and guided passes do not see the open findings.
The legal citations path remains separately curated and under human applicability review.
See the repository README and CLI help for operational boundaries.
