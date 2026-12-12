# OLSRv2 Topology 审查与重构建议

审查基线为 `1a3903e`。本文依据代码、现有用例和项目收录的 RFC 做静态分析。文中的时序示例均为代码推演，未执行测试、仿真或性能测量。行号以审查基线为准。

**建议保留每个节点一个 Topology，先修复状态更新顺序，再缩小每次更新的范围。** 现有公开收发接口、按接口区分的链路、两类 MPR、三类 TC 重复记录、图和惰性路由缓存，都是值得保留的设计。最需要改变的是哪些状态由谁维护，以及一次变化如何传到定时器和路由表。

## 1. 先固定现有行为

### 1.1 合并链路时会误删同一条 HELLO 刚建立的二跳记录

[合并与写入](https://github.com/Akisameee/openrti-simenv/blob/1a3903e39cb87d27b694df733be4031e98b2f6b0/sim_env/protocols/olsrv2/topology.py#L538) · [第二次清理](https://github.com/Akisameee/openrti-simenv/blob/1a3903e39cb87d27b694df733be4031e98b2f6b0/sim_env/protocols/olsrv2/topology.py#L871) · [清理条件](https://github.com/Akisameee/openrti-simenv/blob/1a3903e39cb87d27b694df733be4031e98b2f6b0/sim_env/protocols/olsrv2/topology.py#L933)

1. 同一个本地接口上有两条对称链路，发送地址分别为 B、C，分别通向旧目标 X、Y。
2. 新 HELLO 将 B 和 C 都标为 THIS_IF，携带足以维持对称状态的本机地址、入方向链路度量，同时通告新对称二跳目标 D。
3. `_apply_hello()` 将两条旧链路记入 `lost_links`，第 614 行先清理旧关联，随后把 D 写到新来源集合 `{B, C}` 下。
4. `receive_hello()` 又把同一份 `lost_links` 交给 `_reconcile_state()`。第 949 行按来源地址交集清理，D 也被删掉。后续的 MPR 与二跳补充路由都看不到 D。

应在旧链路退役时消费一次旧来源集合。邻居对称性丢失的记录仍需传给邻居更新，不能简单删掉所有 `lost_links` 参数。短期让第二次清理只检查当前来源、时效和本地冲突。长期按接口和链路身份组织二跳记录，替换链路时废弃整个旧组。

[现有合并用例](../../../tests/test_olsrv2_neighborhood.py#L261)只验证旧记录消失。增加“同一条 HELLO 还带 D”的变体，断言 X、Y 消失，D 保留且度量、截止时间和 MPR 正确。依据 [RFC 6130 §12.5–12.6](https://www.rfc-editor.org/rfc/rfc6130.html#section-12.5)，旧链路退役和新二跳信息写入的顺序有意义。

### 1.2 TC 周期事件提前到达时会漏掉一轮

[配置](config.py#L39) · [生成资格](https://github.com/Akisameee/openrti-simenv/blob/1a3903e39cb87d27b694df733be4031e98b2f6b0/sim_env/protocols/olsrv2/topology.py#L1009) · [周期回调](protocol.py#L252)

当前允许 `interval=5, min_interval=5, tp_jitter=0.5`。假设一直有内容要通告，时刻 0 生成 TC，第一次抖动为 0.3 秒。事件在 4.7 秒触发，`prepare_tc()` 因早于 5 秒返回空。回调仍从 4.7 秒起再等一个周期，若 ANSN 不变，下次机会在 9.2–9.7 秒。

生成资格与事件调度应使用同一个最早合法时刻。周期候选时间取抖动结果与 `next_tc_time` 的较晚值。到点后区分“不需要 TC”和“尚未到最早时刻”。触发事件可以提前已有计划，不能把已安排的完整 TC 推迟。另测 HELLO 周期接近最小间隔时生成、预约与拥塞丢弃的关系。参考 [RFC 7181 §16.2](https://www.rfc-editor.org/rfc/rfc7181.html#section-16.2)。

### 1.3 带时间参数的本地变更存在时序差异

[附加网络校验](https://github.com/Akisameee/openrti-simenv/blob/1a3903e39cb87d27b694df733be4031e98b2f6b0/sim_env/protocols/olsrv2/topology.py#L983) 在 `expire(now)` 之前使用当前 `_neighbors`。例如邻居 B 的最后一条链路已超过 heard 截止，期间没有事件。直接在新时刻添加 B 原地址对应的主机前缀，会因旧邻居仍在表中而拒绝。先调用 `expire(now)` 再添加则可能成功。

本地管理操作先做输入格式检查，再按当前时刻的有效状态判断冲突。明确本地操作失败时是否允许正常过期。报文接收另有已约定的语义，非法消息不得推进时间或写入信息库，须单独保留。增加“直接跳到未来”和“按截止时间逐次推进”的结果对照。

### 1.4 对外变更与协议定时器没有统一入口

[Protocol 定时器](protocol.py#L203) · [测试中的手动刷新](../../../tests/test_olsrv2_component.py#L220)

运行中直接调用 `topology.set_attached_network()` 可以改变 ANSN 和 `tc_required`，却不会立即安排 TC。现有测试调用私有 `_refresh_timers()` 补上这一步。修改意愿、链路代价也有同类问题。删除正在使用的接口还会留下旧的 RX 映射和 HELLO 回调。

运行时由 Protocol 提供实际需要的变更入口，使用同一份 `now` 调用 Topology，完成一次变更后同步定时器。独立使用 Topology 的调用方仍可自行推进时间。禁止从 Topology 反调 SimPy 或 ProtocolManager。动态接口作为单独功能处理，见第 5 节。

## 2. 把 HELLO 内容变化交还给 Topology

当前 [`_hello_signature()`](protocol.py#L187) 每次重建全节点集合，启动时还会连续计算两次。它和 [`prepare_hello()`](https://github.com/Akisameee/openrti-simenv/blob/1a3903e39cb87d27b694df733be4031e98b2f6b0/sim_env/protocols/olsrv2/topology.py#L346) 有两套对“通告内容”的定义，存在以下差异。

- 本地接口地址不在签名里。孤立节点增加第二个本地地址后，HELLO 的 LOCAL_IF 内容改变，旧签名仍相同。
- 仅听到的邻居在接口 A 发生变化，当前会给所有接口安排响应式 HELLO。接口 B 若没有相关邻居通告，发送内容可能未变。
- 只有截止时间延长时无需提前发送，但仍要调整最近过期事件。不能把“HELLO 没变”当成“没有任何工作”。

**建议由 Topology 暴露 `hello_revision(interface_id)`，由 Protocol 保存各接口已观察到的版本。** 保留现有 `prepare_hello(interface_id, now=..., periodic=...)`。版本反映稳定的通告内容，不包括生成时间、有效期截止点、随机抖动或本次是否携带 INTERVAL_TIME。

| 变化 | 应复核的 HELLO | 其他影响 |
| --- | --- | --- |
| 只有有效期延长 | 无 | 最近过期时间 |
| 某条链路的状态或通告度量改变 | 该接口，若引起邻居聚合变化则扩展范围 | 二跳资格、MPR、首跳 |
| 本地地址、意愿、对称邻居或丢失地址变化 | 所有可能通告该信息的接口 | 按实际变化更新所有权或 TC |
| 我选择的 MPR 改变 | 能通告有关对称链路的接口 | 更新 HELLO 的 MPR 字段 |
| 对方选择我作为 MPR | 单独变化通常无需回告 | 泛洪选择器影响转发，路由选择器影响本机 TC |
| 远端 TC 续期、去重记录过期 | 无 | 仅更新相应截止时间 |
| 远端 TC 的边或前缀改变 | 无 | 更新路由输入 |

第一步从 `prepare_hello()` 提取生成地址条目的纯逻辑，让内容比较和生成消息共用它。只在相关输入改变时复核候选接口，不在每次事件后重建整份报文。版本号只在内容实际变化时递增。同一帧中有多条消息时按接收顺序应用，最后统一同步定时器。不要延迟后一条消息可能依赖的链路状态更新。

保留三种不同语义。HELLO 版本是本地调度依据，`routing_revision` 是本地路由缓存依据，ANSN 是写入 TC 的 16 位通告序号。不能用一个全局版本替代三者。

## 3. 主要计算开销与改法

以下按调用路径和数据结构判断，实际耗时占比仍需测量。

| 路径 | 当前工作 | 建议 |
| --- | --- | --- |
| [HELLO 身份处理](https://github.com/Akisameee/openrti-simenv/blob/1a3903e39cb87d27b694df733be4031e98b2f6b0/sim_env/protocols/olsrv2/topology.py#L525) | 即使 `removed` 为空，也会遍历所有接口，对每条链路和二跳记录做集合差与 `replace` | 地址集合未变时直接更新当前来源。只有身份合并、拆分或地址移除才走跨接口处理 |
| [二跳更新](https://github.com/Akisameee/openrti-simenv/blob/1a3903e39cb87d27b694df733be4031e98b2f6b0/sim_env/protocols/olsrv2/topology.py#L614) | 每个被通告的地址都查找一次、过滤一次整个接口二跳列表。若有 A 个地址、T 条现有记录，主要扫描约为 A×T，另有新增记录的扫描 | 先按来源链路分组，组内按二跳目标索引，仅对本次明确通告的目标增删改。部分 HELLO 未提及的目标保持原有效期 |
| [MPR 构图](https://github.com/Akisameee/openrti-simenv/blob/1a3903e39cb87d27b694df733be4031e98b2f6b0/sim_env/protocols/olsrv2/topology.py#L725) | 洪泛候选逐链路扫描接口二跳表，路由候选逐邻居扫描所有二跳表。即使最终跳过选择器也已完成构图和排序 | 复用二跳分组。先判定候选集合、对称性、意愿、方向性度量是否变更，再构建对应图。洪泛按接口复核，路由按节点复核 |
| [MPR 选择](https://github.com/Akisameee/openrti-simenv/blob/1a3903e39cb87d27b694df733be4031e98b2f6b0/sim_env/protocols/olsrv2/topology.py#L1402) | 同一目标的每个候选都重复求一次最小代价 | 每个目标只求一次最小值，保留所有并列候选、WILL_ALWAYS 和确定性平局规则 |
| [过期与协调](https://github.com/Akisameee/openrti-simenv/blob/1a3903e39cb87d27b694df733be4031e98b2f6b0/sim_env/protocols/olsrv2/topology.py#L820) | `next_expiry` 扫描邻域、远端图和三种重复表。任意截止点都触发整套 `_reconcile_state()` | 首先分离邻域、远端 TC、重复表和空 TC 保持期。各自维护最近截止，处理到期集合。测量后再决定是否对长表使用堆 |
| [路由输入比较](https://github.com/Akisameee/openrti-simenv/blob/1a3903e39cb87d27b694df733be4031e98b2f6b0/sim_env/protocols/olsrv2/topology.py#L1160) | 一条有效 HELLO 通常先由 `expire()` 再由 `_reconcile_state()` 各构造一次输入，包含所有远端边和前缀 | 无到期项时只推进时间。首跳与远端路由输入分别维护，新增、删除或代价变化才更新版本。保留 Router 的惰性 Dijkstra |
| [TC 接收](https://github.com/Akisameee/openrti-simenv/blob/1a3903e39cb87d27b694df733be4031e98b2f6b0/sim_env/protocols/olsrv2/topology.py#L1036) | 读取 `ansn`、`complete` 和 [地址](message/tc.py#L105) 时重复查找内容序列号，重复副本也做完整语义解析 | 先在消息层一次读取相关语义。若实测仍占主要成本，再按消息内容和 `metric_type` 复用不可变结果，跳数相关有效期需随消息头变化 |

**优先处理最常见的续期。** 重复收到等价 HELLO 时允许更新链路和本次提及目标的期限，保留对状态跨越截止点的判断。收到新消息序号、相同 ANSN 的 TC 时仍须按条目刷新有效期，不能只比较 ANSN 就返回。对重复记录到期，只删除到期键。对远端通告者到期，同步撤销其边、可达地址及附加网络。

**时间推进要保留因果顺序。** 从 0 跳到 20，若邻居在 6 秒失去对称且丢失记录保留 6 秒，截止点是 12 秒。不能在 20 秒才创建一条保留到 26 秒的记录。相同截止时间可批量处理，不同截止时间应按先后处理。变更后要考虑新增的更早截止、最早项续期、相同时间重复调用和接口移除。现有 [`_refresh_routing()`](https://github.com/Akisameee/openrti-simenv/blob/1a3903e39cb87d27b694df733be4031e98b2f6b0/sim_env/protocols/olsrv2/topology.py#L1160) 还承担过期地址重新可用的处理，拆分时需显式保留该事件。

## 4. 模块边界

| 负责方 | 保留的职责 | 调整点 |
| --- | --- | --- |
| [message](message/) | 报文结构、TLV 含义、方向度量解码、转发副本 | 不读取邻居表或本机配置。将与接收节点无关的语义解析集中一次，不能缓存本机是否接受、是否转发 |
| [codec](codec.py) | 整帧编码、完整性检查、已成形消息的 MTU 合包、整帧解码缓存 | 保持按整帧字节共享。需要内容分批时提供字节预算和编码结果，不能自行改变 TC 完整性或序号 |
| [Topology](https://github.com/Akisameee/openrti-simenv/blob/1a3903e39cb87d27b694df733be4031e98b2f6b0/sim_env/protocols/olsrv2/topology.py) | 本地地址、邻接、两类 MPR、本地通告、远端 TC、重复抑制、图和各类期限 | 明确变更影响范围。继续返回 `TCReception`，不持有 Manager、无线设备、SimPy 事件或全局节点表 |
| [Protocol](protocol.py) | 绑定网口、判定本机接收条件、抖动、周期与触发、发射预约 | 根据版本和截止时间调度。用同一入口处理本机配置变更。生成时间、发射预约时间和接收时间分别记录 |
| [Router](router.py) | 最短路径、终端路由优选、最长前缀匹配 | 保留公开 `graph` 和 `routing_revision`。Topology 是图的唯一写入方。提供统一的远端终点迭代接口，消除 `getattr(item, 'hops', 1)`，二跳候选继续单独作为补充 |
| [Manager](../manager.py) | 设备映射、lookahead、提交信号 | 返回的 `RadioSignal` 确认本次预约，不能代表对端已收到。后续同一发射机的业务流量和控制流量必须共用时序约束 |

### 接口与状态所有权

- 保留 `prepare_hello()`、`receive_hello()`、`prepare_tc()`、`receive_tc()`、`expire()` 和 `next_expiry`。保持现有调用者按需查询，不为一次状态变更新增一整套事件总线。
- [`record_tc_generated()`](https://github.com/Akisameee/openrti-simenv/blob/1a3903e39cb87d27b694df733be4031e98b2f6b0/sim_env/protocols/olsrv2/topology.py#L1029) 现在接受任意 TC 对象，重复提交旧对象可以回写旧序号。当前单线程调用路径按顺序执行，暂未发现真实重复提交。将来需要批量生成时应由 Topology 分配序号，每条逻辑消息只推进一次，同一消息发往多个接口复用该序号。保留预览不消耗序号的语义。
- [生成与发送](protocol.py#L252) 分开计数。当前生成 TC 后，即使超 MTU 或所有接口都忙，生成状态也会推进。明确记录已生成、已预约、丢弃原因和接口。若后续要重试，由发送策略维护待发内容。不要因一次发射失败回滚序号或清除重复记录。
- [TC 收包](https://github.com/Akisameee/openrti-simenv/blob/1a3903e39cb87d27b694df733be4031e98b2f6b0/sim_env/protocols/olsrv2/topology.py#L1066) 继续区分节点级 Processed、逐接口 Received、节点级 Forwarded。旧 ANSN 不更新远端图，仍可能需要转发。转发决定先于实际发送，见 [RFC 7181 §14](https://www.rfc-editor.org/rfc/rfc7181.html#section-14)。`processed` 不代表图已变化。
- `graph` 已公开，保留读接口。当前远端 TC 边直接存在这张图中，本地首跳也写入这张图。继续用同一份边数据，明确只有首跳同步和远端 TC 维护能修改各自的边。避免同时维护另一份可写的完整拓扑副本。路由变更条件参见 [RFC 7181 §17.7](https://www.rfc-editor.org/rfc/rfc7181.html#section-17.7)。

### 代码组织顺序

先在现有类里保证正确性和更新顺序。第一批适合独立成文件的是纯 MPR 候选、图和选择算法。若继续拆分，保留 `from ...topology import Topology`。让邻域部分独占链路、邻居、丢失地址和二跳写入，远端 TC 部分独占通告者、远端边和前缀写入，Topology 负责编排。复用现有记录类型。等接口实际变小再拆文件，避免加一层逐方法转发。

## 5. 后续功能需要预留什么

范围按 [项目 README](README.md#L122) 中的现阶段选择和后续规划划分。以下均为设计建议，未假定所有可选扩展都会实现。

### 业务单播、ARP 与逐跳转发

下一阶段首先要解决三个现有接口不能直接表达的问题。

1. [`ProtocolManager.send_to()`](../manager.py#L142) 以目标 UID 集合选取发射机，同一发射机背后可能有多个下一跳。由业务承载把目的节点映射到目的 IP，保留目的 IP、下一跳和出接口，逐跳重新查路由。不能仅保留一组 txid。地址映射可来自应用或部署配置，不允许据此推断邻接。
2. [`lookup_route()`](router.py#L28) 对本机、本地附加网络、无路由都返回 `None`。`owned_addresses` 还包含暂时保留的已移除地址。保留旧查询，给数据面增加明确的转发判定，区分本机交付、外部网络交付、经 MANET 转发和不可达。刚移除的地址不能因仍处于保护期就当成本机交付。保留更具体 MANET 路由优先于宽泛附加前缀的行为。
3. [首跳选择](https://github.com/Akisameee/openrti-simenv/blob/1a3903e39cb87d27b694df733be4031e98b2f6b0/sim_env/protocols/olsrv2/topology.py#L1190) 取本地与远端地址集合中的代表地址，[运行组件](protocol.py#L54) 则有实际配置的源地址。多地址接口下两者可能不同。明确 `Route.local_address` 的语义，按出接口选择实际源地址，转发时保留原始 IP 源。优先使用链路上可解析的下一跳主机地址，不能直接把前缀网络号、originator 或 Unit UID 当成目的 MAC。

在 [接收入口](protocol.py#L119) 增加帧分类。当前控制路径按 MANET 解码所有输入，未来需先区分 ARP、控制 UDP 和业务 IP。独立维护按出接口和下一跳 IP 索引的地址解析缓存与等待队列。解析完成后复查路由和接口，防止等待期间路径改变。业务 TTL、排队、重试、应用可靠性和业务组播均留在拓扑之外。现有 [通用发送入口](../common.py#L101) 不经过 OLSRv2 的 `tx_available`，接入业务前应统一预约路径，避免同一发射机发生重叠。

### 动态接口、地址与重启

[设备增删](../../unit_federate.py#L94) 会更新 Manager 的设备映射，但 Protocol 的接口字典、RX 映射和 Topology 中的 MANET 接口是在初始化时建立的。定义临时设备不可用、管理性关停、接口删除、节点重启四种语义。暂时不可用时可以选择自然老化，明确关停时应同步撤销首跳、取消尚未执行的回调并更新其他接口通告。已经提交的 RTI 预约仍需保留。

现有 `reset()` 是停发与恢复，仍保留序号和拓扑。若需要冷启动，另定义状态清理和对端重复窗口的处理。若允许改变 originator，还需单独维护旧 originator 的有效期，不能只重新取最小接口 IP。当前固定 originator 策略可以继续保留。

### NHDP 复用、质量与动态度量

[链路记录](common.py#L59) 已有质量、pending、lost，现阶段实际采用固定质量。[`_update_hello_link()`](https://github.com/Akisameee/openrti-simenv/blob/1a3903e39cb87d27b694df733be4031e98b2f6b0/sim_env/protocols/olsrv2/topology.py#L675) 直接把未知出方向代价的对称链路降级。独立 NHDP 模式若复用该路径，只有标准 NHDP 信息的新邻居无法建立对称链路。应保留 NHDP 的地址、双向确认、保持期规则，把未知出方向代价约束放进 OLSRv2 的处理阶段。现有 OLSRv2 模式仍执行该约束。

保留 `incoming_metric` 和 `set_incoming_metric()` 作为入口。链路质量决定资格，方向性度量决定代价。由外部估计器使用本节点实际可观察的数据，避免把全局信道状态塞进 Topology。[ReceivedFrame](../common.py#L27) 当前没有信号质量或速率观测值，若需要这些输入先定义观测来源。实现 [RFC 7466](https://www.rfc-editor.org/rfc/rfc7466.html) 的可选暂存时，需区分质量暂降、显式丢失和到期，暂存项不可供 MPR 或路由使用。

### MTU、分批通告与扩展

- [Codec](codec.py#L33) 目前只能把多条完整消息分组。单条消息超限会被跳过。先改善 [TC 地址块](message/tc.py#L55) 每条记录单独成块的开销，按编码后的实际长度选择分组，比较共享前缀收益与索引开销。
- HELLO 的本机身份和可分批邻域信息分开处理。按接口维护各项上次通告与刷新期限，确保部分通告不会导致接收端误删地址。见 [RFC 6130 §11](https://www.rfc-editor.org/rfc/rfc6130.html#section-11)。
- TC 内容分批必须由通告逻辑决定。不能把一个完整 TC 任意切成多个标记完整的 TC，也不能仅靠不完整 TC 撤销旧信息。完整通告、撤销、异构 MTU 和转发场景必须一起设计。完整内容无法承载时先给出可观察的失败，避免静默宣告成功。见 [RFC 7181 §16.1–16.2](https://www.rfc-editor.org/rfc/rfc7181.html#section-16.1)。
- 保留每实例一种地址族和度量的设计。IPv6 接入需要独立承载和邻居发现，不能只放宽 IPv4 配置校验。未来如有完整性与重放检查，应在修改本地状态之前完成，不能复用其他节点的验收结论。可选 MPR 裁剪可在纯算法内扩展。

## 6. 建议的提交顺序与验证标准

| 顺序 | 改动 | 验证重点 |
| --- | --- | --- |
| 1 | 恢复相关测试接口，加入三条时序回归 | 合并链路仍保留本次新目标、早到的 TC 回调不跳周期、附加前缀校验与逐次推进一致 |
| 2 | 分离旧链路清理、二跳增量和邻居汇总 | 多接口失去一条链路时保留另一条，部分 HELLO 维持未提及记录，未知度量按当前策略降级 |
| 3 | 统一协议变更入口，引入逐接口 HELLO 版本 | 单纯续期不产生额外 HELLO，地址变更触发正确接口，调用方无需手动刷新定时器 |
| 4 | 分离截止时间与按需更新，替换全量路由输入比较 | 同时到期和跨多截止跳时等价，重复记录到期不重建 MPR 图，远端 TC 续期不触发最短路，ANSN 回绕和旧 TC 转发不变 |
| 5 | 提取纯 MPR 算法及远端终点接口 | 保留方向性、确定性平局、多接口最低代价与二跳仅作补充。先用属性用例约束，再改内部存储 |
| 6 | 接入业务承载与寻址 | 同一发射机多个下一跳、解析期间换路、附加前缀匹配、业务与控制帧不重叠 |

**测试基线目前有缺口。** [wire](../../../tests/test_olsrv2_wire.py#L7) 与 [metric](../../../tests/test_olsrv2_metric.py#L6) 仍导入已移除的函数。[NHDP](../../../tests/test_olsrv2_nhdp.py#L54) 和 [neighborhood](../../../tests/test_olsrv2_neighborhood.py#L28) 使用旧的 `from_bytes()`、`for_transmission()` 和旧构造参数。[TC](../../../tests/test_olsrv2_tc.py#L71) 和 [routing](../../../tests/test_olsrv2_routing.py#L30) 仍调用旧的 `_apply_tc()`。优先迁移这些用例，保留独立字节向量和原始行为断言。可参考 [router 的公开收发流程](../../../tests/test_olsrv2_router.py#L14)，尽量减少直接写私有状态的场景。

**测量建议。** 在相同随机种子下使用稳定密集邻域、链路频繁变化、分区后恢复和重复 TC 四类输入。先比较对称邻居、两类 MPR、通告、转发接口和路由结果，再比较每百条消息的二跳扫描量、MPR 构图次数、选择次数、远端边扫描次数、路由版本变化和 Dijkstra 次数。单独统计首次收敛与稳定期。当前没有实测性能数据。
