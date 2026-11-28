# 运行、备份与恢复

## 两种独立环境

- compose.yaml：原生开发用 PostgreSQL，项目名live-clipper-dev，默认端口15435。
- compose.release.yaml：独立部署的web、API、worker、迁移与PostgreSQL，项目名live-clipper-release，默认web18085、数据库15436。使用 .local/release.env，不复用其他项目卷。

本地HTTP只用于开发/验收。生产模式需HTTPS并设置APP_ENV=production、COOKIE_SECURE=true、正确的CORS_ORIGINS。静态资源和API同源，保留COOP/COEP和媒体Range。

## Docker

在仓库根目录执行：

~~~powershell
python backend/scripts/configure_release.py
docker compose --env-file .local/release.env -f compose.release.yaml up --build -d
docker compose --env-file .local/release.env -f compose.release.yaml ps
~~~

配置重复执行不会更换密码；迁移/初始化重复执行保留已有账号。API和worker共享私有媒体卷。运行日志：

~~~powershell
docker compose --env-file .local/release.env -f compose.release.yaml logs --tail 80 api worker
~~~

云开关默认false，内部预留默认0。云请求发送后结果不确定时，任务保留待核对状态及已发送占用；不会自动重新请求。失败任务的“恢复已保存检查点”仅接受已有完整响应或零调用任务。供应商侧已产生的费用不能通过取消撤销。

未知调用可在任务抽屉点击“核对未知调用”。先在供应商控制台核对请求与账单，再选择未扣费或已扣费但无结果，填写依据并明确确认。记录归属当前账号、不可改判，重复提交不会再次结算；已扣费转为内部已耗，未扣费释放预留。此操作不会重发请求；后续生成需要新检查记录与新确认。

小样范围定义为原片≤90秒且单任务≤2次新增请求，超过范围须设置CLOUD_BULK_ENABLED=true。检查页、提交和实际派发使用同一边界。模型配置改变后，未发出的调用停止并要求重新确认；已保存响应仍可离线复用。

## 原生开发

使用Python3.12、uv、Node24.22.3、FFmpeg/ffprobe。首次执行 backend/scripts/configure_local.py 创建根目录.env，并填写工具路径。然后在根目录用 compose.yaml 启动本项目数据库。

~~~powershell
cd backend
uv sync --locked
uv run python -m scripts.configure_local
cd ..
docker compose --env-file .env up -d db
docker compose --env-file .env exec -T db createdb -U clipper live_clipper_test
cd backend
uv run python -m scripts.bootstrap
uv run uvicorn app.main:app --host 127.0.0.1 --port 18004
~~~

测试库只在首次创建；已存在时保留。在另外两个终端分别执行worker和前端：

~~~powershell
cd backend
uv run python -m scripts.run_worker
~~~

~~~powershell
cd frontend
npm ci
npm run dev
~~~

本机文件刷新后需要文件权限或重新选择原文件，按内容哈希重新绑定。未完成的上传记录可在原场次点击“继续上传原片”；本机音频未准备完整时选择原文件或点击“继续准备音频”，复用已有场次与确认的分块。浏览器不能直接播放的编码可生成有界兼容预览。原片不放入IndexedDB；浏览器关闭前应保存切片版本。

## 私有备份

先暂停本项目API/worker写入，保持数据库运行，使用新的目录复制媒体；每次备份使用独立的新目录。以下目录名是示例，应换成当前批次。

~~~powershell
docker compose --env-file .local/release.env -f compose.release.yaml stop api worker
mkdir .local/backup-media-20261128
docker cp live-clipper-release-api-1:/data/media/. .local/backup-media-20261128
cd backend
uv run python -m scripts.backup --container live-clipper-release-db-1 --output ../.local/backups/20261128 --media-root ../.local/backup-media-20261128
cd ..
docker compose --env-file .local/release.env -f compose.release.yaml start api worker
~~~

备份包含用户、会话、供应商检查点与私有媒体，保存在Git忽略的.local。媒体目录必须存在且可读，缺失时在数据库导出前拒绝。snapshot.json明确记录媒体目录是否包含及文件数，即使空目录也需要保留；旧的缺少媒体证据的快照需重新生成。snapshot.json记录所有文件的哈希和大小；恢复前拒绝损坏、越界、软链接和未列出的文件。

## 恢复演练

脚本只恢复到新建且以_test结尾的数据库，并要求新的独立媒体目录。目标库已经存在时拒绝覆盖。

~~~powershell
cd backend
uv run python -m scripts.backup --container live-clipper-release-db-1 --output ../.local/backups/20261128 --restore-database clipper_restore_20261128_test --restore-media ../.local/restored-20261128
~~~

然后把独立测试配置指向恢复库与媒体目录，核对账号、任务、内容包哈希及实际视频解码。原业务库和原媒体目录保持可用，恢复演练结果见 release-verification.md。

## 验证与截图

完整测试需要 .env 中的 TEST_DATABASE_URL 明确以_test结尾，不能指向业务库。scripts.run_e2e使用随机测试schema、专用测试账号、关闭的云配置与独立媒体目录，退出时只删除自己的schema。

scripts.verify_case默认只读检查已有真实案例；--execute仅复用固定3个已付费请求的存档，执行本地渲染与审核包核验。没有对应的私有案例时，直接使用examples里的公开包，不初始化新的付费调用。

frontend/scripts/capture_pages.mjs从本机持久案例的实际页面生成8张统一尺寸截图，凭据从本机.env读取，不打印到日志；它不会调用文本或语音模型。
