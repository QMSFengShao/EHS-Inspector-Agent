# EHS Inspector Agent v0.4 — API 优先与 VPS 部署

## 设计决策

**本项目不附带或自动下载视觉模型权重。** 你的 VPS 只运行 FastAPI 页面、验证图片、调用远程兼容模型 API。服务器无需 GPU。

两个模型来源：

1. **演示站默认 API**：由运营者在服务器 `.env` 设置 `EHS_VISION_BASE_URL`、`EHS_VISION_MODEL`、`EHS_VISION_API_KEY`、`EHS_ALLOW_REMOTE=1`。网页看不到真实密钥。
2. **参观者自带 API / BYOK**：访客在网页选择服务商并填写视觉模型名、API Key。密钥经本站后端透传给所选服务商，项目不写入数据库、日志或导出文件；浏览器在请求结束后自动清空输入。该密钥仍经过演示服务器和网络，运营者理论上能接触它，不应把它描述为端到端不可见。

内建预选供应商：阿里云百炼北京、百炼新加坡、SiliconFlow、OpenRouter、OpenAI。均要求兼容 OpenAI `/chat/completions` 的 `image_url`。其他厂商可由**管理员**在 `EHS_BYOK_EXTRA_PROVIDERS_JSON` 添加 *精确 HTTPS Base URL*；访客不能输入任意网址，以降低 SSRF 风险。

**模型 ID 不锁死。** 例如 `qwen3.7-plus` 只是示例，具体以厂商控制台开放的模型为准；如果某模型不支持视觉、JSON 或同步响应，接口会报错，不能保证兼容所有第三方 API。

## Debian 12 VPS + Docker Compose + Caddy HTTPS

前提：拥有可解析到 VPS 的独立域名，服务器已安装 Docker Engine、Compose v2；域名 A/AAAA 记录生效，安全组开放 80/443；具备合法授权的视觉 API Key。若服务器没有 Docker/Caddy，不应假装已经部署。

```bash
unzip EHS_Inspector_Agent_v0.4_API_First.zip
cd EHS_Inspector_Agent_v0.4_API_First
cp .env.example .env
chmod 600 .env
# 用编辑器修改：EHS_DEMO_DOMAIN、EHS_DEMO_ACCESS_CODE、EHS_VISION_API_KEY 等
docker compose up -d --build
docker compose ps
```

访问 `https://<你的域名>`。Caddy 自动申请/续期证书（DNS 和入站端口必须正确）。如已有 Nginx/Caddy，请勿直接抢占 80/443，可只启动应用容器并在现有代理上新增一个 vhost。

**安全注意：** 强口令和 HTTPS 缺一不可；不应公开 `.env`，不可使用正式客户照片做公开示例。服务端只提供最低限度的进程内每日请求上限和单任务并发锁，重启会重置计数，**不是防刷、计费限额或成熟的身份认证**；正式公网运营还需网关级请求限速、完整访问控制、资金配额、监控、日志脱敏和隐私声明。

### 轻量 VPS 不安装 Docker 时

支持 Python 3.11+：

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements-demo.txt
cp .env.example .env && chmod 600 .env
# 只监听回环，交给现有 HTTPS 反向代理
python run_demo.py --host 127.0.0.1 --port 8765
```

不应把 `8765` 直接映射公网，因为该网页目前是原型级访问控制。双通道分析可能调用上游 3～7 次或更多，按厂商实际计费；展示前请设置预算和限额。1～2 GB VPS 只承担 API 转发时可能足够，但需要实测流量与并发。

## 联接独立 12GB GPU 主机

将视觉模型部署在独立 GPU 节点，使用 vLLM、SGLang 等支持 OpenAI 兼容图像接口的服务栈。把 GPU 服务通过带认证的 HTTPS 域名或可信内网隧道暴露给 **演示站后端**，随后在站点 `.env` 中设置对应 API Base URL、模型 ID 与密钥。

不要直接把无认证的 GPU 推理端口公开到互联网。12GB VRAM 是否足够取决于模型规模、量化形式、图像分辨率和上下文长度；不能凭 GPU 型号承诺能稳定运行任何给定的模型。

## 工程边界

- `/api/status` 只确认配置存在，**不会在无授权情况下替你扣费探测模型**；仅首次点击分析后才能核实真实上游可用性。
- 分析前会重编码图片、剥离 EXIF，照片只用于该次推理，不存入项目数据库；但 HTTP 上传/第三方服务可能存在临时缓冲和服务商留存。
- 参观者提交的模型 API Key 和图片会经过本 VPS 后端；请在页面告知这一事实。
- 仍未实现法规 RAG、自动法律结论、生产级身份认证，以及正式报告的网页回填。
