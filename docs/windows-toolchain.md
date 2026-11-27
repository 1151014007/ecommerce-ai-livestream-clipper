# Windows 验证环境

固定 Node 24.22.3，版本号保存在根目录 `.node-version`。当前机器的全局 Node 24.15.0 在同一个 Playwright worker 连续运行真实媒体编码及快速复制两条用例时，两次在第二条用例启动前以 `3221226505` 退出；两条用例单独执行可通过。项目私有的 Node 24.22.3 已完整通过两条连续用例，全局 Node 与其他项目未改动。

[Node 上游曾记录相同 Windows 退出码的 libuv 问题](https://github.com/nodejs/node/issues/56645)，它只是排查线索；本项目的证据是本机两个运行时的实际对照，不把相同退出码直接当作同一个底层原因。

私有运行时来自 `https://nodejs.org/dist/v24.22.3/node-v24.22.3-win-x64.zip`，已与同目录官方 `SHASUMS256.txt` 核对。归档 SHA-256：`e612af99f626ab415ea225af6bce5c971feb448cb5cae250bb1c3fa50c5f7d9f`。下载与解压文件位于忽略的 `.local/tools/`，不会作为应用源码推送。
