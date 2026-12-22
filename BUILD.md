# Deskvia · Windows x64 个人版构建

以 [Osmium 固定版本](https://github.com/OsmiumRemote/Osmium/tree/6cd34d744c05435e2ed60b970f17aa695dfa4513) 为基础。构建脚本从 Git 提取固定版本到 `build/personal`，应用 `windows/` 中的改动，不改写原检出。请在 Windows x64 开发者 PowerShell 中执行。

## 依赖

- Git、Python 3.12+、Windows PowerShell 5.1、.NET 10 SDK、Visual Studio 2026 Build Tools 的 MSVC x64 工具和 Windows 11 SDK。
- 上游使用 FFmpeg 动态库，具体版本以固定提交的脚本和项目文件为准。参考 [上游 CI](https://github.com/OsmiumRemote/Osmium/blob/6cd34d744c05435e2ed60b970f17aa695dfa4513/.github/workflows/Build%20and%20Package.yml)。

## 获取与构建

在 Visual Studio 的 x64 开发者 PowerShell 中执行。首次获取后请保留固定提交，不要自动切换到最新分支。

```powershell
git clone --no-checkout https://github.com/OsmiumRemote/Osmium.git .local/osmium
Set-Location .local/osmium
git checkout --detach 6cd34d744c05435e2ed60b970f17aa695dfa4513
git submodule update --init --recursive
git rev-parse HEAD
dotnet --version
.\scripts\setup-ffmpeg.ps1 -Arch x64
msbuild native\osmium-engine\OsmiumEngine.vcxproj /m:2 /p:Configuration=Release /p:Platform=x64
Set-Location ../..
$serverName = Read-Host '自建服务器域名（只填主机名）'
.\windows\Build.ps1 -ServerName $serverName -NativeRelease .local\osmium\native\bin\x64\Release -FFmpegRoot .local\osmium\native\deps\ffmpeg
```

默认地址在构建时写入客户端，支持在网络设置覆盖。个人版保留上游协议版本 1.4.0.0。运行数据在便携目录下的 `DeskviaData`。打包工具会生成 `artifacts/Deskvia-Personal-win-x64.zip` 和 SHA-256 校验值。再次构建前请另存已有 ZIP 和已解压目录，避免覆盖用户数据。已有完整 NuGet 缓存的机器可设置 `NUGET_PACKAGES` 并加 `-Offline`。

## 安装程序

安装程序把便携 ZIP 嵌入一个 .NET Framework 4.8 小程序。Windows 10/11 自带该运行时，安装时无需管理员权限：

```powershell
$zip = (Resolve-Path artifacts\Deskvia-Personal-win-x64.zip).Path
$ico = (Resolve-Path artifacts\Deskvia-Personal-win-x64\Assets\osmium.ico).Path
$ver = (Get-Item artifacts\Deskvia-Personal-win-x64\Deskvia.exe).VersionInfo.FileVersion
dotnet build windows\installer\DeskviaSetup.csproj -c Release -o build\setup "-p:DeskviaPayload=$zip" "-p:DeskviaIcon=$ico" "-p:DeskviaVersion=$ver" "-p:BaseIntermediateOutputPath=$pwd\build\setup-obj\"
```

生成的 `build\setup\Deskvia-Setup.exe` 安装到 `%LOCALAPPDATA%\Programs\Deskvia`，创建桌面和开始菜单快捷方式，并在“设置 → 应用”登记卸载项。重新安装保留 `DeskviaData`，卸载会一并删除。

## 验证

```powershell
.\tests\Smoke.ps1
# 可选，只对已授权的自建服务器测试，预期访客主控关闭
.\tests\Smoke.ps1 -PublicServer $serverName
```

- 本地测试读取编译后的两套资源，用两个真实 SignalingClient 和回环模拟服务器验证拒绝、同意、会话心跳恢复和主动结束。模拟服务器替代实际鉴权、打洞和媒体握手。
- 控制测试通过回环 UDP 传输引擎原有键鼠结构，验证 Windows 鼠标输入映射、按键乱序、重复及过期事件。不会向桌面注入输入。网络中断前后各运行一次独立测试。
- 公网测试用随机身份注册两个禁止被控的客户端，依次中断测试 WebSocket，等待客户端自动重新注册。没有公网桌面会话、账号登录、屏幕采集、媒体重连或跨境实机测试。

个人测试包未签名，不包含驱动安装包。请只在本人或经授权的设备上使用。

## 账号与双端回归测试

在项目根目录执行。账号测试使用 Node 24、Python 和独立临时 SQLite，读取本机固定版本的 `.local/osmium-server/src`。请先将该服务端的 package.json 和 package-lock.json 复制到 `build/account-test` 并在该目录执行 `npm ci --ignore-scripts`。

- `python -B tests/accounts.py` 仅在本机临时实例开启注册，关闭验证码、邮件及 Redis，创建样例账号后重启为关闭注册的配置，测试受限创建、重复邮箱、非法字段、新用户登录及权限。退出时清理临时实例。请勿将该实例或配置部署到公网。
- `python -B tests/accounts.py --browser` 额外使用 Python Playwright 和 Chrome，加载工作区网页并连接上述实例，核对中英文、手机宽度下的布局、创建表单和普通账号权限。
- `python -B tests/native_pair.py` 使用 Windows 便携包内的 OsmiumEngine.dll 和同机两个 UDP 端点，要求本机有私有 IPv4 地址，已安装 Pillow 和 imageio-ffmpeg。测试原生传输认证、键鼠消息和合成画布的 H.264 分片回传。编码、解码和重建端点由测试驱动完成，不采集桌面，不向操作系统派发输入。该测试不能验证真实客户端画面自动重连。
