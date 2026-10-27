# OLSRv2 资料库

收集日期：2026-10-27。研究对象是 OLSRv2 及其运行所需的协议环境，不只讨论路径计算，也不把它当成包含无线波形和应用业务的完整战术数据链。

先读 [OLSRv2 技术详解](olsrv2-technical-guide.md)：从平台与接口、无线承载、地址与时间、启动和邻居发现，到消息编码、业务通信、移动恢复、安全、多接口及扩展。文中分别标注规范、可选能力、外部功能和解释性推导。

## 本地内容

- `rfc/`：27 份官方 RFC 的完整 TXT 原文。
- `registry/`：IANA MANET 注册表、相关 RFC 状态/更新关系、相关勘误。
- `implementations/`：OONF/olsrd2 固定提交源码归档、提交信息、README 和许可证。
- [sources.json](sources.json)：每项来源 URL、下载时间、字节数、SHA-256，以及失败下载记录。

原文保留版权与许可说明；本目录的中文介绍是带来源定位的技术归纳，不是修改过的 RFC。资料和实现均未编译或运行。本次也没有执行项目测试或仿真。

## 核心规范与阅读顺序

`PS` 表示 Proposed Standard，`I` 表示 Informational，`E` 表示 Experimental。标准轨文档不能笼统称为已经成为 Internet Standard；可选扩展也不能当成基础协议必备功能。精确标题、日期和更新关系见 [元数据](registry/rfc-metadata.json)。

