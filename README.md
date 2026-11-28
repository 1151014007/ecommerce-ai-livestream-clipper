# Ecommerce AI Livestream Clipper · Clip Studio

[![Verify Clip Studio](https://github.com/1151014007/ecommerce-ai-livestream-clipper/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/1151014007/ecommerce-ai-livestream-clipper/actions/workflows/ci.yml)

面向电商运营的直播录像切片工作台。从原话定位、SKU确认和片段复核，到字幕、画幅、真实帧封面与可追溯内容包，保留每一步的依据和版本。

![真实商品讲解工作台](docs/screenshots/03-workspace.png)

## 运营怎么用

1. 导入已经取得使用权的直播回放或商品讲解。本机模式保留原视频，只上传有界音频块；也可分块上传私有原片。
2. 转写后搜索原话、点击时间定位，校对字幕，再确认本场 SKU 与讲解台词。无声视频可以直接手动选段。
3. 查看带原话引用的片段建议，保留、修正或驳回；也可直接从所选台词创建切片。
4. 调整起止时间、3:4 / 9:16 / 1:1画幅、手动裁切和字幕，选择真实视频帧作为封面，保存为新版本。
5. 本机编码或服务器渲染后，核对使用权、商品、画面和文案，确认具体版本，下载带哈希清单的内容包。

## 实际页面

| 片段与字幕 | 真实帧封面与文案 |
| --- | --- |
| ![切片编辑](docs/screenshots/05-clip-editor.png) | ![封面与文案](docs/screenshots/06-cover-copy.png) |
| 建议解释与复核 | 审核后的内容包 |
| ![候选依据](docs/screenshots/04-candidates.png) | ![内容包核验](docs/screenshots/07-package.png) |

[直播列表](docs/screenshots/01-lives.png) · [导入录像](docs/screenshots/02-import.png) · [任务与复核记录](docs/screenshots/08-task-records.png)

截图来自实际运行的1440×960页面。样例是公开许可的 SJ4000 开箱录像，不以合成静物图或轮播冒充直播实测。

## 可以直接检查的结果

- [真实两条切片内容包](examples/sj4000-reviewed-clips.zip)：3:4与9:16，含 MP4、PNG、SRT、VTT、文案 Markdown、编辑配方与逐文件 SHA-256。
- [真实案例证据](docs/evidence/real-case-release.json)：同一75秒输入，累计2次 ASR + 1次文本请求；后续人工整理、渲染、截图没有增加模型调用。
- [本机与原生结果比较](docs/evidence/native-browser-comparison.json)、[浏览器实际编码](docs/evidence/browser-local-render.json)、[长场景离线边界](docs/evidence/offline-boundaries.json)。

自动建议的原始失败结果与人工修正分别保留。额外 AI 文案组合完成离线契约测试，未为展示逐项重复调用真实模型；[联调状态](docs/integration-status.md)列出完整口径。

## Docker启动

需要 Docker Compose 和 Python。配置脚本只创建本项目独立的私有配置，不覆盖已有文件。

~~~powershell
python backend/scripts/configure_release.py
docker compose --env-file .local/release.env -f compose.release.yaml up --build -d
~~~

打开 [http://localhost:18085](http://localhost:18085)。账号默认为 admin，随机密码在本机 .local/release.env 的 BOOTSTRAP_ADMIN_PASSWORD 字段。API、worker、数据库与媒体卷独立，API和worker使用非root用户。

默认关闭云模型和批量云调用，本机提取、手动编辑、渲染和内容包流程可先使用。需要语音转写、片段分析或 AI 文案时，再填写阿里云配置并设置内部预留额度，页面在执行前单独确认。

## API配置

| 配置 | 用途 | 是否必需 |
| --- | --- | --- |
| DASHSCOPE_API_KEY、两个 DASHSCOPE_BASE_URL / DASHSCOPE_NATIVE_BASE_URL、ANSWER_MODEL、ASR_MODEL | 复用已验证的阿里云 Token Plan 连接；文字和语音转写 | 使用云 AI 时需要 |
| CLOUD_ENABLED、CLOUD_BULK_ENABLED、两个 CLOUD_*_LIMIT / MAX_RESERVED_CREDITS | 云调用开关与内部预留额度 | 默认false / 0 |
| TOS_* | 可选存储适配配置 | 首版未调用，当前使用私有本地存储 |
| MATERIAL_CENTER_*、DELIVERY_ENABLED | 素材中心接收契约 | 当前未配置，无真实自动入库 |

本项目不需要向量模型。所有密钥只进入后端配置；[中文配置模板](.env.example)解释具体字段。内部 Credits 是预留单位，供应商实际账单以其控制台为准。

## 工程能力

- PostgreSQL持久任务、租约与过期写回隔离，SSE重连后恢复后台快照。
- 已发出的未知付费请求进入待核对状态，停止自动重发；可复用已经保存的完整响应。
- 不可变转写与切片版本，商品/使用权变更使旧确认失效；旧任务结果保留为候选。
- FFmpeg.wasm采用WORKERFS与分块读取，浏览器单并发；原生 FFmpeg 完整解码并核验成片。
- 最终审核绑定具体版本、成片哈希及来源；浏览器回执始终为 client_reported，上传成片独立核验后创建新的 server_decoded 记录。
- 单条成片最多60秒/720p/64 MiB；每包最多10段/250 MiB，缺少文件写入接口时下载包限制64 MiB。

本机输入入口限制2 GiB / 6小时，上传入口1 GiB / 30分钟。入口限制不是性能承诺：当前真实小样为75秒；未执行6小时全片云转写或2 GiB实片的全量峰值测试。[能力矩阵](docs/capability-matrix.md)区分支持边界、真实验收和未验证范围。

## 开发与验证

前端 React 19 / TypeScript / Vite，后端 FastAPI / SQLAlchemy / Alembic / PostgreSQL，媒体处理采用 FFmpeg.wasm 与原生 FFmpeg。开发工具链固定为 Node 24.22.3 / Python 3.12。

~~~powershell
cd backend
uv sync --locked
uv run pytest -q
uv run ruff check app tests scripts
uv run python -m scripts.verify_release --offline
cd ../frontend
npm ci
npm test
npm run build
~~~

测试必须使用显式 _test 数据库和隔离schema，付费 HTTP 在测试中被阻断。[运行、备份与恢复](docs/operations.md) · [发布验证](docs/release-verification.md) · [Windows工具链](docs/windows-toolchain.md)。

## 来源与许可

样例原作 SJ4000 unboxing，作者 Devidutta sahoo，来源 [Wikimedia Commons](https://commons.wikimedia.org/wiki/File:SJ4000_unboxing.webm)，采用 [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/)。本项目作了节选、裁切、重编码、字幕与封面整理，不代表品牌背书或真实性鉴定。

[素材署名](docs/media-attribution.md) · [输入及派生文件指纹](docs/media-manifest.json) · [源码来源说明](docs/source-provenance.md) · [第三方组件](docs/third-party-notices.md)。
