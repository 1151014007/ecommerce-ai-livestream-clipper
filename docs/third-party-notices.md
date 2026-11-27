# 第三方组件与素材

依赖版本由frontend/package-lock.json、backend/uv.lock及backend/requirements.lock固定。

- React / React DOM / React Router：MIT，许可文本位于frontend/public/licenses。
- Lucide图标：保留上游许可文本Lucide.txt。
- fflate：MIT，保留fflate-MIT.txt。
- @ffmpeg/ffmpeg、@ffmpeg/util：MIT包装接口；[官方许可说明](https://ffmpegwasm.netlify.app/docs/faq/#what-is-the-license-of-ffmpegwasm)。
- @ffmpeg/core0.12.10：官方未修改的单线程WASM内核，npm声明GPL-2.0-or-later，GNU GPLv2文本位于frontend/public/licenses/GPL-2.0.txt。由锁文件在构建时下载，已构建WASM不提交到Git。对应的[源项目和构建脚本](https://github.com/ffmpegwasm/ffmpeg.wasm)、[底层库与版本](https://ffmpegwasm.netlify.app/docs/overview/#libraries)由上游提供；FFmpeg及所链接库分别保留其许可证。
- Noto Sans CJK SC Regular：未修改的OFL1.1字体，字体和许可见frontend/public/fonts；文件大小与SHA见font-attribution.md。
- 原生FFmpeg：通过系统包管理器安装，构建版本与依赖许可保留在运行镜像中。
- 真实案例视频：Devidutta sahoo / Wikimedia Commons，CC BY3.0，修改与署名见media-attribution.md和examples/README.md。

页面可从设置中的“第三方许可”查看分发的许可文本。仓库原创实现的权利归其权利人，第三方文件遵循各自许可。
