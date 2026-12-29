# AGENTS.md — MetaCubeX → Mihomo & Loon Rule Repository

## 0. 说明

当Final notes于其之前的内容产生冲突时，请遵从Final notes的内容。


## 1. 项目目标

在当前 Git 仓库内实现一个可长期无人值守维护的规则库：每周从 `MetaCubeX/meta-rules-dat` 的 `meta` 分支同步 Mihomo 官方规则文件，同时阅读本地custom文件夹中的自定义Mihomo规则，在更新本仓库`meta`分支的同时生成`sing`分支的singbox规则文件, 以及等效的 Loon 远程规则订阅文件在`loon`分支。主要用于替代停止维护的 blackmatrix7 Loon 规则，同时保留 Mihomo 原生规则,singbox的规则供其他设备使用。

**优先级：匹配语义正确 > 数据完整 > 更新可靠 > 文件大小与速度。**

最重要的两个规则集为完整版 `geosite-cn` 和 `geoip-cn`。必须证明生成的 Loon 规则没有扩大或缩小上游可表示的匹配范围；不能只检查文件是否存在或行数是否接近。其余分类也应尽可能无损转换，不得静默省略不支持的规则。

直接实现代码、测试、CI、README 和示例配置，不要只输出开发计划。采用小型、易维护的实现；不引入服务端、数据库、容器或 Web UI。默认 Python 3.12+ 标准库（`pathlib`, `ipaddress`, `hashlib`, `json`, `subprocess`, `unittest` 等）；必要时使用固定版本的官方 Mihomo CLI 作为二进制读取/验证工具。不重新实现 MRS 二进制格式。

## 2. 权威来源与边界

唯一生产规则数据源：

- https://github.com/MetaCubeX/meta-rules-dat
- https://github.com/MetaCubeX/meta-rules-dat/tree/meta
- https://raw.githubusercontent.com/MetaCubeX/meta-rules-dat/meta/geo/geosite/cn.list
- https://raw.githubusercontent.com/MetaCubeX/meta-rules-dat/meta/geo/geosite/cn.mrs
- https://raw.githubusercontent.com/MetaCubeX/meta-rules-dat/meta/geo/geoip/cn.list
- https://raw.githubusercontent.com/MetaCubeX/meta-rules-dat/meta/geo/geoip/cn.mrs

开始开发时实际检查分支目录、文件类型、文件大小和数据内容；上述 CN `.list` 路径已核实存在，但不要假定每个分类都同时提供相同扩展名。Mihomo `meta` 分支的完整规则为准，不能用 sing-box 分支、`geo-lite`、旧版 blackmatrix7、APNIC/其他 GeoIP 库或第三方合并列表替代它。sing-box 支持不属于本项目的首期范围。

规范参考（实现前阅读）：

- Loon 总览及匹配顺序：https://nsloon.app/docs/Rule/
- Loon 域名规则：https://nsloon.app/docs/Rule/domain_rule/
- Loon IP 规则：https://nsloon.app/docs/Rule/ip_rule/
- Loon 订阅规则：https://nsloon.app/docs/Rule/sub_rule/
- Loon 配置示例：https://nsloon.app/docs/Loon/config-example/
- Mihomo wildcard 语法：https://wiki.metacubex.one/en/handbook/syntax/
- Mihomo rule-provider：https://wiki.metacubex.one/en/config/rule-providers/
- Mihomo provider 内容：https://wiki.metacubex.one/en/config/rule-providers/content/
- Mihomo 路由规则：https://wiki.metacubex.one/en/config/rules/
- Mihomo 官方源码及 releases：https://github.com/MetaCubeX/mihomo

不要从规则文件猜测策略、执行上游文件中的代码或自动执行来源不明的转换脚本。上游文件始终作为数据解析。

## 3. 仓库布局与输出约定

使用 `master` 分支存放源码及配置文件，使用`meta`,`sing`,`loon`分支存放生成的规则。不需要额外 release 分支、Pages 或个人访问令牌。`meta`及`sing`分支的规则文件应与上游保持一致，`loon`分支的规则文件应与上游保持语义等价。这三个分支中新建`custom`目录用于存放自定义规则。

