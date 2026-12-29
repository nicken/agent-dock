# 开发、测试与发布

[返回首页](../README.md) · [版本记录](../CHANGELOG.md)

## Git 与文档管理

- main 保持可构建，功能用 feat/主题，修复用 fix/主题。提交按 feat、fix、test、docs、build 分组。合并前审阅测试结果与配置影响。
- 接入、界面或打包变更与对应文档同一次合并。README 只保留用户入口和能力表。安装步骤归 setup，状态与隐私归 architecture，验收归 roadmap。版本变化写入 CHANGELOG。
- 版本取自 VERSION。预发布示例为 2.0.0-beta.11。更新 Info.plist 的三段数值版号并递增构建号。通过验收后建立同名带 v 前缀的附注标签，不复用标签。
- 开发、测试和发布统一使用 [nicken/agent-dock](https://github.com/nicken/agent-dock)。不提交 dist、构建缓存、个人配置、真实会话、证书或令牌。项目代码采用 MIT。随包的第三方运行时按其自身许可分发。

## 测试

根目录执行 `bash verify.sh`。依赖 Python 3.13 和 Node.js 22 或更新版本。macOS 还需要 Xcode Command Line Tools，额外执行原有的 Python 测试与浮窗与设置页的 Swift 测试。可运行 `python3 -IB monitor.py --check` 作只读诊断。涉及会话的测试只使用合成数据和临时配置。

在有桌面的 Mac 上运行 `TEST_SPACES=1 bash verify.sh`，额外检查细线、悬停、移开、单击、菜单和模拟提醒是否使用同一个可见窗口。再切换实际桌面，按路线图复查。该测试不会切换系统桌面。

## 首页预览

在 Mac 上用合成会话重新渲染预览。图中标题和项目名均为示例。配色由 Theme.swift 与 palette.py 维护，浅底深字，待处理为橙色，进行中为蓝色，完成为青绿色，错误为红色。所有状态同时显示文字。

```sh
mkdir -p build
swiftc -swift-version 5 tests/Preview.swift Panel.swift Theme.swift Dock.swift Navigate.swift -o build/preview
build/preview
```

## macOS

在 Apple Silicon Mac 运行以下命令。Mac 构建通过 npm exec 调用 @vscode/vsce 3.9.2 打包 companion，也可设置 VSCE_BIN 指向本机的 vsce 可执行文件。同步更新 VERSION 与 companion/package.json。单个 VSIX 放入应用资源，启动器和监测器共用冻结运行时。解压测试按清单验证三份扩展脚本、启动器、重复启用和卸载。请勿在正在运行的应用目录里重建。

```sh
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements-build.txt
bash verify.sh
bash build.sh
python3 -B tests/smoke_package.py
python3 -B tests/audit_package.py
```

## Windows x64 和 Ubuntu x64

可在 Mac 或 Linux 使用 uv 获取指定版本的独立运行时，再把运行时、源码、启动器和文档打包。无需在构建机执行异构二进制。输出在 dist。仅打单端时给 package.py 追加 windows 或 ubuntu。两个平台都需要到目标系统验证。

```sh
uv python install --install-dir build/runtimes --no-bin cpython-3.13.18-windows-x86_64-none cpython-3.13.18-linux-x86_64-gnu
python3 -B package.py build/runtimes
(cd dist && shasum -a 256 -c SHA256SUMS)
```

Ubuntu 包会将 Python 构建目录替换成运行时前缀。执行 `python3 -B tests/audit_package.py` 检查本版所有压缩包，可追加需要排除的字符串作为参数。若同时打三端，先运行 Mac 构建，再运行 package.py 汇总当版校验清单。运行时来自 [uv 管理的 Python](https://docs.astral.sh/uv/guides/install-python/)，保留所带许可证。macOS 核心由 [PyInstaller](https://pyinstaller.org/en/stable/usage.html) 构建。正式分发前核对每个平台的第三方许可与清单。

## 单仓开发与发布

从 `main` 建立开发分支，完成测试和审阅后将改动合入同一仓库的 `main`。直接在通过验证的提交上打标签，无需导出源码、同步另一个目录或重复提交。公开历史从 Beta 5 开始，早期开发历史单独离线保存。不要导入旧仓库的分支和同名标签。

维护者发布前核对 `git remote get-url origin`、`git status -sb`、`git var GIT_AUTHOR_IDENT` 和 `git var GIT_COMMITTER_IDENT`。维护者本地仓库沿用项目身份 `Agent Dock Contributors <contributors@agentdock.invalid>`，无需修改全局 Git 配置。推送前检查所有待推送提交中的身份、路径和敏感数据。

变更应用标识时须考虑用户偏好迁移和 macOS 的自动化权限。旧扩展 ID、旧缓存名和旧应用标识只用于兼容和卸载，不用于新安装的身份。

## 构建触发条件

分支推送和 PR 的变更如果全部是 `.md` 文件或位于根目录的 `docs/` 下，[三端工作流](../.github/workflows/build.yml)会跳过本次运行。例如，只改 `README.md` 和 `docs/preview.png` 会跳过，同时改动 `main.swift`、`VERSION` 或工作流配置中的任一文件就会构建。

推送匹配 `v*-beta.*` 的标签时，优先复用 `main` 上同一提交的三端安装包。只改文档的提交如果没有对应构建，打标签时仍会构建三端，不会借用上一个提交的安装包。需要单独验证文档打包时，可在 GitHub Actions 手动运行该工作流。手动运行会构建三端安装包，不会发布版本。

## 发布门槛

1. 从干净检出构建，运行单测、归档解压及启用撤销测试。在各目标系统运行 `python -B tests/smoke_package.py`，Ubuntu 无显示时用 `xvfb-run -a python3 -B tests/smoke_package.py`。测试仅使用隔离配置。GitHub Actions 分三端构建并验证包内容。分支推送只做检查和归档，预发布标签另触发下述步骤。
2. 实机逐项检查启动、中文字体、折叠拖动、两个项目同时运行、审批、完成单次弹出、复制或跳转、关闭和重启。回滚后复查原有配置。记录操作系统、客户端版本、失败项和已知限制。
3. 检查包内无私有路径、会话或密钥，签名、公证和许可审查完成后再生成最终散列。先核对 `git status --short` 和 `git diff --check`，再建立标签。内部测试通过不代表正式发行。


## GitHub 自动预发布

1. 推送已审核的 `main` 至 `origin`，记录发布提交的完整 SHA。若分支构建已触发，检查该提交的三端 desktop 和 stage 作业。stage 只收录三个白名单安装包，核对各自的 SHA-256，生成一份清单。
2. 确认准许对外发布后，核对目标提交中的 VERSION，在该提交上创建一个带 v 前缀的附注标签，例如 `v2.0.0-beta.11`。仅推送本次标签，不使用 `--tags`。只读作业 `reuse` 核对标签格式、版本和提交是否属于 `main` 历史，只查找本仓库 `build.yml` 由 `main` 推送触发且完整 SHA 一致的运行。
   - 构建成功且 `verified-downloads` 有效时，核对来源、归档摘要、三个安装包的文件名和 SHA-256。通过后跳过 `desktop` 和 `stage`，在 `reuse` 日志中可查到来源运行编号和产物编号。
   - 首次查不到运行时等 10 秒再查。若仍未找到、构建已失败或取消、产物已过期或被删除，则执行三端构建和 `stage` 校验。
   - 若构建正在排队或执行，每 30 秒检查一次，最多等待 45 分钟。超时或查询出错时停止，可在排查后重试标签工作流。来源或校验不符时同样停止发布。
3. 仅 `prerelease` 作业有 contents 写权限。它再次验证 SHA256SUMS，使用 [GitHub CLI](https://cli.github.com/manual/gh_release_create) 按已有标签建立预发布并上传三个安装包和 SHA256SUMS。失败时检查工作流日志及是否存在草稿，禁止移动已发标签或覆盖现有资产。版本内容有变动时递增版本。
4. 下载发布资产后，在下载目录使用 `shasum -a 256 -c SHA256SUMS` 或 `sha256sum -c SHA256SUMS`。Windows 可用 `Get-FileHash -Algorithm SHA256` 对照目标文件。CI 与本地独立构建，请各自使用配套清单。
