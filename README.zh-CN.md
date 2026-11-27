# EHS Inspector Agent｜工业安全智能检查助手

[English README](README.md) · [架构说明](docs/ARCHITECTURE.md) · [公开源码范围](docs/PUBLIC_SOURCE_SCOPE.md)

面向工业安全检查的 AI 应用原型。最初的目标是通过照片识别危险源；
由于开放式视觉分析可能遗漏必查项目，进一步采用场景识别、开放式候选、
专业清单引导、法规检索和人工复核的工作流。专业判断仍由人员负责。

本仓库发布真实 v0.5.1 r20 工程的脱敏源码，而非重写的演示壳。

## 核心实现

- [多阶段视觉分析](demo_server/inference.py) 与 [CLI Agent](ehs_harness/agent.py)
- [专业检查清单](ehs_harness/checklist.py)、[确定性硬规则](ehs_harness/inspection_hard_rules.py)
- [引用约束与断言过滤](demo_server/rag_citations.py)、[法规条文检索](demo_server/legal_corpus.py)
- [防火间距预核算](demo_server/engineering_precheck.py)、[设备筛查](demo_server/equipment_screen.py)
- [DOCX 表格、图片、审核回填](ehs_harness/core.py)；[Web 本地存储与导出](demo_server/static/app.js)
- [合成文书回填测试](tests/test_harness.py)、[输出约束回归](tests/test_audit_repair_r20.py)

## 运行

使用新的 Python 3.13 虚拟环境。安装依赖后，无 API Key 即可执行测试。

```sh
python -m pip install -r requirements-test.txt
python -m pytest -q
python run_demo.py --host 127.0.0.1 --port 8765
```

网页访问 http://127.0.0.1:8765；实时模型分析需要自行配置并授权。
CLI 文书流程通过 `python -m ehs_harness --help` 查看。
测试使用合成夹具及模拟响应，不依赖外部模型，并限制外部网络连接。

我负责项目发起、专业业务构想、工作流及验收要求，组织 AI 编程代理实现、
测试及架构审计。源码中仍包含真实的设计演进与待完善点。
当前复杂表格定位、人工审核与证据版本绑定仍需修复，测试通过不代表真实现场
风险识别准确率或自动合规能力。

私有企业资料、密钥、运行记录及本地法规数据库均不发布。
本次源码公开用于工程审阅，不另行授予开源许可证。

**作者：** 赵凌峰（Lingfeng Zhao）