`master` 分支目录结构：
```text
AGENTS.md
README.md
LICENSE
THIRD_PARTY_NOTICES.md
.gitignore
.github/workflows/
  update.yml
  test.yml
scripts/
  sync.py
  convert.py
  validate.py
  ...
config/
  settings.json
  ...
custom/
  01-apple.list
  02-xxxx.list
  ...
tests/
  fixtures/
  ...
```

- `config/settings.json` 包含blacklist,即不希望被同步上游`meta`分支的相对路径,如果相对路径为文件夹，则该文件夹下的所有文件都不会被同步到`meta`分支,如果为文件，则该文件不会被同步到`meta`分支。
- `custom`目录下的规则文件会被同步到`meta`分支下的custom文件夹,并且会被转换为singbox和loon规则文件,如果custom目录下的规则文件与上游`meta`分支的规则文件有冲突,则以custom目录下的规则文件为准。注意,custom规则仅会使用Mihomo的text格式，生成的`meta`分支下的custom规则文件也仅会使用Mihomo的text格式,不会生成MRS格式的规则文件。
- `meta`分支保持上游`meta`分支的`geo/`、`geo-lite/`、`asn/` 的相对路径，复制上游实际存在且可用于 rule-provider 的 `.mrs`、`.list`、`.txt`、`.yaml`/`.yml` 及相关校验文件（扩展名需结合实际目录确认），原始内容不得改写。同步范围是这些规则目录，不是整个上游 Git 历史、源码或全部 release 数据库。
- `loon`分支与上游规则目录一一对应，每个分类生成独立、可直接订阅的 `.list`。保留 `@`、`!`、连字符等有效分类名，生成链接时正确处理 URL 编码；拒绝路径穿越及文件名冲突。不把 `geo` 与 `geo-lite` 的同名分类合并。
- 自动发现分类；不维护固定的 Google、Apple、CN 等手写白名单。ASN 目录如果是 IP 范围规则，按 CIDR 转换；不因文件名为 ASN 就将内容替换成 `IP-ASN`。未知数据结构进入不支持报告。
- `.list` 使用 UTF-8、LF、无 BOM、末尾换行、稳定排序。规则文件仅含匹配条件，不内置 `DIRECT`、`PROXY`、`REJECT` 或 `FINAL`。策略由订阅者配置。不要添加每次运行变化的时间戳。
- 每个分类默认只发布一份语义等价的 Loon 列表；IP 分类默认保留可解析 DNS 的版本，并额外生成 `-no-resolve.list`（第 5 节）。如果分类名本身与派生文件名冲突，失败并报告，不覆盖。
- 临时下载目录、测试临时文件、缓存、下载的 CLI 不进入 Git。所有生成物从临时 staging 目录构建并验证通过后再替换。

## 4. 同步与域名转换

每次同步只解析一次 `meta` 分支的 commit SHA，然后 fetch/checkout 该确切提交（浅克隆即可）。读取、复制、转换、校验均针对同一快照，不能逐文件从浮动分支 URL 下载导致混合版本。只处理预期目录内的普通文件，不跟随符号链接。存在上游 SHA256 文件时验证对应文件内容。

### 4.1 选择输入

同分类存在可读 `.list` 与 `.mrs` 时，优先转换 `.list`，并利用官方 Mihomo 工具解码 `.mrs` 独立核对内容与语义；`.mrs` 是原生 provider 的实际行为参考。仅有 `.mrs` 时，使用已验证的官方解码工具获取文本。可读文本与二进制不一致时，不得自动选择较大的一份或取并集。CN 必须失败并保留上次成功发布的快照；其他分类也须明确报告冲突。

开发时核实所选 Mihomo 版本实际支持的 `convert-ruleset` 命令和参数（包括 MRS→文本的能力），将其锁定并添加往返测试；不能把网上的示例命令当作已执行验证的事实。对所有可配对的分类比较其规范化内容；至少必须对 CN 两类每次进行完整检查。

