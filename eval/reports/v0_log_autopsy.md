# V0 日志深度归因（脱敏，零 API）

- 日志 SHA-256: 66d114b7270fa240c7fe24723cde2e28cd0ffaa8662266bd3509f5c54f840bf7
- 生产指纹: 3da7a70a4fcdf3c935aa2aaab69e3ac0727abed904a4440482e01f8d842ff239
- 样本: 13；失败: 0。
- 只读日志/源码；不含原始场景文本、企业/人员身份、绝对路径、密钥或图像；未执行模型请求。
- 模型和真值尚未完成专家复判；以下词法统计不是准确率、误报率或真实有效增量。

## 1. 耗时和请求
总耗时 7526.18s；均值 578.94s；中位数 608.78s；最大 860.45s；最小 370.14s。
HTTP POST 尝试 64 次，阶段调用 64 次，差额 0 次（若为零，未观察到额外 POST；不能证明重试耗时为零或上游无重试）。

|阶段|调用数|占全部阶段调用|检查结果数|逐阶段耗时均值/中位/最大|耗时占比|
|---|---:|---:|---:|---|---|
|scene|13|20.31%|0|未记录|不可计算|
|open|13|20.31%|0|未记录|不可计算|
|guided_1|13|20.31%|52|未记录|不可计算|
|guided_2|13|20.31%|49|未记录|不可计算|
|guided_3|8|12.50%|30|未记录|不可计算|
|guided_4|4|6.25%|8|未记录|不可计算|
|Guided 合计|38|59.38%|139|未记录（V0）|不可计算|
|额外 POST 差额|0|—|—|未记录|不可计算|

V0 stage_trace 仅有 stage + output/error；event_trace 记录阶段及 progress 次序，无起止时间戳。无法拆解场景、开放、各批次、网络、解析、退避、预处理的真实耗时。请求占比不是时间占比。建议只在未来 eval observer 中对 _post_stage 和 Session.request 使用 time.monotonic_ns()，记录 stage/batch/attempt/start/end/status，异常 finally 记录；流式读取结束才作为阶段结束，HTTP 返回响应头不能当作完整下载；另记录整图边界。保持原调用参数、顺序、返回值及重试行为不变。当前未应用任何埋点补丁。

## 2. 通道体量与重叠
|ID|Open|Guided|异常|证据不足|未入镜|无异常|异常与Open主题重叠|异常与Open高文本重叠|异常与前序Guided主题重叠|
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
|dev_01|3|7|6|1|0|0|6|0|4|
|dev_05|3|7|5|1|1|0|5|0|3|
|dev_07|3|11|5|6|0|0|5|0|3|
|dev_08|4|14|7|7|0|0|7|0|6|
|dev_09|6|14|5|8|1|0|4|0|2|
|dev_12|4|12|2|9|1|0|1|0|0|
|dev_13|5|9|4|3|2|0|4|0|2|
|dev_16|3|9|4|5|0|0|2|0|1|
|dev_23|3|10|1|7|2|0|1|0|0|
|dev_06|4|11|1|10|0|0|1|0|0|
|dev_10|2|14|1|10|3|0|1|0|0|
|dev_11|3|14|1|12|1|0|0|0|0|
|dev_17|3|7|2|5|0|0|2|0|1|
|合计|46|139|44|84|11|0|39|0|22|

主题代理重叠：39/44 条 Guided 异常与同图 Open 至少共享一个主题；高文本代理重叠：0/44；Guided 异常与前序异常主题重叠 22 条、高文本重叠配对 0 对。
定义：对 visible_fact + risk_candidate 做固定中文主题正则匹配；共享主题不代表同一隐患。高文本代理为去标点精确相同或字符二元组 Jaccard>=0.48 且共享主题。非重叠不等于有效新增。主题词典在 eval/v0_tools.py；不自动判误报或语义去重真值。

|Check ID（按异常降序）|异常|证据不足|未入镜|无异常|总数|
|---|---:|---:|---:|---:|---:|
|G02|8|5|0|0|13|
|G03|7|6|0|0|13|
|G04|7|6|0|0|13|
|H01|4|4|1|0|9|
|S02|4|3|0|0|7|
|M03|3|7|0|0|10|
|M02|3|6|1|0|10|
|G01|2|10|1|0|13|
|S01|2|2|3|0|7|
|M01|1|9|0|0|10|
|H02|1|7|1|0|9|
|E01|1|6|1|0|8|
|E02|1|4|3|0|8|
|E03|0|8|0|0|8|
|P01|0|1|0|0|1|

证据不足频次 Top 5：G01=10；M01=9；E03=8；H02=7；M03=7。低价值只是待复核假设；证据不足有时正是所需输出。

## 3. Prompt Bleed 词法审计
按最终 Open/Guided 四个文本字段（含核查事项列表）逐字匹配，按候选及图像计数；不重复统计 stage_trace/production_result 的镜像字段。词项可嵌套（例如应急推杆与推杆），不相加。命中表示存在措辞，不代表该场景一定无关。

