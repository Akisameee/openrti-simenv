# Link16 组网资料与流程核对

整理日期：2026-10-22。范围为公开资料中的经典 JTIDS/MIDS 网络；涉及具体终端版本、外部时间参考或动态网络管理时，另行标注。本文只整理资料，不修改协议或配置。

## 1. 资料索引与使用范围

| 编号 | 资料、位置 | 可用范围 | 不应据此推定 |
| --- | --- | --- | --- |
| S1 | **SISO-STD-002-2021, Standard for Link 16 Simulation, Version 2.0**；[项目原文](siso-std-002-2021_link_16.pdf)、[发布方 PDF](https://cdn.ymaws.com/www.sisostandards.org/resource/resmgr/standards_products/siso-std-002-2021_link_16.pdf) | 术语见 p.14–17；网络计划与时隙见 §4.1 p.20；同步保真度见 §4.1.4 p.27–28；封装、通用字与示例见 Table 9、附录 A/B | 仿真互操作字段不等于真实无线报文字段；该标准没有给出完整 MIL-STD-6016 业务字段字典 |
| S2 | **Northrop Grumman, Understanding Voice and Data Link Networking**, December 2014, document 135-02-005；[本地 PDF](Understanding_VoiceData_Link_Networking.pdf)、[公开镜像 PDF](https://defense.info/wp-content/uploads/2018/11/Understanding_VoiceData_Link_Networking.pdf) | 组网主参考：Chapter 2 p.2-61–2-67（PDF p.82–88）；消息用途见 Fig.2-4 p.2-9–2-10（PDF p.30–31） | 是厂商公开说明书，不能替代终端规范；其中终端限制和历史实现不应推广为所有 Link16 版本 |
| S3 | **Viasat / James Quistorf, MIDS-LVT LINK-16 Introduction**, IDLS 2006；[本地 PDF](viasat_quistorf.pdf)、[会议原文](https://idlsocweb.org/Documents/Symposiums/IDLS2006/viasat_quistorf.pdf) | PDF p.5：J0.0、RTT、PPLI；p.8–9：时隙、Set/Index/RRN；p.12–13：时间质量与 RTT；p.21：初始化条件 | 是概览讲义，没有完整 J 字段偏移、入网判定阈值和重试算法 |
| S4 | **Ersatz-MIL-STD-6016**；[本地索引](ersatz-mil-std-6016/link16-reference.html)、[本地 schema](ersatz-mil-std-6016/link16-schema.json)、[仓库](https://github.com/liotier/Ersatz-MIL-STD-6016)、[在线索引](https://liotier.github.io/Ersatz-MIL-STD-6016/link16-reference.html)、[本次核对的 schema](https://github.com/liotier/Ersatz-MIL-STD-6016/blob/8a55abe09097a2889f515a977c5f0873069907e5/link16-schema.json) | 资料导航、消息名称、来源线索及置信度；快照 `8a55abe09097a2889f515a977c5f0873069907e5` | 二次整理不等于标准；`MEDIUM` 不表示所有字段都已知，`STUB` 只确认有限名称/用途 |
| S5 | **Robertson & Ross, Extending the Wireshark Network Protocol Analyser to Decode Link 16 Tactical Data Link Messages**, DSTO-TN-1257, January 2014；[本地 PDF](DSTO-TN-1257.pdf)、[作者副本](https://willrobertson.id.au/resources/wireshark/DSTO-TN-1257.pdf)、[仓库副本](https://github.com/liotier/Ersatz-MIL-STD-6016/blob/8a55abe09097a2889f515a977c5f0873069907e5/sources/DSTO-TN-1257.pdf) | 仿真封装和分析器；附录 A 的参考抓包，正文 p.11–12（PDF p.19–20）展示 J2.2 I/E0/C1 示例 | 不是 UAS ISR 组网研究，也不是完整 J2.2 字段字典；一个抓包不能规定所有合法字组合 |
| S6 | **Robertson, Ross & Robbie, Open Source Analyzer for SISO-J Tactical Data Link Simulation**, SimTecT 2010；[本地 PDF](SimTecT2010-64.pdf)、[作者发布的 PDF](https://pross.sdf.org/simtect2010-64.pdf)、[作者书目](https://pross.sdf.org/publications.html) | §4–5、§9.1：区分 J 消息与 SISO-J/SIMPLE 包装，说明分析器能力边界 | 不是完整 Link16 组网模型；文章明确未实现 J 消息业务内容的深度解析 |
| S7 | **Clinton W. Stinson, Internet Protocol (IP) Over Link-16**, AFIT/GCE/ENG/03-04, March 2003；[本地 PDF](AFIT-IP-Over-Link16.pdf)、[AFIT 原始书目](https://scholar.afit.edu/etd/4196/)、[PDF 副本](https://github.com/liotier/Ersatz-MIL-STD-6016/blob/8a55abe09097a2889f515a977c5f0873069907e5/sources/AFIT-IP-Over-Link16.pdf) | IPv6/IPsec 承载及 OPNET 性能模型的研究背景 | IP 承载方案不是基础 Link16 入网的必需步骤，也不是现行终端规范 |
| S8 | **Wireshark Link16 dissector**；[本地源码](wireshark/packet-link16.c)、[配套头文件](wireshark/packet-link16.h)、[上游源码](https://github.com/wireshark/wireshark/blob/8156dd0d9456b78b1e3a239b364bed8ceeec82e4/epan/dissectors/packet-link16.c) | 消息/NPG 名称与通用字识别的实现参考 | 名称表和通用解析器不能补全未知业务位布局 |

S2 是厂商原文的镜像，已核对封面、版本及章节。此前 `afahc.ro` 引用返回 404，以上述可访问副本替代。2026-10-23 保留已有 SISO/Northrop 文件，补齐上述本地资料；下载来源及版本见第 7 节。

**引用校正：** S4 README 把 S5 称为 “An Analysis of Link 16 for UAS ISR Missions”，把 S6 称为 “Simulation of Link 16 Protocol”；这与实际 PDF 标题不符。本表以 PDF 封面和作者书目为准。

## 2. 真实网络的主要过程

以下是经典相对时间网络的概括，不是要求所有终端执行相同报文序列。

| 阶段 | 已确认的行为 | 主要依据 |
| --- | --- | --- |
| 预规划、初始化 | 终端预先装载网络计划、站号、NPG/Net、收发时隙等参数，并具备时间初估和所需安全配置。时隙不必等到入网后才由 NTR 分配 | S1 §4.1；S3 p.21 |
| 寻找时间参考 | NTR 提供网络时间；配置为 IEJU 或相关入网支援角色的终端也可发送 J0.0，帮助其覆盖范围内的终端 | S3 p.5；S1 IEJU 术语 |
| 粗同步 | 接收 J0.0，修正时间初估；接收时刻仍包含传播影响，尚不能把正常数据发送能力视为已具备 | S2 p.2-63–2-64 |
| 精同步 | 主动方式交换 RTT；被动方式结合收到的 PPLI、自身位置及到达时间校时。同步误差和工作模式决定正常发送能力 | S2 p.2-65–2-67；S3 p.12–13 |
| 持续参与 | 按已分配资源收发，周期发布 PPLI，并维护时间质量；需要时再执行动态分配、连通性或中继管理 | S3 p.5、p.9、p.12；S2 Fig.2-4 |

```mermaid
flowchart LR
    A[装载网络计划与初值] --> B[监听 J0.0]
    B --> C[粗同步]
    C --> D[RTT 主动校时]
    C --> E[PPLI 等被动观测]
    D --> F[精同步与持续维护]
    E --> F
    F --> G[按分配资源和工作模式参与]
```

被动同步不表示自动解除无线电静默。外部时间参考 ETR/GPS 方式也存在，不能把上图的相对时间路径当作所有终端的唯一实现。具体误差阈值、RTT 次数及失同步行为需要相应终端规范，本文不编造统一常数。

## 3. 时隙、NPG、Net 与管理角色

- **NTR 与网络管理不是同一项职能。** 将它们部署在同一平台，并不表示入网广播必须承担全部资源管理；角色分别见 S2 p.2-62–2-63。
- **NPG 按通信功能组织资源，Net Number 区分对应的跳频/编码通道。** 不应将两者当成节点 UID、IP 子网或当前项目的固定频段编号。定义见 S1 p.14–17，波形关系见 S2 p.2-19–2-20。
- **典型时间结构：** 一槽 7.8125 ms，一帧 12 s，一 epoch 12.8 min；时间槽块由 Set/Index/RRN 描述。见 S3 p.8–9。不要混用资料中的 frame 内起始索引与 epoch 内槽编号。
- **资源接入有不同模式。** S2 p.2-61 列出 Dedicated Access、Contention Access、Time Slot Reallocation；固定预规划网络不必在每次入网时执行动态分配。

## 4. 消息用途与证据边界

| 消息或操作 | 公开资料确认的用途 | 是否是当前简化闭环已实现的运行行为 |
| --- | --- | --- |
| J0.0 | 初始入网/取得时间参考 | 是，但业务位布局为项目定义，且不校时 |
| RTT-A / RTT-B / RTT Reply | 主动精同步与维护；独立于 J0.2 | 否 |
| J2.x PPLI | 参与者身份、位置及状态发布，也可支持被动同步 | 仅接入项目 J2.2 的位置发布与记录 |
| J0.2 | 网络时间更新 | 否，仅定义结构 |
| J0.3 / J0.7 | 动态时隙分配 / 时隙再分配 | J0.3 仅定义结构；J0.7 未实现 |
| J0.4 / J0.5 | 无线中继控制 / 再发布中继 | 否 |
| J1.0 / J1.1 / J1.2 / J1.4 | 连通性查询、报告、路由/中继目的地控制、通信对象质量报告 | J1.0/J1.1/J1.4 仅定义结构；J1.2 未实现 |

用途依据：S3 p.4–5；较细的管理功能见 S2 Fig.2-4 p.2-9–2-10。上述表不是必经握手顺序，也不能推出 Link16 必须先像 IP 网络一样生成全局路由表。反过来，把 Link16 概括为完全没有路由或中继管理同样不准确。

S4 的 J0.0 标为 MEDIUM，但 `fields=[]`、字数未知；J0.2/J0.3/J1.0/J1.1/J1.4 都是 STUB。S5 的示例只支持所示 J2.2 字组合。它们不能给当前 XML 的时间字段、业务 offset、枚举映射及未知值补上标准依据。

## 5. SISO 流程与本项目的边界

S1 §4.1.4 分别规定不模拟同步、低保真同步和使用 RTT 的中保真同步。低保真可以省略 RTT 并简化状态转换；这种仿真捷径不能倒推为真实终端收到 J0.0 就完成精同步。

SISO-J 的仿真头及 Network Synchronization ID 属于模拟器间互操作。S6 §4 明确区分包装协议与 J 消息；本项目继续保持既定边界：外层只处理物理传输，协议判断依赖 payload 和本地观测，不恢复已删除的仿真头或特权时间元数据。

| 对照项 | 当前项目 |
| --- | --- |
| 网络计划 | 已有每队固定 UID 循环表；未表达完整 NPG/Net、Set/Index/RRN 或收发用途 |
| 本地时钟 | RTI 时间加固定偏差，当前假定初始同步，无漂移、校时或同步质量估计 |
| 入网 | 仅接受配置 NTR 的有效项目 J0.0，直接 `WAITING_ENTRY -> ACTIVE`；未支持 IEJU |
| 正常位置业务 | ACTIVE 后周期发布 J2.2；本地 participants 记录收到的位置报告，不证明反向可达 |
| 入网槽 | NTR 使用普通 UID 槽并连续提交两帧，未建模真实 A-0-6 入网资源、搜索窗口或消息对规则 |
| 后续功能 | 未接入 RTT、被动校时、动态分配、中继及同步丢失恢复 |

因此当前实现可称为“初始时钟同步假设下的固定网络准入与位置发布”。它尚不构成真实精同步模型，也不声明满足某个完整的 SISO TSA 等级。

## 6. 下一轮设计之前仍需明确的内容

1. 采用哪类终端和时间基准：经典 NTR 相对时间，还是 ETR；是否保留初始同步假设。
2. 如何表示本机收发资源和 NPG/Net，怎样区分入网、RTT、PPLI 的用途；不将全局 Unit 真值作为协议输入。
3. 需要到何种校时精度；当前 HLA 交付时刻带有 lookahead 约束，不能直接当作精确物理到达时间。
4. 公开资料未确认的 J/RTT 字段、偏移、状态阈值和配对规则继续显式标为项目定义，不能用猜测冒充标准。

以上是资料缺口和设计问题，不是新增实施计划。本轮未修改运行代码或配置，未执行测试或仿真。

## 7. 本地下载记录（2026-10-23）

| 新增资料 | 页数或版本 | 下载来源 |
| --- | --- | --- |
| [viasat_quistorf.pdf](viasat_quistorf.pdf) | 35 页 | S3 会议原站 |
| [DSTO-TN-1257.pdf](DSTO-TN-1257.pdf) | 41 页 | S5 作者副本 |
| [SimTecT2010-64.pdf](SimTecT2010-64.pdf) | 4 页 | S6 作者发布站点 |
| [AFIT-IP-Over-Link16.pdf](AFIT-IP-Over-Link16.pdf) | 87 页 | S7 的 Ersatz 固定版本副本；AFIT 原站下载接口返回 HTTP 403 |
| [Ersatz HTML](ersatz-mil-std-6016/link16-reference.html)、[JSON](ersatz-mil-std-6016/link16-schema.json)、[README](ersatz-mil-std-6016/README.md)、[LICENSE](ersatz-mil-std-6016/LICENSE) | `8a55abe09097a2889f515a977c5f0873069907e5` | GitHub 原始文件，保留上游内容与许可 |
| [Wireshark C](wireshark/packet-link16.c)、[头文件](wireshark/packet-link16.h)、[COPYING](wireshark/COPYING) | `8156dd0d9456b78b1e3a239b364bed8ceeec82e4` | GitHub 固定提交；源码许可为 GPL-2.0-or-later |

新下载的 PDF 均核对了文件格式、标题及页数；JSON 可解析。HTML 保留上游外部链接，本表及第 1 节提供对应资料的本地入口。代码仅作为参考资料保存，不接入项目运行。

另尝试下载 Ersatz 引用的两份额外资料，原站均返回 HTTP 403，未保存错误页面或不完整文件：

- [CJCSM 6520.01B 原链接](https://www.jcs.mil/Portals/36/Documents/Doctrine/training/jid/cjcsm6520.01b_link16.pdf)。
- [ADA404334 原链接](https://apps.dtic.mil/sti/pdfs/ADA404334.pdf)。
