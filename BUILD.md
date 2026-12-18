# Deskvia · Windows x64 原型构建

本阶段验证 [Osmium 上游源码](https://github.com/OsmiumRemote/Osmium/tree/6cd34d744c05435e2ed60b970f17aa695dfa4513)，构建产物仍使用上游品牌。请从仓库根目录在 PowerShell 执行。

## 依赖

- Git、.NET 10 SDK、Visual Studio 2026 Build Tools 的 MSVC x64 工具和 Windows 11 SDK。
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
dotnet build src\Osmium.App\Osmium.App.csproj -c Release -p:Platform=x64 -r win-x64
```

该流程面向桌面客户端，不安装虚拟显示驱动或常驻服务，不生成正式签名的安装程序。请在独立测试环境中验证启动，勿将测试包当作正式版本分发。