|关键词|Open 次数/条目/图ID|Guided 次数/条目/图ID|
|---|---|---|
|应急释放|4/3/dev_13,dev_16,dev_23|42/26/dev_01,dev_05,dev_06,dev_07,dev_08,dev_09,dev_10,dev_11,dev_12,dev_13,dev_16,dev_17,dev_23|
|应急推杆|0/0/—|0/0/—|
|防误操作|5/3/dev_01,dev_16,dev_23|47/32/dev_01,dev_05,dev_06,dev_07,dev_08,dev_09,dev_10,dev_11,dev_12,dev_13,dev_16,dev_17,dev_23|
|固定支撑|2/2/dev_01,dev_11|5/5/dev_07,dev_10,dev_11,dev_12|
|推杆|0/0/—|0/0/—|
|防火间距|0/0/—|0/0/—|
|10米|0/0/—|0/0/—|
|10m|0/0/—|0/0/—|
|应急释放机构|0/0/—|0/0/—|
|不能仅凭照片|2/2/dev_07,dev_16|10/10/dev_07,dev_08,dev_09,dev_10,dev_12,dev_13,dev_16|
|若|30/27/dev_01,dev_05,dev_06,dev_07,dev_08,dev_09,dev_10,dev_11,dev_12,dev_13,dev_16,dev_17,dev_23|166/115/dev_01,dev_05,dev_06,dev_07,dev_08,dev_09,dev_10,dev_11,dev_12,dev_13,dev_16,dev_17,dev_23|
|可能|81/46/dev_01,dev_05,dev_06,dev_07,dev_08,dev_09,dev_10,dev_11,dev_12,dev_13,dev_16,dev_17,dev_23|248/138/dev_01,dev_05,dev_06,dev_07,dev_08,dev_09,dev_10,dev_11,dev_12,dev_13,dev_16,dev_17,dev_23|
|画面外|8/8/dev_05,dev_09,dev_10,dev_11,dev_12,dev_13,dev_16|20/20/dev_01,dev_05,dev_06,dev_07,dev_08,dev_10,dev_11,dev_12,dev_13,dev_23|
|待核实|0/0/—|33/33/dev_01,dev_05,dev_06,dev_07,dev_08,dev_09,dev_10,dev_11,dev_13,dev_16,dev_17,dev_23|
|未见人员|0/0/—|17/16/dev_01,dev_05,dev_07,dev_08,dev_11,dev_12,dev_13,dev_16,dev_17,dev_23|
|安全程序|4/4/dev_06,dev_07,dev_17|13/13/dev_01,dev_06,dev_08,dev_09,dev_10,dev_11,dev_12,dev_17|
|功能测试|7/7/dev_01,dev_05,dev_07,dev_08,dev_11,dev_16,dev_23|2/2/dev_07,dev_11|
|擅自拆|4/4/dev_01,dev_07,dev_11,dev_23|18/18/dev_01,dev_07,dev_08,dev_10,dev_11,dev_12,dev_13,dev_16,dev_17,dev_23|

### 只读源码定位（行号由 AST 计算）
|文件|常量或函数|行范围|
|---|---|---|
|demo_server/inference.py|OPEN_CONTEXT|43–48|
|demo_server/inference.py|GUIDED_CONTEXT|49–53|
|demo_server/inference.py|run_demo|239–492|
|ehs_harness/agent.py|OPEN_PROMPT|34–44|
|ehs_harness/agent.py|GUIDED_PROMPT|45–57|
|ehs_harness/inspection_hard_rules.py|FIRE_SPACING_RULE|29–48|
|ehs_harness/inspection_hard_rules.py|LOCAL_MODEL_RULES|52–76|
|ehs_harness/inspection_hard_rules.py|enforce_on_guided_results|193–239|
|ehs_harness/inspection_hard_rules.py|model_rules_for_request|242–254|
|demo_server/responses_adapter.py|FIXED_REASONING_EFFORT|13–13|
|demo_server/responses_adapter.py|post_responses|146–194|
|demo_server/providers.py|default_provider|103–135|
|eval/run_eval.py|infer_one|141–222|

因果线索：demo_server/inference.py 的 OPEN_CONTEXT 与 GUIDED_CONTEXT 无条件拼接到全部对应视觉请求（run_demo 中 Open 与每个 Guided batch）；前者含 emergency release / anti-misoperation / protective mechanism，后者重复同一概念。ehs_harness/agent.py 的 OPEN_PROMPT/GUIDED_PROMPT 本身强调门、横杆、通道空间关系。固定支撑等中文表述可能是模型对该上下文的展开，并非精确中文常量。LOCAL_MODEL_RULES 与 model_rules_for_request 在 Guided 中全局注入防火间距规则；若日志无命中，则只证明没有观察到该词泄漏，不能证明其完全无影响。未经消融不得断言因果。

## 4. 切片级初筛
|切片|样本|Open|Guided|异常|证据不足|未入镜|异常主题重叠|高文本重叠|
|---|---:|---:|---:|---:|---:|---:|---:|---:|
|dev_observable_hazard|9|34|93|39|47|7|35|0|
|dev_abstention|4|12|46|5|37|4|4|0|

本报告不把候选体量、主题重合或状态直接转换为准确率。请在私有精简专家表复核目标可观察性、命中、真正新增、重复和误报。