### 4.2 Domain provider 转换表

Mihomo `behavior: domain` 的通配符语义与其 `DOMAIN-WILDCARD` 路由规则并不相同。不要将二者混为一谈。

| 上游 domain provider 条目 | Loon 输出 | 要求 |
|---|---|---|
| `example.com` | `DOMAIN,example.com` | 仅完整域名；不匹配子域名 |
| `+.example.com` | `DOMAIN-SUFFIX,example.com` | 根域名及任意层级子域名；必须按标签边界匹配 |
| `.example.com` | `DOMAIN-WILDCARD,*.example.com`（需确认语义） | 只匹配子域名，不匹配根域名；依赖 Loon build 1008+，必须验证 |
| `*.example.com` | 不直接转换 | Mihomo provider 的 `*` 只匹配一个标签，而 Loon glob 的 `*` 可跨点号；直接转换会扩大范围 |
| `*.*.example.com`、中间标签通配、其他复杂模式 | 不直接转换 | 仅在能证明等价、具有测试且支持目标版本时实现；否则报告 unsupported |

Loon `DOMAIN-WILDCARD` 自 build 1008 起可用。常规输出应尽量只使用 `DOMAIN` 与 `DOMAIN-SUFFIX`；不能把裸域名全部改成后缀规则，也不能把前导 `+.`、`.`、`*.` 一律去掉。

若存在 `behavior: classical` 的输入，应单独解析明确的类型。`DOMAIN`、`DOMAIN-SUFFIX`、`DOMAIN-KEYWORD` 在语义验证后原样转换；正则、逻辑规则、未知字段或无法等价的通配符不得冒充简单域名规则。禁止将 domain provider 文本与 classical 文本混合解析。不要把正则直接当作 Loon URL 正则或关键词。

只做已证明不改变语义的标准化：空行/合法注释清理、大小写规范、重复项删除；IDN、Punycode、尾随点等边界按所选 Mihomo 和 Loon 规范处理并测试，不明情况失败或记录。必须支持单标签后缀（例如上游确实包含的顶级域名）；不能擅自添加 `DOMAIN-SUFFIX,cn`、任何 `.com` 后缀或其他经验规则。即便上游有全局宽泛规则，也应保留原样或触发人工审核，不能暗中修正上游。

## 5. GeoIP 转换

使用 Python `ipaddress.ip_network(..., strict=True)` 解析 CIDR；不接受主机位不为零、损坏前缀、未知字段或缺少前缀长度的数据，不静默扩大地址范围。明确按 IPv4/IPv6 分类。

| 上游 CIDR（示例为文档保留地址） | Loon 默认版本 |
|---|---|
| `192.0.2.0/24` | `IP-CIDR,192.0.2.0/24` |
| `2001:db8::/32` | `IP-CIDR6,2001:db8::/32` |

默认生成 `cn.list` 时不添加 `no-resolve`。其用途是在域名规则未命中后允许 Loon 对目标域名解析 DNS，再按照 IP 地址判断是否匹配。另生成 `cn-no-resolve.list`，每条 IP 规则末尾附 `,no-resolve`，供只希望匹配已经是 IP 地址的目标的用户选择。同样的双版本机制适用于其他纯 IP 分类。

两版本的 IP 集合必须完全相同，唯一语义差异应为是否允许 DNS 解析。不要把 `geoip-cn` 简化为 `GEOIP,CN`：Loon 自用 MMDB 可能与 MetaCubeX 的地址范围不同。不得用 `IP-ASN`、外部 GeoIP 数据、IPv4-only 数据或 `geo-lite` 替代完整 CN。

允许使用 `collapse_addresses` 分别对 IPv4 和 IPv6 做精确聚合，但默认仅规范化和去重即可，避免不必要的行数变化。不得近似聚合、扩大地址集合或遗漏 IPv6。

## 6. 正确性验证（必做）

### 6.1 全量 CN 域名校验

