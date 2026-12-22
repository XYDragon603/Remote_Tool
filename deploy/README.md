# Deskvia 静态站点发布

在项目根目录使用 Windows OpenSSH、Python 3.10+。发布端只处理官网页面、静态资源及 Windows 下载文件。后端、容器和代理配置均不在发布清单中。

| 本机命令 | 用途 |
| --- | --- |
| `python deploy/test_publish.py -v` | 本机临时目录测试，Windows 下模拟 Linux 文件锁和超时 |
| `python deploy/publish.py test` | 离线比较源文件与完整发布包 |
| `python deploy/publish.py status` | 检查 SSH 和服务器备份、未完成事务、暂存包状态 |
| `python deploy/publish.py web` | 只更新网页并从公网校验 |
| `python deploy/publish.py full` | 同时更新客户端和 SHA256SUMS.txt，回读约 200 MB 公网内容核对哈希 |
| `python deploy/publish.py verify` | 仅核对公网完整版本，不写服务器 |
| `python deploy/publish.py rollback` | 恢复最近一次发布前的文件，或恢复中断的事务 |

默认文件写在 `publish.py` 的参数里，指向当前线上版本。其他构建请给 test、full 或 verify 显式传入 `--setup`、`--zip`、`--apk`、`--dmg`、`--ipa`。Mac 和 iOS 文件从 GitHub 预发布 `apple-latest` 下载并核对哈希后放到 `artifacts/apple/`。增加新的下载文件时，要同时更新服务器上的 `receiver.py`。这几条命令不会重新编译 Windows 客户端。

发布期间按文件替换，顺序为资源、下载、页面。保留一份站外备份。若网络中断，先查 status。看到 pending=True 时先 rollback。若已提示 PUBLISHED 但公网核验中断，请先重试 verify，避免重复发布覆盖上一版备份。回滚后请核对线上页面和健康接口。

## 本机凭据与服务端初始化

本机使用 `~/.ssh/deskvia_publish_ed25519` 与独立的 `~/.ssh/deskvia_known_hosts`（一行已核验的 IP 和 Ed25519 主机公钥）。私钥只留在本机，严禁提交。更换主机时请先在 Azure 核实指纹。

`python deploy/publish.py init` 在已忽略的 build 目录生成 azure-init.sh。仅首次初始化、更换公钥或更新服务端程序时，通过 Azure RunShellScript 执行。脚本将覆盖专用用户 deskvia-publish 的 authorized_keys，限制为固定 Python 入口。脚本会清理首次上传的 deskvia-blue-once 临时授权，校验并接管旧暂存包。缺少 setfacl 时临时提取系统源的 acl 软件包。网页更新不需要重复运行。

撤销本机后续发布权限可通过 Azure 执行 `mv /var/lib/deskvia-publish/.ssh/authorized_keys /var/lib/deskvia-publish/.ssh/authorized_keys.disabled`。此操作不终止执行中的发布。

## 个人版账号创建

仅指定账号的未锁定 Web 会话可以创建普通账号。身份来自服务端校验过的用户 ID。公开注册保持关闭，普通用户没有分配权限的入口。

同一账号还可以在账号页生成邀请码。每个码只能注册一次，7 天有效，未使用的最多 20 个，可以撤销。邀请链接是 `/login#invite=邀请码`，注册接口是 `/api/auth/register/invite`。注册时不验证邮箱归属。

创建时填写用户名、邮箱及至少 12 位密码，不发送邮件。请仅为已确认邮箱归属的用户开通。首次密码不会自动失效。

后端变更独立于静态文件发布。`deploy/admin_patch.py` 读取固定版本服务端和本机已核对的 `build/admin-id.txt`，生成仅供当前主机使用的 `build/azure-admin.sh`。运行 `python deploy/admin_patch.py <线上 core.mjs 的 SHA-256>`，再通过 `ssh … 'sudo bash -s' < build/azure-admin.sh` 执行；线上文件与该值不符时不做任何改动。其中包含用户 ID，不要提交。执行时校验原文件、备份、检查语法、只重启信令容器并核对健康状态。升级上游服务端时必须重新核对和测试补丁。静态站点 rollback 不会撤销服务端权限。


## 中继

直连打不通时，会话走服务器上的中继容器 `deskvia-relay`，与官网共用 443 端口。Caddy 只把 `/relay`、`/relay-audio`、`/relay-ping` 和 `/community-probe/*` 转给它。

- `deploy/relay-setup.sh`：备份、下载 IP 归属库、生成证书、登记节点并写好新配置，不改线上服务。归属库来自 [DB-IP Lite](https://db-ip.com)（CC BY 4.0）。
- `deploy/relay-enable.sh`：校验并热重载 Caddy，启动中继，只重启信令容器。
- 两个脚本都通过 `ssh … 'sudo bash -s' < 脚本` 执行，各运行一次。备份在服务器 `/opt/deskvia/backup-*-relay`。
