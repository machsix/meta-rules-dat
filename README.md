# Mihomo、sing-box 与 Loon 规则库

从 [MetaCubeX/meta-rules-dat 的 meta 分支](https://github.com/MetaCubeX/meta-rules-dat/tree/meta) 固定一次提交，生成三套订阅。默认每周一北京时间 08:17（UTC 00:17）运行，GitHub 可能延迟调度。完整 CN 始终来自 geo，geo-lite、classical 和 ASN 独立处理。源码和工作流放在默认分支 master。

## 订阅

首次成功发布后，将 OWNER/REPO 换成自己的公开仓库。下面只展示配置片段。策略名称可改，将更具体的例外放在适当的优先级。

### Loon

```ini
[Remote Rule]
https://raw.githubusercontent.com/OWNER/REPO/loon/geo/geosite/cn.list,policy=DIRECT,tag=GeoSite-CN,enabled=true
https://raw.githubusercontent.com/OWNER/REPO/loon/geo/geoip/cn.list,policy=DIRECT,tag=GeoIP-CN,enabled=true
```

默认 IP 列表允许域名未命中后解析 DNS。只匹配 IP 目标时，把第二行的文件名换成 `cn-no-resolve.list`，同时停用默认版。两版地址范围相同。其他订阅或系统组件仍可能查询 DNS。参见 [Loon 匹配顺序](https://nsloon.app/docs/Rule/)、[域名](https://nsloon.app/docs/Rule/domain_rule/)、[IP](https://nsloon.app/docs/Rule/ip_rule/)、[远程订阅](https://nsloon.app/docs/Rule/sub_rule/)及[示例](https://nsloon.app/docs/Loon/config-example/)。

### Mihomo 与 sing-box

```yaml
rule-providers:
  geosite-cn:
    type: http
    behavior: domain
    format: text
    interval: 86400
    path: ./ruleset/geosite-cn.list
    url: https://raw.githubusercontent.com/OWNER/REPO/meta/geo/geosite/cn.list
  geoip-cn:
    type: http
    behavior: ipcidr
    format: text
    interval: 86400
    path: ./ruleset/geoip-cn.list
    url: https://raw.githubusercontent.com/OWNER/REPO/meta/geo/geoip/cn.list
```

见 [Mihomo 路由](config/mihomo.yaml)、[Loon](config/loon.conf) 和 [sing-box](config/sing-box.json)。sing 分支同路径提供 version 2 的 JSON 和二进制 SRS，例如 `https://raw.githubusercontent.com/OWNER/REPO/sing/geo/geosite/cn.srs`。JSON 使用 source，SRS 使用 binary。分类名保留原样，构造 URL 时对路径使用 Python `urllib.parse.quote(path, safe="/")`，例如 `google%40cn.list`、`geolocation-%21cn.list`。

## 同步与转换边界

### 增量更新

首次运行生成全部分类。之后 GitHub Actions 浅拉本仓库 meta、loon、sing 三个分支的上次成功快照，并校验三份报告一致。再固定上游 meta 的 SHA，浅拉该版本。每次仍下载和扫描快照，节省的是规则转换和 SRS 编译的工作量。

1. 先应用 blacklist，然后按分类比较当前源文件清单、SHA256 与上次 manifest。master 上的 custom 也按同一逻辑处理。只比较 meta 的 .list 会漏掉单独变化的 .mrs，因此同组的其他源文件也参与比对。
2. 新增或变动的分类才重新生成。未变分类核对旧产物哈希后复用，文件缺失或损坏时单独重建。完整 CN 每次仍执行语义校验，包括读取已有 SRS。删除和改名仍需要通过下文的审核门槛。
3. 本地默认从输出目录复用，使用硬链接暂存未改动文件，文件系统不支持时复制。运行摘要中的 reused、rebuilt、removed 分别表示复用、重建和删除的分类数。只更新上游 SHA 时可能仍提交报告。

本地可加 `--full`，手动工作流可勾选 `full_rebuild` 强制重建。独立的 validate.py 始终复验全库。修改转换或验证语义时需递增 scripts/pipeline.py 的 TOOLS.pipeline，工具版本变化也会使旧缓存失效。

### 规则格式

- [settings.json](config/settings.json) 的 blacklist 填上游相对路径，按完整文件或目录前缀匹配，如 `["geo-lite", "asn/AS1.list", "asn/AS1.mrs"]`。只排除 .list 时剩余 MRS 仍可生成文本，排除整个分类需列全扩展名。不要排除完整 CN。自定义文件放在 custom 下，使用 UTF-8 的 Mihomo .list，按首条有效行识别 classical、CIDR 或 domain，每个文件只用一种格式。此目录由本地独占，同名上游 custom 不会覆盖本地。示例使用保留域名，可自行替换。
- meta 仅发布原始 .list 规则，保留其字节、注释、大小写及行尾。MRS 只用于校验或缺少文本时解码，YAML 仅记录哈希。不存在从 sing 分支回填或用第三方数据补齐的流程。临时目录中先验证 SHA256 旁文件和镜像，生成后检查所有输出。ASN 按实际 CIDR 转换。
- [Mihomo provider](https://wiki.metacubex.one/en/config/rule-providers/content/) 的裸域名精确匹配，`+.example.org` 包含根及任意深度子域，`.example.org` 只包含子域，最后一种使用 Loon build 1008+ 的 `DOMAIN-WILDCARD,*.example.org`。单标签后缀有效。[单层星号](https://wiki.metacubex.one/en/handbook/syntax/) 不能换成跨点号的 glob。[路由通配符](https://wiki.metacubex.one/en/config/rules/) 单独看待。
- 支持 classical 的 DOMAIN、DOMAIN-SUFFIX、DOMAIN-KEYWORD 及无附加参数的 IP-CIDR、IP-CIDR6。拒绝复杂通配、正则、逻辑表达式、无法解释的参数、Unicode 原文域名和尾点，保留 ASCII Punycode。严格解析网络前缀，禁止主机位越界。非 CN 分类遇到无法转换的条目会记录首个阻断项，整个分类的衍生订阅都不发布。空文件也会记录，不能导入为空订阅。CN 指两个完整的非 classical 路径，任一校验失败会中止。
- 独立解析源、MRS 解码、Loon 和两种 sing-box 数据。每个后缀拆成精确根和仅子域条件，按标签边界去掉祖先已覆盖的条件后比较集合。原生 Mihomo DomainSet 对整份 CN 做离线边界探测。IP 按地址族合并整数闭区间，比较完整区间序列，分别核对 DNS 标志。等价仅针对快照可表达的集合，不保证地理归属，也不保证 DNS、嗅探或路由结果相同。Loon 本地、插件、远程和域名/IP 两阶段的优先级可能与 Mihomo 不同。
- 每个产物分支的 `rules/manifest.json` 含上游 SHA、工具版本、每类源文件及输出路径到 SHA256 的映射、输入输出计数、状态和 CN 统计。路径首段代表产物分支。minimum_loon_build 为 null 表示没有额外已知要求或不支持，结合 status 判断。`rules/unsupported.json` 记录分类、来源、行号、原文及原因，行 0 表示文件级问题。

## 本地构建

在 Windows 或 Linux x86-64 上使用 Python 3.12+、Git、Go 1.26.7。Python 只用标准库。首次准备需要联网，按 go.sum 校验依赖并校验官方 CLI 压缩包 SHA256。批量适配器直接调用固定版 [Mihomo](https://github.com/MetaCubeX/mihomo/tree/v1.19.36/rules/provider) 与 [sing-box](https://github.com/SagerNet/sing-box/tree/v1.14.12/common/srs) 的编解码器。CLI 在准备阶段执行 text → mrs → text 往返。完整同步会产生数十万个小文件，建议使用本地 SSD。

```bash
python -m unittest discover -s tests -v
python scripts/prepare.py
python -m unittest discover -s tests -v
python scripts/sync.py --source-dir tests/fixtures --output-dir .cache/sample
python scripts/validate.py --source-dir tests/fixtures --output-dir .cache/sample
python scripts/sync.py --dry-run
```

未准备原生工具时只有原生集成用例跳过，离线测试用替身检查协议与完整流程。dry-run 获取真实上游并在临时目录全量验证，不替换输出或操作远程发布。保留本地快照以便复验可运行以下命令，复现指定历史版本时用 manifest 中 SHA 替换 refs/heads/meta。

```bash
git init .cache/source
git -C .cache/source fetch --depth=1 https://github.com/MetaCubeX/meta-rules-dat refs/heads/meta
git -C .cache/source -c core.autocrlf=false checkout --detach FETCH_HEAD
python scripts/sync.py --source-dir .cache/source --output-dir rules
python scripts/validate.py --source-dir .cache/source --output-dir rules
```

只对专用输出目录执行同步。源码、custom 和输入快照需与生成时一致。无 Git 的本地目录标为 local，仅用于试验。独立验证会重读镜像、SRS 和报告，非零退出表示失败。要检查其他成功基准，可传 `--baseline 路径`。本地命令不提交、不推送。

## 部署、审核与回退

1. 阅读[来源和再分发说明](THIRD_PARTY_NOTICES.md)，确认数据使用条件。将 master 设为默认分支并保护，限制工作流、配置、依赖和自定义规则的修改。启用 Actions，允许更新 job 用默认 GITHUB_TOKEN 写 contents，确认产物分支规则允许该身份正常快进。PR 测试只读，勿把密钥传给 PR。无需 PAT。
2. 在 Actions → Update → Run workflow 选择默认分支，首次留空 approve_sha。首次成功建立基准。后续比较规范化域名数和两族覆盖量，任一相对变化超过 10%、分类总量下降超过 10%、监控命中变化或任一已有订阅消失都会阻断。阈值见 change_limit。查阅 summary、失败日志与 artifact，核对具体上游变更后，可手工填入完整上游 SHA 重跑。批准仅针对本次同一 SHA 的变化，不跳过语义验证。随后上游已变更时需重新审核。
3. 三个分支需要不同的 Git tree，每个变化的分支各创建一个快进提交，通过单次 `git push --atomic` 发布。远端拒绝任一更新时整批失败。源分支不写入生成物。同一源码和数据重跑不产生内容变化。公共仓库长期无活动时 GitHub 可能停用定时任务，定期检查最近成功时间并在 Actions 重新启用。
4. 回退前暂停调度，取回三个分支并核对目标提交的 manifest 完全相同。从各当前分支头分别用 `git commit-tree <目标提交>^{tree} -p <当前头> -m rollback` 创建回退提交，再用 `git push --atomic origin <新meta提交>:refs/heads/meta <新sing提交>:refs/heads/sing <新loon提交>:refs/heads/loon` 同步快进。不要强推。修复异常后恢复调度。

## 首次 Loon 真机核验

自动校验基于规范，未运行 iOS 内核。先备份配置，导入上面的两个远程订阅，更新并核对规则数量与 manifest 对应的 output_count，检查解析错误。选择命中的域名、子域和相似非命中域名，查看请求记录中实际命中的订阅和策略。用落在列表内外的 IPv4、IPv6 直连目标复核边界。再选一个域名规则未命中且 DNS 结果在列表内的测试域名，清缓存后查看默认版解析与匹配记录。停用默认版并只启用 no-resolve 版，重复测试，确认该订阅不触发解析且 IP 目标仍可匹配。排除其他规则、缓存、插件和嗅探的干扰。使用前导点分类时另测根、一级及多级子域。

本项目原创代码采用 [MIT 许可证](LICENSE)。第三方规则及其转换产物的授权见[第三方声明](THIRD_PARTY_NOTICES.md)。