- 必须存在且非空：完整 `geo/geosite/cn.list` 或可解码的 `cn.mrs`，以及最终的 Loon `geo/geosite/cn.list`。CN 输入与输出不可转换项均为零；当上游同时发布文本与 MRS 时，两者必须经独立检查匹配语义一致。
- 建立独立的验证器（不直接复用转换器的类型映射当作 oracle）。从源解析出精确域名集合、包含根域名的后缀集合、仅子域名匹配及其他模式；再从 Loon 产物反向解析。对简单精确/后缀匹配做全量集合或规范化 trie 比较，必要时消除可证明的冗余。确认没有缺失或新增匹配。仅行数对比、哈希对比或抽样不算充分证明。
- 使用 fixture 对精确域名测试其本身及任意子域名；对后缀测试本身、一级、多级子域名及相似但不相干的域名。例如 `notexample.com`、`example.com.evil.test` 必须不因 `example.com` 后缀规则被匹配。对前导点、单层 wildcard、多层 wildcard、单标签后缀、IDN、大小写、重复项、CRLF、非法格式建立用例。
- 以实际 CN 源数据选取有代表性的域名及边界样本，用 Mihomo 原生 domain matcher 或其官方可验证的匹配接口做差分测试；测试在本地进行，不向真实网站发起请求。将相似域名的期望结果由整份上游规则判定，因为其他上游条目也可能匹配它们。
- 监控常用国内服务域名（如 `baidu.com`、`qq.com`、`taobao.com`、`bilibili.com`）及代表性非 CN 域名的匹配变化。结果以固定上游快照为准，出现异常应报告并人工审核；不能通过手写例外修改上游集合。

### 6.2 全量 CN IP 校验

- 完整 `geo/geoip/cn` 必须存在、非空、同时包含 IPv4 和 IPv6；不得使用 lite 分类代替。
- 独立解析上游 CIDR 与 Loon 输出，按地址族分别将网络转换为整数闭区间，排序、合并重叠或相邻区间，比较规范化区间序列。必须满足 `source \ output = ∅` 且 `output \ source = ∅`。使用任意精度整数处理 IPv6；不逐个枚举地址。
- 对 MRS 解码结果与文本源使用相同的集合比较；对默认与 no-resolve 版本再次做全量集合等价验证，并验证每行的 flag。
- 测试 `/32`、`/128`、重叠、重复、相邻/非相邻网段、网段首尾及边界外地址、IPv4-mapped IPv6（按地址族明确处理）、非法前缀和空输入。公开报告 IPv4/IPv6 各自的原始 CIDR 数、输出 CIDR 数和总覆盖地址数。

### 6.3 全库检查和发布门槛

- 所有源文件必须出现在 manifest 中；Mihomo 镜像与源文件 SHA256 一致。Loon 输出逐行做格式校验，无空文件、未知类型、错误策略字段或意外 flags。生成物路径必须唯一。
- CN 任一规则缺失、解析错误、语义不等价、出现未知匹配方式、缺少应有地址族、MRS 无法验证，一律终止整个发布。保留已有快照，不允许 `continue` 后发布残缺 CN。
- 其他分类如果不能无损转换，仍可保留其原始 Mihomo 镜像；在 `unsupported.json` 写明分类、源路径、规则位置、内容、原因及所需最低 Loon 版本，不发布该分类的部分转换列表。若此前已有可用 Loon 列表，本次变成不支持或意外缺失，默认阻止发布并要求人工审核，避免订阅悄悄失效。
- 和上次成功发布的 manifest 比较 CN 规则数、IPv4/IPv6 覆盖量、分类总数及删除分类清单。默认阈值可配置：CN 规范化域名规则数或任一地址族覆盖量相对变化超过 10%，或全库分类数减少超过 10%，则需人工审核。阈值只是异常报警，不能替代集合等价验证。
- 确认确属上游变化后，可通过手动 workflow input 对指定 SHA 放行数量变化或删除；不得绕过解析、匹配等价、源校验或 CN 完整性检查。首次没有基准时执行其余全部检查，记录初始基准，不制造历史数据。
- GitHub runner 没有 Loon iOS 内核。自动测试应明确标注为基于规范的验证，而不是 Loon 真机测试。README 给出首次部署时的真机导入、规则数量核对、DNS/IP 匹配记录及两种 IP 订阅模式的手工测试步骤，不声称已经在 Loon 真机通过。

