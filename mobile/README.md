# Deskvia 手机端与 Mac 端构建

基于 [Osmium 固定版本](https://github.com/OsmiumRemote/Osmium/tree/6cd34d744c05435e2ed60b970f17aa695dfa4513) 的 `mobile/`（Android、iOS）和 `mac/`。`mobile/prepare.py` 从固定提交提取完整源码到 `build/android` 或 `build/apple`，再做以下改动：

- 默认服务器改为自建域名（STUN 由服务器下发，无需单独配置）。
- 应用名、包名、图标改为 Deskvia。Android 包名 `com.xydragon.deskvia`，iOS `com.xydragon.deskvia`，macOS `com.xydragon.deskvia.mac`。
- 手机端去掉只有一种字重的内置字体，改用系统字体；启动动画改为静态 Deskvia 标志。
- 「关于」页的源码链接指向本项目。

- 登录安全验证页放行 Cloudflare Turnstile（否则 iOS 和 Mac 上是白屏）。
- 安卓手机可以被控制，iPhone 可以被观看，见下面两节。

## 控制安卓手机

代码在 `mobile/host/`（`DeskviaHost.cpp` 和 `lib/` 与 iOS 共用）：`DeskviaHost.cpp`（会话协议）、`PhoneHost.kt`（录屏、H.264 编码、通知）、`RemoteInputService.kt`（无障碍点击和输入）、`lib/`（握手和界面）。

使用：在手机「远程协助」页打开「允许控制本机」并同意录制屏幕，再按提示在无障碍设置里打开「Deskvia 远程操控」。侧载安装的 App 在 Android 13 及以上要先到应用信息页选择「允许受限制的设置」。同账号的设备直接连接；用设备 ID 和临时密码连接时每次都要在手机上点「允许」。

鼠标左键是手指，右键是返回，中键是主屏幕，滚轮是滑动；Esc 返回，Win 回主屏幕，Alt+Tab 打开最近任务。

目前的限制：

- 不传声音，不同步剪切板，不传文件。
- 手机重启、锁屏（Android 15 QPR1 起）或关闭 App 后要重新打开开关，这是系统规定。
- 银行、密码等受保护的页面显示为黑屏。
- 省电设置可能让手机在后台离线，需要把 Deskvia 设为不受限制。

## 观看 iPhone 屏幕

苹果不允许任何 App 让别人操作 iPhone，所以只能看。代码在 `mobile/apple/`：`broadcast/`（系统的屏幕直播扩展，取画面并编码）、`PhoneHost.swift`（App 一侧，后台保活、连接请求）、`BroadcastLink.swift`（两者之间的本机通信）。

使用：在「远程协助」页打开「允许观看本机屏幕」，在系统弹窗里点「开始直播」。侧载时要保留 App 扩展，工具如果问是否移除扩展，选择不移除。iOS 15 上横屏画面不会自动转正。

## Android

依赖：JDK 17+、Flutter 3.47.9、Android SDK 36、Build Tools 36.0.0、NDK 28.2.13676358、CMake 3.22.1。首次安装：

```powershell
git clone --depth 1 -b 3.47.9 https://github.com/flutter/flutter.git D:\DeskviaBuild\flutter-3.47.9
# 解压 Android commandlinetools 到 D:\DeskviaBuild\android-sdk\cmdline-tools\latest 后：
sdkmanager --sdk_root=D:\DeskviaBuild\android-sdk platform-tools "platforms;android-36" "build-tools;36.0.0" "ndk;28.2.13676358" "cmake;3.22.1"
D:\DeskviaBuild\flutter-3.47.9\bin\flutter.bat config --android-sdk D:\DeskviaBuild\android-sdk --jdk-dir <JDK 目录>
```

正式签名密钥放在 `.local/android/`（`deskvia-release.jks` 与 `key.properties`），不提交。请另外备份：丢失后，已安装的用户无法再升级。

```powershell
.\mobile\BuildAndroid.ps1
```

输出 `artifacts/android/Deskvia-Android-<版本>.apk` 和 SHA-256 文件。

## iOS 与 macOS

在 GitHub Actions 的 macOS 机器上构建（`.github/workflows/apple.yml`）。推送到 `build-apple` 分支或手动运行后，结果发布到 `apple-latest` 预发布：

- `Deskvia-iOS-unsigned.ipa`：未签名。用 Sideloadly 等侧载工具，以自己的 Apple ID 签名安装。免费 Apple ID 的安装 7 天后失效，需要重新安装。
- `Deskvia-macOS.dmg`：仅本地签名，未经 Apple 公证。首次打开需要右键 Deskvia 选择「打开」。

正式分发需要 Apple 开发者账号（签名、公证、TestFlight 或 App Store）。
