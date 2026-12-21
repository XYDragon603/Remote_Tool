# Deskvia 手机端与 Mac 端构建

基于 [Osmium 固定版本](https://github.com/OsmiumRemote/Osmium/tree/6cd34d744c05435e2ed60b970f17aa695dfa4513) 的 `mobile/`（Android、iOS）和 `mac/`。`mobile/prepare.py` 从固定提交提取完整源码到 `build/android` 或 `build/apple`，再做以下改动：

- 默认服务器改为自建域名（STUN 由服务器下发，无需单独配置）。
- 应用名、包名、图标改为 Deskvia。Android 包名 `com.xydragon.deskvia`，iOS `com.xydragon.deskvia`，macOS `com.xydragon.deskvia.mac`。
- 手机端去掉只有一种字重的内置字体，改用系统字体；启动动画改为静态 Deskvia 标志。
- 「关于」页的源码链接指向本项目。

手机端只能作为控制端（用手机控制电脑），不能被远程控制。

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