## 7. GitHub Actions 与可靠发布

实现 `.github/workflows/update.yml`：

- 每周一北京时间 08:17（UTC 周一 00:17，cron `17 0 * * 1`）更新；支持 `workflow_dispatch` 手动触发。GitHub 调度为尽力而为，并非精确到分钟。
- 工作流顺序：checkout 自己的仓库 → 获取固定上游 SHA → 验证源校验文件 → 下载/准备锁定版本的 Mihomo CLI（如需要，核验官方校验值）→ 单元测试 → staging 镜像和转换 → 全量验证 → 生成报告 → 比较 Git diff → 通过后一次 commit/push。
- 自动化使用默认 `GITHUB_TOKEN`，发布 job 仅需 `contents: write`；其余测试 job `contents: read`。不得将可写 token 暴露给 pull request 或不受信任代码；同步 workflow 仅在默认分支运行。Actions 依赖固定到已验证的完整 commit SHA，注明对应版本，不使用不固定的第三方脚本。
- 使用 workflow concurrency（`cancel-in-progress: false`）防止同时发布，设置超时、有限重试与网络错误处理。任一必需步骤失败不得 push。禁止 force push；遇到远端分支发生变化，重新同步并验证或安全退出。
- 只提交指定 `rules/` 生成物及必要的生成报告，不能将上游源码、工作目录、token、CLI 二进制或随机日志提交。无内容变化时不重复 commit。若上游仅 SHA 变化而数据未变，允许为可追溯性更新 manifest；同一 SHA 重跑必须字节一致。
- 成功后一个 commit 同时更新 Mihomo 和 Loon 规则，保持两者一致。确认是上游真实删除的分类后才删除旧文件；记录迁移/删除信息。运行失败上传诊断报告 artifact，并在 Actions job summary 显示具体原因；不会替换线上上次成功规则。使用 `GITHUB_STEP_SUMMARY` 显示源 SHA、分类数、CN 统计和验证结论。
- README 说明 GitHub 的 workflow 权限、默认分支保护、公共仓库定时 workflow 长期不活跃可能被禁用等运维事项。提供手动运行方式与回滚至上次成功生成物的方法。不要为绕过分支保护自动申请 PAT 或关闭保护。

另外实现 `.github/workflows/test.yml`：push/PR 时只运行离线 fixture 单测和可重复的集成检查，不写仓库、不发布；真实上游的同步测试在更新 workflow 中完成。

## 8. Manifest 与可追溯性

`rules/manifest.json` 使用稳定 JSON 格式，包含 schema_version、上游仓库/分支/commit SHA、工具版本、每个分类源路径与 SHA256、镜像路径与 SHA256、Loon 路径与 SHA256、输入/输出计数、转换状态、必要最低 Loon build、CN 语义校验结果。GeoIP 分别记录两个地址族覆盖量，IPv6 巨大整数使用十进制字符串。`rules/unsupported.json` 即使为空也生成合法 JSON。

源版本时间可用上游 commit 时间；不要使用当前运行时间破坏幂等性。运行时间、日志、临时采样统计可留在 Actions summary/artifact。README 必须说明：正确性指与指定上游快照等价，不代表上游地理归属绝对正确，也不能保证不同内核的 DNS、嗅探与策略优先级在所有配置中完全一致。

## 9. README 和使用示例

README 用中文（技术术语保留英文），解释项目、数据来源、更新频率、支持范围、兼容性及限制，提供稳定 raw URL。示例仓库 owner/repo 应从实际 Git remote 获取或使用显式占位符，不能虚构已部署仓库。

Mihomo 示例（将 `OWNER/REPO` 替换成实际仓库）：

