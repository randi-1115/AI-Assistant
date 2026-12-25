# 本机试用部署（方案 A）

结构：

```text
Internet -> Cloudflare 快速隧道 (HTTPS)
          -> Caddy 127.0.0.1:8080 (basic auth)
               -> /api/*, /health  -> uvicorn 127.0.0.1:8000
               -> 其他             -> frontend/dist
uvicorn -> MySQL 库 ai_assistant_trial（与开发库隔离）
        -> 上传目录 deploy/data/uploads（与开发上传目录隔离）
```

特点：0 元、不用域名/公网 IP/开端口；代价是你的电脑必须开机联网，且每次重启隧道 URL 会变。

## 一次性准备

```bash
# 1. 构建前端
cd frontend && npm run build && cd ..

# 2. 生成访问密码和 deploy/Caddyfile（会打印用户名/密码）
backend/.venv/Scripts/python.exe deploy/setup_access.py

# 3. 确认 backend/.env 里 DATABASE_URL 可用、LLM_API_KEY/LLM_MODEL 已配置
#    试用进程会强制使用 ai_assistant_trial 库，不会碰你的开发数据。
```

## 启动 / 停止

在 Git Bash 中：

```bash
bash deploy/start_trial.sh    # 启动后端 + Caddy + 隧道，打印公网 URL
bash deploy/stop_trial.sh     # 停止三者，MySQL 服务保留
```

日志：

- `deploy/logs/backend.log`
- `deploy/logs/caddy.log`
- `deploy/logs/cloudflared.log`（公网 URL 也在这里）
- `deploy/logs/caddy-access.log`

访问凭据：`deploy/ACCESS.txt`（已 gitignore）。

## 试用期的安全边界

- **所有人共用一个账号**：会话列表、记忆、附件是共享的。只发给信任的人。
- 试用数据在独立库 `ai_assistant_trial`，上传文件在 `deploy/data/uploads`，不会看到或覆盖开发库/开发上传目录里的内容。
- 启动脚本强制 `MCP_ENABLED=false`、`MEMORY_EXTRACTION_ENABLED=false`、`DEBUG=false`，避免额外模型调用和调试信息。
- 没有内置限流。DeepSeek/Tavily 都按量计费；建议用低余额的独立 key，发现异常先 `bash deploy/stop_trial.sh`。
- Cloudflare 快速隧道仅用于临时试用，不保证 SLA；URL 每次重启都会变。创建时偶尔返回 429，`start_trial.sh` 会自动重试 3 次。
- Caddy 只监听 `127.0.0.1:8080`，局域网内其他设备也访问不到；公网入口只有 Cloudflare 隧道。

## 常见操作

```bash
# 换密码（会重写 Caddyfile；需要重启 Caddy）
backend/.venv/Scripts/python.exe deploy/setup_access.py
bash deploy/stop_trial.sh && bash deploy/start_trial.sh

# 清空试用数据（停后端后执行）
mysql -uroot -p -e "DROP DATABASE IF EXISTS ai_assistant_trial;"
rm -rf deploy/data/uploads
# 下次 start_trial.sh 会自动重建库并跑迁移；上传目录也会自动重建

# 本机检查（绕过隧道）
curl -u trial:<密码> http://127.0.0.1:8080/health
```

## 电脑不睡眠

Windows 设置 → 电源 → 屏幕和睡眠 → 接通电源时“使设备进入睡眠状态”设为“从不”。
否则电脑一睡，公网链接就断。