| 文档 | 状态 | 阅读目的 | 本地原文 | 官方入口 |
| --- | --- | --- | --- | --- |
| RFC 2501 | I | MANET 特点、评价指标与适用条件 | [TXT](rfc/rfc2501.txt) | [RFC Editor](https://www.rfc-editor.org/info/rfc2501/) |
| RFC 7181 | PS | OLSRv2 核心流程、信息库、TC、MPR 和路由 | [TXT](rfc/rfc7181.txt) | [RFC Editor](https://www.rfc-editor.org/info/rfc7181/) |
| RFC 6130 | PS | NHDP：HELLO、邻居与双向链路发现 | [TXT](rfc/rfc6130.txt) | [RFC Editor](https://www.rfc-editor.org/info/rfc6130/) |
| RFC 5444 | PS | Packet、Message、地址块和 TLV 的二进制语法 | [TXT](rfc/rfc5444.txt) | [RFC Editor](https://www.rfc-editor.org/info/rfc5444/) |
| RFC 5497 | PS | 时间间隔、有效期及多值时间编码 | [TXT](rfc/rfc5497.txt) | [RFC Editor](https://www.rfc-editor.org/info/rfc5497/) |
| RFC 5498 | PS | UDP 端口、IP 协议号和链路本地多播组 | [TXT](rfc/rfc5498.txt) | [RFC Editor](https://www.rfc-editor.org/info/rfc5498/) |
| RFC 5148 | I | 周期、触发与转发消息的 jitter | [TXT](rfc/rfc5148.txt) | [RFC Editor](https://www.rfc-editor.org/info/rfc5148/) |
| RFC 5889 | I | 连接关系动态变化时的 IP 地址/前缀模型 | [TXT](rfc/rfc5889.txt) | [RFC Editor](https://www.rfc-editor.org/info/rfc5889/) |

## 更新、编码兼容与安全

| 文档 | 状态 | 阅读目的 | 本地原文 | 官方入口 |
| --- | --- | --- | --- | --- |
| RFC 7182 | PS | ICV 和 TIMESTAMP TLV | [TXT](rfc/rfc7182.txt) | [RFC Editor](https://www.rfc-editor.org/info/rfc7182/) |
| RFC 7183 | PS | NHDP/OLSRv2 完整性与重放保护 | [TXT](rfc/rfc7183.txt) | [RFC Editor](https://www.rfc-editor.org/info/rfc7183/) |
| RFC 7185 | I | 为什么使用方向性度量、度量与 MPR 的关系 | [TXT](rfc/rfc7185.txt) | [RFC Editor](https://www.rfc-editor.org/info/rfc7185/) |
| RFC 7186 | I | NHDP 安全威胁分析 | [TXT](rfc/rfc7186.txt) | [RFC Editor](https://www.rfc-editor.org/info/rfc7186/) |
| RFC 7187 | PS | Routing MPR 选择的可选优化 | [TXT](rfc/rfc7187.txt) | [RFC Editor](https://www.rfc-editor.org/info/rfc7187/) |
| RFC 7188 | PS | NHDP/OLSRv2 的扩展 TLV 处理 | [TXT](rfc/rfc7188.txt) | [RFC Editor](https://www.rfc-editor.org/info/rfc7188/) |
| RFC 7466 | PS | 暂时质量下降时保留二跳信息的优化 | [TXT](rfc/rfc7466.txt) | [RFC Editor](https://www.rfc-editor.org/info/rfc7466/) |
| RFC 7631 | PS | 通用报文的 TLV 命名和注册组织 | [TXT](rfc/rfc7631.txt) | [RFC Editor](https://www.rfc-editor.org/info/rfc7631/) |
| RFC 8116 | I | OLSRv2 安全威胁分析 | [TXT](rfc/rfc8116.txt) | [RFC Editor](https://www.rfc-editor.org/info/rfc8116/) |
| RFC 8245 | PS | 通用消息格式与复用器的使用规则 | [TXT](rfc/rfc8245.txt) | [RFC Editor](https://www.rfc-editor.org/info/rfc8245/) |

## 配套能力、管理与历史对照

| 文档 | 状态 | 阅读目的 | 本地原文 | 官方入口 |
| --- | --- | --- | --- | --- |
| RFC 6621 | E | SMF：独立的 MANET 多播转发框架 | [TXT](rfc/rfc6621.txt) | [RFC Editor](https://www.rfc-editor.org/info/rfc6621/) |
| RFC 7722 | E | 多拓扑扩展，非默认能力 | [TXT](rfc/rfc7722.txt) | [RFC Editor](https://www.rfc-editor.org/info/rfc7722/) |
| RFC 7779 | E | Directional Airtime Metric，含具体测量和更新过程 | [TXT](rfc/rfc7779.txt) | [RFC Editor](https://www.rfc-editor.org/info/rfc7779/) |
| RFC 7985 | I | SMF 安全威胁，亦更新 NHDP 威胁文档的相关分析 | [TXT](rfc/rfc7985.txt) | [RFC Editor](https://www.rfc-editor.org/info/rfc7985/) |
| RFC 8175 | PS | DLEP：无线设备与路由器之间的辅助信息接口 | [TXT](rfc/rfc8175.txt) | [RFC Editor](https://www.rfc-editor.org/info/rfc8175/) |
| RFC 7184 | PS | OLSRv2 管理对象 | [TXT](rfc/rfc7184.txt) | [RFC Editor](https://www.rfc-editor.org/info/rfc7184/) |
| RFC 6779 | PS，已被取代 | 旧版 NHDP 管理对象，保留作对照 | [TXT](rfc/rfc6779.txt) | [RFC Editor](https://www.rfc-editor.org/info/rfc6779/) |
| RFC 7939 | PS | 取代 RFC 6779，反映二跳保留等变化 | [TXT](rfc/rfc7939.txt) | [RFC Editor](https://www.rfc-editor.org/info/rfc7939/) |
| RFC 3626 | E | OLSRv1 历史对照，不能把其报文直接作为 v2 | [TXT](rfc/rfc3626.txt) | [RFC Editor](https://www.rfc-editor.org/info/rfc3626/) |

## 字段注册表、标准状态与勘误

| 文件 | 来源与处理 |
| --- | --- |
| [manet-parameters.xml](registry/manet-parameters.xml) | [IANA 官方注册表](https://www.iana.org/assignments/manet-parameters/manet-parameters.xhtml)，保存原始 XML |
| [rfc-metadata.json](registry/rfc-metadata.json) | 从 [RFC 官方索引](https://www.rfc-editor.org/rfc/rfc-index.xml)提取本次 27 份文档的标题、日期、状态和更新关系；没有保留无关的全量索引 |
| [errata.json](registry/errata.json) | 从 [RFC Editor 全量勘误](https://www.rfc-editor.org/errata.json)筛选本次文档相关的 32 条记录，保留每条原始字段和状态 |

筛选产生的文件明确记录为 `downloaded-and-filtered`；`sources.json` 同时保存原始响应和筛选结果的字节数/摘要。它们是采集时的快照，不是未来自动更新的注册表。

关键勘误已经在技术介绍附录 A 列出，包括按接口维护包序号、示例长度、多值时间长度和 originator 变更。复现时不能只抄 RFC 附录中的代码或图例而不检查勘误。

## 参考实现

OONF/olsrd2 上游：[OLSR/OONF](https://github.com/OLSR/OONF)。本次固定提交为 `477e716110ee210f9ce03a75ecacd55a06fd600f`，避免以后上游分支变化导致参考版本不明。

- [源码归档](implementations/oonf-477e716110ee210f9ce03a75ecacd55a06fd600f.tar.gz)：包含 RFC 5444、NHDP、OLSRv2、DLEP 等模块，以及上游自身的其他目录。
- [提交信息](implementations/oonf-commit.json)：来自 GitHub 官方 API。
- [上游 README](implementations/oonf-README.md)：安装与目录介绍；其中命令本次未执行。
- [上游许可证](implementations/oonf-LICENSE)：与快照对应，归档也保留原有版权说明。

OONF 是实现参考，不替代 RFC；本次未审计其全部扩展覆盖、编译状态或互操作性。

## 下载限制与后续资料缺口

1. 尝试下载的 RFC PDF 端点返回 HTTP 404；27 份 RFC 的完整 TXT 均已保存，因此核心原文并未缺失。没有把网页错误响应保存成 PDF。具体失败 URL 在 `sources.json` 中。
2. NRL 的 [OLSR 页面](https://www.nrl.navy.mil/Our-Work/Areas-of-Research/Information-Technology/NCS/OLSR/)和 [SMF 页面](https://www.nrl.navy.mil/Our-Work/Areas-of-Research/Information-Technology/NCS/SMF/)在直接下载时返回 HTTP 403，未作为本地原文归档；对应 RFC 已收集。NRL OLSR 页面讨论的经典实现主要对应 v1，不冒充 v2 参考代码。
3. 本目录聚焦 OLSRv2 及直接相关规范，没有声称收齐所有传递引用的 IP、UDP、TCP、密码算法或无线 MAC 标准，也没有某种专有战术无线电的完整技术手册。
4. 尚需在具体系统选型时确定无线承载、地址配置、业务格式、可靠性、组通信和度量配置；这属于协议边界与部署选择，不是把猜测写进 OLSRv2 规范。