```yaml
rule-providers:
  geosite-cn:
    type: http
    behavior: domain
    format: mrs
    interval: 86400
    path: ./ruleset/geosite-cn.mrs
    url: https://raw.githubusercontent.com/OWNER/REPO/main/rules/mihomo/geo/geosite/cn.mrs
  geoip-cn:
    type: http
    behavior: ipcidr
    format: mrs
    interval: 86400
    path: ./ruleset/geoip-cn.mrs
    url: https://raw.githubusercontent.com/OWNER/REPO/main/rules/mihomo/geo/geoip/cn.mrs
```

Loon 示例（示例仅展示 CN 两个订阅，不是一份完整路由配置）：

```ini
[Remote Rule]
https://raw.githubusercontent.com/OWNER/REPO/main/rules/loon/geo/geosite/cn.list,policy=DIRECT,tag=GeoSite-CN,enabled=true
https://raw.githubusercontent.com/OWNER/REPO/main/rules/loon/geo/geoip/cn.list,policy=DIRECT,tag=GeoIP-CN,enabled=true
```

`geoip/cn-no-resolve.list` 是可选替代项，不应与默认 `cn.list` 同时订阅以期禁止 DNS 查询；后者仍可能触发解析。两个客户端应将更具体的用户例外规则置于适当优先级，避免广义 CN 分类覆盖需要单独处理的规则。Loon 的本地、插件、远程订阅优先级及域名/IP 两阶段匹配与 Mihomo 的规则顺序可能不同；不能宣称只靠列表等价就能保证两端最终路由完全一致。示例策略名称由用户自己选择。

许可证：检查上游 GPL-3.0 及其各数据来源的具体许可证和再分发要求，保留授权文本、原始版权声明及来源引用，说明哪些产物经过转换；提供生成源码和可复现流程。默认采用兼容上游的授权方式，勿将上游规则重新标记为无条件公有领域或随意套用 MIT。

## 10. 本地开发与完成标准

提供 README 中实际可执行的 CLI，例如以下接口（实现可调整，但须同步文档）：

```bash
python -m unittest discover -s tests -v
python scripts/sync.py --dry-run
python scripts/sync.py --source-dir /path/to/meta-checkout --output-dir /tmp/rules
python scripts/validate.py --source-dir /path/to/meta-checkout --output-dir /tmp/rules
```

`--dry-run` 不修改发布目录、不 commit、不 push；本地指定 source-dir 时不需网络即可使用 fixture/已准备的 Mihomo 工具测试。生产发布只能由经过验证的同步流程执行。所有校验失败须返回非零退出码；空数据、下载错误、损坏文件、部分转换等不应被吞掉。

完成前逐项确认：

- [ ] 已阅读实际上游目录和官方文档，并核实工具版本/命令。
- [ ] 初次完整同步能生成原样 Mihomo 镜像与 Loon 列表。
- [ ] CN 域名全量语义等价、MRS/文本一致性及边界测试通过。
- [ ] CN IPv4/IPv6 全量区间等价、两个 DNS 模式验证通过。
- [ ] 非 CN 不支持项可追溯，未发布任何被误标为完整的部分规则。
- [ ] 源下载失败、CN 解析失败、突变、重复运行、文件删除等场景有自动化测试；失败不会破坏已有产物。
- [ ] 同一快照重复运行，生成物字节一致。
- [ ] 每周更新与手动更新 workflow 均已实现；PR 测试无发布权限。
- [ ] README、实际命令、配置示例和许可证声明齐全。

最终给仓库维护者汇报已完成的实现、实际运行的测试及结果、首次同步的统计、尚不支持的匹配类型，以及仍需在 GitHub 或 Loon 真机上完成的验证。若环境无法访问上游或运行官方 CLI，不得声称已完成真实数据验证；用本地 fixture 做尽可能完整的测试，列出阻塞项，并提供明确的后续验证命令。不要自行创建或推送远程仓库，除非用户另行明确要求。


## Final Notes

1. 对于Mihomo规则的`meta`分支，仅保留`.list`格式的规则，不要保留`.mrs`和`.yaml`格式的规则文件。
2. 对于生成的Singbox规则文件，同时保留`.json`和`.srs`格式的规则文件。
3. Agent可以自行下载程序的二进制文件，进行规则的转换和验证。