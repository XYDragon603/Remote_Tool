# Deskvia · Windows 远程协助技术选型

当前为原型验证阶段。优先考察 Windows 交互、临时授权、断线恢复、自托管能力与分发条件。下表记录文档和代码核查结果，尚未完成网络或性能实测。

## 候选对比

| 项目与官方资料 | 已有能力 | 对本项目的取舍 |
| --- | --- | --- |
| [Osmium 原版](https://github.com/OsmiumRemote/Osmium) 和 [OsmiumServer](https://github.com/OsmiumRemote/OsmiumServer) | 本次核对的两个源码快照均为 Apache-2.0。Windows 主控和被控、P2P、有中继、自建账号与设备服务、音频、文件、剪贴板、多屏、服务自启及 Android 客户端 | **首选原型**。先验证便携启动、授权、跨境重连和后台资源，再决定长期维护哪个版本 |
| [Osmium Next](https://github.com/heing8848/osmium-next) | MIT 分支，提供 [Node 信令和中继脚本](https://github.com/heing8848/osmium-next/blob/7d55fdce5b85f7df3f661d40790f801b77ae1b52/scripts/selfhost-signaling-server.mjs)，强调 Tailscale、虚拟屏和串流 | 备查。其 [Core](https://github.com/heing8848/osmium-next/blob/7d55fdce5b85f7df3f661d40790f801b77ae1b52/src/Osmium.Core/Osmium.Core.csproj) 为 .NET 8、1.3.0.0，和原版已分化。未确认脚本与原版新服务端的协议、账号策略和重连行为一致。先不混用 |
| [RustDesk](https://github.com/rustdesk/rustdesk) 和 [社区服务端](https://github.com/rustdesk/rustdesk-server) | Rust、Flutter，hbbs 协调、hbbr 中继，可强制中继做对照 | 现成工具首选对照。两端均 AGPL-3.0，直接改客户端并闭源分发的风险高。如果接受按许可证提供对应源码，可重新评估 |
| [CrossDesk](https://github.com/kunkundi/crossdesk) | GPL-3.0，桌面、浏览器、登录前访问、P2P 和 TURN | 观察便捷接入和交互。浏览器控制端无法替代受邀用户电脑上的 Windows 被控程序。整包改造有分发限制 |
| [MiniRTC](https://github.com/kunkundi/minirtc) | CrossDesk 底层库，单独采用 [LGPL-3.0](https://github.com/kunkundi/minirtc/blob/main/LICENSE)，提供编解码、传输与网络自适应 | 可独立评估。界面、采集、渲染、输入和授权仍需自己做。核查库可替换性、修改源码提供、调试和通知义务 |
| [Sunshine](https://github.com/SunshineStream/Sunshine) 和 [Moonlight Qt](https://github.com/moonlight-stream/moonlight-qt) | 两者 GPL-3.0，强项为低延迟游戏串流、硬件编码 | 适合在相同网络上对比高帧率。要补临时协助、账号、授权和中继调度，首版不引入第二套串流协议 |
| [MeshCentral](https://github.com/Ylianst/MeshCentral) 和 [MeshAgent](https://github.com/Ylianst/MeshAgent) | 主仓库 Apache-2.0，Web 设备管理、远程桌面、终端、文件 | 后台设计参考。若以后重点变成批量设备运维再评估。Agent 和附带二进制需独立检查 |
| [WebRTC](https://webrtc.org/getting-started/peer-connections) + [flutter-webrtc](https://github.com/flutter-webrtc/flutter-webrtc) + [coturn](https://github.com/coturn/coturn) | [Google 实现](https://webrtc.googlesource.com/src/+/refs/heads/main/LICENSE) 为 BSD 类许可，Flutter 插件 MIT，coturn 可用于 STUN/TURN | 自研备选。可掌控协议和 UI，但需补信令、Windows 服务、画面捕获、输入、权限、文件和恢复。换协议无法保证跨境直连 |
| [Remotely](https://github.com/immense/Remotely) | .NET、Blazor、SignalR，远程支持与脚本 | GPL-3.0。可参考临时支持流程，对高刷和闭源分发的匹配度较低 |

## 为什么首选原版，哪些地方要改

**复现基线。** 以 [Windows 源码 6cd34d7](https://github.com/OsmiumRemote/Osmium/blob/6cd34d744c05435e2ed60b970f17aa695dfa4513/Osmium.slnx) 和 [服务端 1d9845e](https://github.com/OsmiumRemote/OsmiumServer/blob/1d9845ed7e85f0bd438e61772d53af4b9249fb74/README.md) 为候选，尚未证明两者配套。当前 [1.3.1.0 发布版](https://github.com/OsmiumRemote/Osmium/releases/tag/1.3.1.0) 的 [许可](https://github.com/OsmiumRemote/Osmium/blob/1.3.1.0/LICENSE) 是 MIT，[Core](https://github.com/OsmiumRemote/Osmium/blob/1.3.1.0/src/Osmium.Core/Osmium.Core.csproj) 目标 .NET 11。所查源码快照已改用 Apache-2.0 和 .NET 10。不能混用发布版、开发版的许可清单或构建说明。

| 需求 | 代码证据 | 首版处理 |
| --- | --- | --- |
| 自有 UI | [App 工程](https://github.com/OsmiumRemote/Osmium/blob/6cd34d744c05435e2ed60b970f17aa695dfa4513/src/Osmium.App/Osmium.App.csproj) 引用 [Core](https://github.com/OsmiumRemote/Osmium/blob/6cd34d744c05435e2ed60b970f17aa695dfa4513/src/Osmium.Core/Osmium.Core.csproj)，另有 [C++ 引擎 DLL](https://github.com/OsmiumRemote/Osmium/blob/6cd34d744c05435e2ed60b970f17aa695dfa4513/native/osmium-engine/OsmiumEngine.vcxproj) | 先沿用 C#、WinUI 3 和 C++，跑通原版再替换连接页、会话工具栏和中英文资源。Core 是 Windows 工程，不能假设能直接给 Android 复用 |
| 自建服务器 | [客户端设置](https://github.com/OsmiumRemote/Osmium/blob/6cd34d744c05435e2ed60b970f17aa695dfa4513/src/Osmium.Core/Models/OsmiumSettings.cs#L287-L313) 有自定义信令地址，[账号服务](https://github.com/OsmiumRemote/Osmium/blob/6cd34d744c05435e2ed60b970f17aa695dfa4513/src/Osmium.Core/Services/AccountService.cs#L156-L163) 也引用它，存在官方地址回退逻辑 | 私有版只允许配置的服务，配置错误时明确报错。检查登录、更新、日志和中继是否仍依赖上游，不能只换首页 Logo |
| 管理员协助受邀用户 | [服务策略](https://github.com/OsmiumRemote/OsmiumServer/blob/1d9845ed7e85f0bd438e61772d53af4b9249fb74/src/service-policy.mjs#L13-L26) 默认关闭注册和访客主控，允许访客被控。[访问模式](https://github.com/OsmiumRemote/Osmium/blob/6cd34d744c05435e2ed60b970f17aa695dfa4513/src/Osmium.Core/Services/SettingsService.Access.cs#L7-L42) 区分临时码、确认和固定码 | 只预置管理员账号。受邀用户端需要明确同意、可见会话提示和随时断开。验证临时码与确认是否可组合，结束后旧凭据不可再次使用 |
| 受邀用户互助 | [连接检查](https://github.com/OsmiumRemote/OsmiumServer/blob/1d9845ed7e85f0bd438e61772d53af4b9249fb74/src/core.mjs#L5011-L5020) 区分登录用户和访客，[中继回退](https://github.com/OsmiumRemote/OsmiumServer/blob/1d9845ed7e85f0bd438e61772d53af4b9249fb74/src/core.mjs#L5714-L5756) 检查发起人的用户 ID | 单开访客主控开关不保证跨境互助可用。第二阶段设计管理员签发、可过期和撤销的邀请，单独验收访客直连与中继，限制流量和会话时长 |
| 便携版 | 发布资产列出 Windows 安装包，项目有自包含构建设置 | 自包含不等于单 EXE 免安装。验证干净 Windows 标准用户能否启动、退出无常驻。不默认装驱动、注册服务或开终端。管理员弹窗、锁屏和重启后控制单列为安装版验证项 |
| 恢复和远程开机 | 有 [网络变化检测](https://github.com/OsmiumRemote/Osmium/blob/6cd34d744c05435e2ed60b970f17aa695dfa4513/src/Osmium.Core/Network/SessionRecovery.cs) 和 [WOL 发送逻辑](https://github.com/OsmiumRemote/Osmium/blob/6cd34d744c05435e2ed60b970f17aa695dfa4513/src/Osmium.Core/Services/WakeOnLanService.cs#L399) | 断网可恢复与主动结束必须分开。关机后还需目标网络内的路由器或常在线设备能送达唤醒包，检查 BIOS、网卡和关机供电。需测试完全关机后的唤醒能力 |
| 画质与流畅度 | [帧率选项](https://github.com/OsmiumRemote/Osmium/blob/6cd34d744c05435e2ed60b970f17aa695dfa4513/src/Osmium.Core/Models/OsmiumSettings.cs#L288-L301) 包括 120 和 144 | 先测日常桌面和文字滚动，再按硬件验证高刷。帧率预设不能证明实际显示帧率、输入延迟或跨境成功率 |

### 构建与分发风险

- [贡献指南](https://github.com/OsmiumRemote/Osmium/blob/6cd34d744c05435e2ed60b970f17aa695dfa4513/.github/CONTRIBUTING.md#L39-L42) 要求 .NET 10 SDK、Visual Studio 2026 的 C++ 和 .NET 桌面工作负载。核对 Windows SDK 和预览版依赖后再配置隔离构建环境。
- 指南写 FFmpeg 9 和 avcodec-63，而 [实际脚本](https://github.com/OsmiumRemote/Osmium/blob/6cd34d744c05435e2ed60b970f17aa695dfa4513/scripts/setup-ffmpeg.ps1#L1-L58) 及 [App 工程](https://github.com/OsmiumRemote/Osmium/blob/6cd34d744c05435e2ed60b970f17aa695dfa4513/src/Osmium.App/Osmium.App.csproj#L184) 使用 FFmpeg 8.1 系列和 avcodec-62。优先复现同一提交的 CI，核对生成包、依赖来源及校验值。不能只看文件名判定许可，按 [FFmpeg 官方说明](https://ffmpeg.org/legal.html) 查实编译选项、对应源码、动态链接和编解码专利风险。
- [原版 NOTICE](https://github.com/OsmiumRemote/Osmium/blob/6cd34d744c05435e2ed60b970f17aa695dfa4513/NOTICE) 保留早期 MIT 声明。按 [Apache-2.0 第 4、6 条](https://www.apache.org/licenses/LICENSE-2.0) 随附许可、保留适用声明、标注修改，不沿用上游商标。自有代码可保留闭源选项，前提是实际打包的其他依赖也允许。
- [Core 引用 SIPSorcery 10.0.21](https://github.com/OsmiumRemote/Osmium/blob/6cd34d744c05435e2ed60b970f17aa695dfa4513/src/Osmium.Core/Osmium.Core.csproj#L32)，[包说明](https://www.nuget.org/packages/SIPSorcery/10.0.21) 和 [许可第二节](https://github.com/sipsorcery-org/sipsorcery/blob/master/LICENSE.md) 有额外地域和用途限制。海外分发前核对该版本实际许可、目标范围或替代组件。驱动、第三方 DLL、字体和图标也单列清单。
- GPL / AGPL 允许商业用途。给受邀用户发送修改后的受许可覆盖程序也可能产生向接收方提供对应源码的义务。[GPL 第 5、6 条](https://github.com/kunkundi/crossdesk/blob/dev/LICENSE) 和 [AGPL 第 13 条](https://github.com/rustdesk/rustdesk/blob/master/LICENCE) 应分开看，后者还涉及修改版与远程用户的交互。不能仅凭重写 UI、拆进程就断定可闭源。本报告是工程筛选，商业发布前需按最终分发包复核。

## 验收重点

1. 在干净的 Windows 环境中编译，确认可启动、退出和重新打开。区分普通用户协助与需要管理员权限的安装版功能。
2. 验证拒绝、会话中撤销、临时码过期和主动结束。主动断开后不得自动恢复控制。
3. 分别记录直连和中继的成功率、首帧时间、断网恢复时间、实显帧率与流量。固定同一组桌面操作后再比较其他方案。
4. 分发前复查每个组件的许可、标识、签名与更新机制。未通过验收的功能不列为正式支持。
