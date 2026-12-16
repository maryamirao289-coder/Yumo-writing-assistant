# 羽墨 · 写作助手 2.0.1

Windows 和 Android 本地写作工具。无需登录即可整理作品、写作和导出。使用 AI 时需自行配置兼容 OpenAI Chat Completions 的服务。

[下载 Windows x64 版](https://github.com/maryamirao289-coder/Yumo-writing-assistant/releases/download/v2.0.1/Yumo-2.0.1-Windows-x64.exe) · [发布记录](https://github.com/maryamirao289-coder/Yumo-writing-assistant/releases) · [取回 1.3.0](https://github.com/maryamirao289-coder/Yumo-writing-assistant/tree/v1.3.0)

![作品书架，使用演示数据](docs/home-ui.png)

## Android 手机

[下载签名 APK](https://github.com/maryamirao289-coder/Yumo-writing-assistant/releases/download/v2.0.1/Yumo-2.0.1-Android.apk) · [2.0.1 对比审计与测试](docs/audit-2.0.1.md)

Android 8.0 及以上，需要较新的 Android System WebView。安装后可离线写作，AI 服务需 HTTPS。手机支持书架、卷章、征文、技术文档、批注、版本、AI 审阅、Markdown、TXT 和 JSON。Word、PDF、完整 SQLite 备份请使用 Windows 版。卸载前请导出书房。

跨设备时，在作品内选择 **导出 → 作品备份 JSON**，把文件传到另一台设备，在书架选择 **导入**。导入会创建独立副本。请以最后编辑的副本为准，密钥、历史版本与每日统计不随作品转移。手机的导出书房功能包含作品与灵感。手机与电脑需分别填写密钥。

安卓构建使用 PowerShell 7、JDK 21、Android SDK Platform 35 与 Build Tools 36.0.0，先完成下方 Python 和 npm 依赖安装。设置 `JAVA_HOME`、`ANDROID_HOME`、`YUMO_KEYSTORE`（自己的 PKCS12 文件）和 `YUMO_PASSWORD` 后运行 `.\android\build.ps1`。发布签名私钥不入库。不同签名无法直接覆盖安装。

## Windows 第一次使用

运行 EXE 即可，电脑需要 Microsoft Edge WebView2 Runtime。建议先关闭旧版并备份 `%USERPROFILE%\Documents\羽墨作品` 文件夹。

第一次启动时，若同目录下已有 `yumo.db` 且没有 `yumo2.db`，程序会复制旧库、校验完整性，再使用独立的 `yumo2.db`。之后两个版本分别保存，不自动同步。请核对旧稿的样式和图片引用，旧图片占位文字可能需要重新插图。

书架左下角可备份整个书房。数据库含私人稿件和加密配置，请妥善保管。恢复时先退出程序，另存当前数据目录，再将备份放回原目录并命名为 `yumo2.db`，不要混用不同备份的日志文件。

## 从构思到交稿

- 在书架按标题、简介或类型搜索作品，可收藏、归档、切换卡片与实体书架。灵感箱用于随手记录想法。
- **常规写作**支持分卷分章、资料、批注、版本回溯和全文查找。小窗可收起侧栏，专注时可使用计时器。
- **征文模式**记录主题、字数、材料、关键词和限制。AI 初稿另存为新章节，生成后检查字数和用词。事实和征文规则仍需人工核对。
- **技术文档**提供 Markdown 编辑、模板与预览。可导出当前章节为 Markdown，或将作品导出为 TXT、DOCX、PDF 和 JSON。保留 Markdown 源文时请优先使用 .md。
- **AI 设置**填写地址、模型与密钥，可以先测试当前填写的配置，再保存并启用。密钥由 Windows DPAPI 或 Android Keystore 加密，在其他账户或电脑上可能需重新输入。变更地址也需要重新填写密钥。仅使用可信服务，优先使用 HTTPS。
- **AI 助手**可处理选区或章节，按需附带资料、作品规则和要求。发送前请检查范围。可以逐项采纳修改或另存章节。取消生成会忽略迟到的响应，服务商可能仍会处理和计费。

![写作界面演示](docs/desk-ui.png)

[实体书架预览](docs/wood-ui.png) · [小窗预览](docs/mini-ui.png)

## 源码与构建

使用 Windows x64、Python 3.11、Node.js 24 与 PowerShell。建议在已激活的虚拟环境中运行。

```powershell
python -m pip install -r requirements.txt
npm.cmd ci
npm.cmd run build
python -m unittest -v
python main.py
.\build_exe.ps1
```

构建产物位于 `release`。前端打包到本地，运行时无需 Node.js。`main.py` 管理窗口与首次迁移，`bridge.py` 处理界面请求，`storage.py` 管理 SQLite，`services.py`、`contest.py` 和 `exporters.py` 负责模型调用、征文校验与导出。`ui/` 包含编辑器、配置、审阅和样式。

`main` 跟进 2.x，`legacy/1.x` 保留旧版本线。固定版本按标签拉取，后续修复另发新标签。旧版文档见 [历史资料](docs/legacy)。

```powershell
git clone -b v2.0.1 https://github.com/maryamirao289-coder/Yumo-writing-assistant.git Yumo-2
git clone -b v1.3.0 https://github.com/maryamirao289-coder/Yumo-writing-assistant.git Yumo-1
```
