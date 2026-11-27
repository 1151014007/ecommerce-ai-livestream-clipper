# 本机环境配置

配置文件是项目根目录 `.env`，以 `.env.example` 为模板；不会进入 Git。已有账号与密钥可直接复用，无须另买资源包。

| 配置项 | 填写内容 |
|---|---|
| `DATABASE_URL` | 本项目独立 PostgreSQL 连接地址，数据库 `live_clipper` |
| `TEST_DATABASE_URL` | 单独的 `live_clipper_test`；测试只创建和删除随机测试 schema |
| `SESSION_SECRET` | 本项目独立生成的至少32字符随机值 |
| `BOOTSTRAP_ADMIN_USERNAME` / `BOOTSTRAP_ADMIN_PASSWORD` | 首次创建的本机登录账号；已创建后不会覆盖密码 |
| `DASHSCOPE_API_KEY` | 沿用素材/内容项目已经验证的阿里 Token Plan 密钥 |
| `ALIYUN_API_PROFILE` | 保持 `token_plan` |
| `DASHSCOPE_BASE_URL` | `https://token-plan.cn-beijing.maas.aliyuncs.com/compatible-mode/v1` |
| `DASHSCOPE_NATIVE_BASE_URL` | `https://token-plan.cn-beijing.maas.aliyuncs.com` |
| `ANSWER_MODEL` | 保持原配置 `qwen3.7-plus` |
| `ASR_MODEL` | 保持原配置 `qwen-audio-3.0-asr-flash` |
| `FFMPEG_BIN` / `FFPROBE_BIN` | 本机 FFmpeg 与 ffprobe 的可执行文件完整路径；Docker 使用镜像内路径 |
| `CHINESE_FONT_PATH` | 合法可用的中文字体文件路径，供字幕和封面使用 |
| `MEDIA_ROOT` | 本项目私有媒体目录，默认 `.local/media` |

`CLOUD_ENABLED=false`、`CLOUD_BULK_ENABLED=false`、额度为0是克隆后的默认设置。云调用必须先检查请求数并确认任务。

`CLOUD_DAILY_LIMIT_CREDITS` 是 UTC 日的内部额度。`CLOUD_MAX_RESERVED_CREDITS_PER_RUN` 限制单次任务，`CLOUD_CREDIT_RESERVE_PER_CALL` 是每次请求的人工预留。它们不是人民币价格或供应商账单封顶。成功响应消耗内部预留；结果未知时保留相应占用并停止自动重发；未发送部分会释放。

## 可选配置

TOS 沿用已有火山引擎账号：`TOS_ACCESS_KEY`、`TOS_SECRET_KEY`、`TOS_ENDPOINT`、`TOS_REGION`、`TOS_BUCKET`。前缀固定为本项目 `livestream-clipper/development/`。首版小音频优先走 Base64 请求，不依赖 TOS；不启用公开读桶。只有协议确实需要临时文件 URL 时才上传，并只清理本次创建的对象。

此项目首版使用 PostgreSQL 文本检索，不需要再次配置硅基流动 BGE-M3。

素材中心目前没有完整的入库接口，`DELIVERY_ENABLED=false`。标准交付包可独立下载，不将它标成已入库。

## 有限实测

在 `backend` 目录运行 `uv run python -m scripts.verify_cloud_case --video <录像路径>` 默认只检查，不发起模型请求。

添加 `--execute` 才执行已授权的首个案例：视频最多90秒，固定两次 ASR 和一次文本槽位。`--chunk 0`、`--chunk 1` 共用 `.local/cloud-case/case.json` 和数据库幂等记录，重复运行会读取原任务，不重新付费生成。不要删除阶段记录来重试未知结果。脚本只处理自身任务，临时开关只在该进程生效，不修改 `.env`。

适配依据：[阿里 Qwen-Audio-ASR HTTP 协议](https://help.aliyun.com/en/model-studio/qwen-audio-asr-http-api)。协议说明支持音频 data URI、MP3/WAV 与毫秒词/句时间戳；专属账号的实际能力以 `docs/evidence/` 中的真实响应核验为准，契约测试不代替实测。
