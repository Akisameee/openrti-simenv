# OLSRv2 基础模块

当前实现 RFC 5444 报文格式、RFC 6130 NHDP，以及 RFC 7181 的方向性度量、HELLO 扩展、MPR 选择、TC、拓扑信息维护和路由计算，包含 RFC 7188 的 TLV 解释规则。控制面已注册到 ProtocolManager，接入现有 Clock、Scheduler 和无线收发。业务逐跳转发及应用命令尚未实现；运行结果仍需执行下文验证。

## 结构与接口

- `message/` 统一导出 Scapy 报文和地址条目。`tlv.py` 解释 TLV，`address.py` 处理地址压缩、前缀和索引，`packet.py` 定义通用消息头、MANET 包和控制帧。
- `message/hello.py` 和 `message/tc.py` 分别定义 HELLO 和 TC 的报文语义。`HelloMessage.from_entries()` 接收按网络地址组织的 `HelloAddress` 映射，`TCMessage.from_entries()` 接收一组 `TCAddress`。两者均可通过 `read_addresses(metric_type)` 读取指定度量类型的条目。
- `common.py` 仅依赖 Python 标准库，提供地址类型、共享枚举、RFC 5497 时间编码和协议记录。配置中通告的时间必须能精确表示，单独编码时向上取到最近的可表示值。
- `topology/` 只导出 `Topology`。外部通过它收发控制报文、管理本机配置和查询路由信息。
  - `core.py` 协调邻域与远端 TC 更新，按时间顺序处理过期事件，维护本机 TC 通告和有向路由图。
  - `neighborhood.py` 中的 `Neighborhood` 管理接口、链路、邻居、二跳记录、地址索引及 MPR 选择结果。
  - `mpr.py` 根据链路和邻居构建两类候选图并计算 MPR。
  - `tc.py` 中的 `DuplicateRecords` 管理三类去重窗口，`TCInformation` 按 originator 管理远端通告，直接更新同一张路由图的远端边。
  - `expiry.py` 用 `HoldTimes` 维护固定保持时间的有序记录，用 `Deadlines` 按截止时刻索引链路和远端通告者。
- `router.py` 从 Topology 读取图和可达前缀，计算并缓存路由表，按目的 IP 查询下一跳。
- `config.py` 定义 `InterfaceParameters`、`TCParameters` 和队伍共享的 `OLSRv2Config`。控制组播 MAC 由配置中的组播 IP 派生。
- `codec.py` 的 `encode_frames()` 按出接口 MTU 分组和编码消息，`decode_frame()` 负责整帧解码、完整性校验和缓存。
- `protocol.py` 用 `ProtocolInterface` 按网口保存本机配置、随机流和调度状态，负责控制通道验收、消息分发和发射预约。

```python
from sim_env.protocols.olsrv2 import HelloMessage, Topology

a = Topology(originator='10.0.0.1')
b = Topology(originator='10.0.0.2')
a.add_interface('radio', ['10.0.0.1'], now=0)
b.add_interface('radio', ['10.0.0.2'], now=0)

hello = a.prepare_hello('radio', now=0)
received = HelloMessage(bytes(hello))
b.receive_hello(received, interface_id='radio', source_address='10.0.0.1', now=0)

links = b.links('radio')
neighbors = b.neighbors
deadline = b.next_expiry
if deadline is not None:
    b.expire(deadline)
```

`now` 是调用方提供的单调秒数；各节点的时钟起点无需相同。处理接收消息和生成 HELLO 前会推进有效状态。非法 HELLO 返回 `False`，不会更新信息库，甚至不会推进过期处理；传入不存在的接口或倒退的时间属于调用方错误，会抛出异常。

`ControlFrame` 按 Ether / IPv4 / UDP / ManetPacket 解析控制帧，无需在 Scapy 全局注册 UDP 端口。普通 `Ether(data)` 仍按 Scapy 自身的规则解析。

`decode_frame()` 通过 `@lru_cache(maxsize=256)` 在进程内共享解码结果，键为包含填充和 FCS 的整帧字节。发送端只负责编码。接收端在缓存未命中时解析帧并检查长度、FCS 和 IP/UDP 校验和，校验通过后才缓存结果。

缓存命中后直接返回共享的 `ControlFrame`。每个接收节点仍检查本机控制地址、端口、TTL、源地址和接收接口 MTU。通过 `frame[ManetPacket].messages` 只读访问消息，转发时用 `TCMessage.forwarded()` 生成副本。地址条目仍按节点的 `metric_type` 解析。

`originator` 支持直接读写 IPv4 或 IPv6 地址对象。构造消息时根据可选头字段推导 `flags`，根据 `originator` 推导地址长度。接收节点在更新状态前检查地址族和报文内容。共享帧中不保存接收节点的度量配置。

`source_address` 必须来自实际接收的 IP 数据报，接口 ID 来自本机接收上下文。HELLO 中没有 THIS_IF 时，按规范使用源 IP；不使用 Unit UID 或全局位置补全邻居身份。

`Topology` 的邻域查询返回元组或只读映射，里面的对象会随 HELLO 和时间推进原地更新。调用方应通过 `Topology` 修改状态，直接写入对象会绕过地址索引、MPR 和路由更新。需要历史快照时请保存相关字段的值。

`link.interface` 和 `link.neighbor` 分别指向本地接口和对端邻居，两者都通过 `links` 引用该链路。邻居过期后，尚在保留期内的 LOST 链路仍属于本地接口，此时 `link.neighbor` 为 `None`。`link.two_hop` 按目标地址保存该链路的二跳记录，不同链路可以独立通告同一目标。

链路状态通过 `link.status(now)` 计算；先调用 `expire(now)` 可使相关邻居和二跳信息也保持一致。`next_expiry` 包含对称性、听到状态、记录保留时间等状态截止时间。较大的时间跳跃仍按截止时间顺序处理，避免延长丢失邻居的通告时间。

## OLSRv2 邻域与 MPR

```python
from sim_env.protocols.olsrv2 import HelloMessage, Topology

node = Topology(originator='10.0.0.1', default_in_metric=1)
node.add_interface('radio', ['10.0.0.1'], now=0)
hello = node.prepare_hello('radio', now=0)

# 实际接收时使用对端 HELLO、IP 源地址和本机接收接口：
# received = HelloMessage(data)
# node.receive_hello(received, interface_id='radio',
#                    source_address='10.0.0.2', incoming_metric=3, now=1)

flooding = node.flooding_mprs('radio')
routing = node.routing_mprs()
```

`originator` 是固定的同地址族 IP 身份，可以独立于接口地址存在；不会由 Unit UID 或其他节点位置推导。所有 MANET 接口均参与 OLSRv2，非 MANET 接口仍仅通告地址。

每个实例只使用一种固定 `metric_type`（默认 0，部署约定的代价类型）。接收方向 `in_metric` 来自本机输入；默认策略明确设为每跳 1。`receive_hello(..., incoming_metric=...)` 可在当前接收时输入代价，省略则保留既有值，新链路使用默认值；`set_incoming_metric(interface_id, neighbor_address, value, now=...)` 可更新已发现链路。整数代价会向上量化为 RFC 7181 可表示的数值，例如 257 变为 258。

出方向 `out_metric` 通过对方 HELLO 通告的 incoming link metric 学习，未知值不会补成 1。对方明确通告本机接口地址却缺少该度量时撤销旧值；整个本机接口地址都未被此次部分通告提及，则保留原值。未知出方向度量的链路不能保持 OLSRv2 对称状态。没有引入 SINR、ETX 或丢包估计算法。

本机 `will_flooding`、`will_routing` 默认均为 7，可用 `set_willingness(flooding=..., routing=..., now=...)` 更新。泛洪 MPR 按接口使用出方向代价计算，节点级结果为并集；路由 MPR 按节点使用入方向代价计算。查询返回邻居 originator 的不可变集合。两类选择使用 RFC 7181 附录 B，按数值化地址顺序打破最终平局，不做可选裁剪。仅选择输入改变时重新执行选择器，单纯 HELLO 续期不会重算。

“我选择的 MPR”与“选择我的邻居”是不同状态。后者只能从收到的 HELLO 学习：`Link.flooding_mpr_selector` 表示该链路对端选择本机承担泛洪，`Neighbor.routing_mpr_selector` 表示该邻居选择本机承担路由拓扑通告。选择器不会直接修改其他实例。Topology 使用这两个标记分别决定转发 TC 和生成拓扑通告。

RFC 7181 §18.5 的二跳公式使用了 `N2_out_metric`；这里明确使用 `N2_in_metric`，与入方向选择目标、OONF 的行为及 [Formalising the Optimised Link State Routing Protocol §5](https://doi.org/10.4204/EPTCS.316.3) 的反例修正一致。这不是已确认 RFC 勘误的声明；不对称代价用例用于约束此行为。

## TC、拓扑与路由

`Topology` 在同一实例中维护邻居和 TC 信息。接收控制消息时，调用方传入实际接收接口、IP 源地址和本机时间：

```python
from sim_env.protocols.olsrv2 import OLSRv2Router, TCMessage, Topology

node = Topology(originator='10.0.0.1')
node.add_interface('radio', ['10.0.0.1'], now=0)

# 由调用方安排发送。没有通告需求或未到最小间隔时返回 None。
tc = node.prepare_tc(now=0)
if tc is not None:
    node.record_tc_generated(tc, now=0)

# 收到 TC 时：
# received = TCMessage(data)
# result = node.receive_tc(received, interface_id='radio',
#                          source_address='10.0.0.2', now=1)
# if result.interfaces:
#     forwarded = received.forwarded()
#     for interface_id in result.interfaces:
#         ...  # 在该接口发送 forwarded，使用本机接口的 IP 源地址

router = OLSRv2Router(node)
route = router.lookup_route('10.0.0.9')
deadline = node.next_expiry
```

本机默认只通告选择本机为 routing MPR 的对称邻居；额外拓扑冗余策略尚未加入。发送完整 TC，接收完整和不完整 TC。内容改变时更新 ANSN，每条生成的 TC 独立递增消息序号；内容未变化的周期消息只刷新远端有效期。最后一条非空通告之后，在 `advertisement_hold_time` 内继续允许空 TC，用新 ANSN 加快撤销旧拓扑。运行组件负责周期、触发事件和抖动的调度。`prepare_tc()` 检查最小发送间隔，`record_tc_generated()` 记录本次生成时间并推进消息序号。

`receive_tc()` 返回 `TCReception`。`accepted` 表示通过校验并来自当前接口的对称邻居，`processed` 表示此次未命中处理重复缓存。收到旧 ANSN 时，仍需独立判断是否转发。`interfaces` 给出转发接口，包含接收接口在内的所有 OLSRv2 接口。Topology 在返回转发决定时记入 Forwarded Set。调用方通过 `received.forwarded()` 生成更新跳数字段的副本，并在指定接口安排发送。

重复状态按 RFC 7181 §14 分为节点级 Processed/Forwarded Set 和逐接口 Received Set。非 selector 的副本可被处理而不转发；随后同接口的重复副本不再转发，但另一个接口的首次副本仍可满足转发条件。非法 TC 在过期处理和信息修改之前丢弃。

拓扑分别保存 Advertising Router、Router Topology、Routable Address Topology、Attached Network 信息。完整 TC 仅清理更旧 ANSN 的记录，同 ANSN 分批通告不互相撤销；缺少所选度量的通告撤销对应边。通告者记录过期会连带删除其全部拓扑。`next_expiry` 汇总邻域、远端通告、去重窗口和本机空通告保持期的最近截止时间。

同一去重表按写入顺序到期，重复副本不会续期。每条链路和每个远端通告者分别登记一项最近截止时间，部分通告未提及的记录保留各自原期限。续期时移除旧登记，最早时间失效后再从现存截止时刻中取最小值。跳时推进按先后处理到期的链路和通告者，去重记录可以批量清理。只有远端边、可达地址或附加网络的路由信息实际变化时，远端 TC 才使路由缓存失效。

路由按 RFC 7181 §19 先计算有向骨干最短路径，再添加接口地址和附加网络作为终点；这些终点不变成中转节点。可选二跳路由最后补充，不能替换已有骨干或 TC 路由。下一跳使用实际邻居接口 IP，保留本机出接口及本机地址，不能把远端 originator 当成无线电标识。相同代价优先较少跳数，再按地址确定平局。仅路由输入改变时重新计算；单纯续期不重算最短路径。

每个 Topology 通过 `topology.graph` 公开保存本机首跳和 TC 路由器边的 NetworkX 有向图。Router 只读访问这张图来计算骨干最短路。外部直接修改图不会更新 `routing_revision`，可能导致路由缓存过期。`topology.routing_graph_data()` 返回可用 `json.dumps()` 导出的 node-link 快照，节点 ID 和边上的接口 IP 使用字符串。

`set_attached_network(prefix, metric=..., hops=..., now=...)` / `remove_attached_network(prefix, now=...)` 配置本机作为网关可达的外部网络。该配置没有 TTL。附加前缀可以覆盖 MANET 地址，其所有权判断与接口地址不同；更具体 MANET 路由仍保留。`lookup_route()` 做最长前缀匹配；本地目的及应交给本机外部网络处理的目的返回 `None`，本模块不管理外部网络本身的路由。当前 routable 策略允许私有地址，排除组播、回环、链路本地和未指定地址；尚未提供部署自定义策略。

## 本阶段选择

- 每个实例使用一种地址族，支持 IPv4/IPv6、多接口、多地址及网络前缀。允许非 MANET 接口仅通告地址；非 MANET 接口不收发 HELLO。
- 参数采用 RFC 6130 §15 默认值。接口参数在该接口生命周期内固定；不支持运行期间修改发送周期。参数必须满足规范约束，通告的时间必须可由 RFC 5497 精确表示。
- 时间 TLV 使用 RFC 5497 §9.2 的编号：INTERVAL_TIME 为 0，VALIDITY_TIME 为 1；HELLO 必须包含一个 VALIDITY_TIME。
- 链路质量固定为 1，初始 pending 为 false（RFC 6130 §14.1）。没有额外 SINR 筛选，也没有全节点 ACTIVE 状态。
- 不允许不同 MANET 接口共享地址。RFC 6130 §6 允许在特定无线隔离条件下共享，本模块尚无表达或验证该条件的接口。
- HELLO 生成器通告全部本地及邻居信息，每个地址块最多 255 项。接收端接受部分邻居通告；发送支持多个消息按 MTU 分包，不支持将单条超长 HELLO/TC 拆成分批通告。单条消息超长时记录 ERROR 并跳过该消息，同批其余消息继续分包。
- HELLO 和 TC 继承 RFC 5444 的 `tlv_block`、`address_blocks` 字段，由 Scapy 按字段读写。`validity`、`ansn` 等属性解释对应的 TLV，供 Topology 使用。属性从当前报文字段读取。
- `TCMessage.forwarded()` 在报文副本上修改定长头字段，保持正文的 TLV 顺序、地址块压缩形式和未知内容。
- RFC 5444 §5.4.1 对多值 TLV 索引的文字与附录 C/D 示例存在矛盾。本实现接受附录示例和勘误 3497 中省略索引、作用于整个地址块的多值 TLV，并检查值是否能按地址数均分；生成器使用显式索引。

## 验证

验证用例覆盖独立报文字节、错误消息隔离、可选字段与保留位、时间 TLV 编号、度量编码、双向确认、部分通告、多接口及地址变化、邻居合并和过期，以及两类 MPR 的最小代价覆盖性质、选择通告和失效。新增 TC 用例覆盖 ANSN 回绕、分批通告、撤销、过期、重复抑制、多接口转发、IPv6、网关前缀及四实例交换 HELLO/TC 后的路由计算。按项目约定，这次实现未执行测试或仿真。使用项目现有 uv 环境运行：

```bash
uv run python -m unittest discover -s tests -p 'test_olsrv2_*.py'
```

## 控制面运行

`ProtocolType.OLSRv2 = 5`。`team_configs[team].olsrv2_config` 保存本队共享的 HELLO/TC、度量和抖动等参数，配置为 `{}` 时使用默认值。各节点的静态 IPv4 接口保存在 `unit_datas[].network_interfaces` 中，通过 UnitData 的 HLA 数组属性发布。协议启动时把本机网口中数值最小的源 IPv4 地址选为固定的 `originator`，从收到的 IP 和控制消息学习邻居身份。

可以通过 `manager.components[ProtocolType.OLSRv2]` 的 `topology` 查询信息库，通过 `router` 查询路由。

每个节点使用所属队伍的 `olsrv2_config` 收发控制帧。`control_ip` 默认为 `224.0.0.109`，对应的组播 MAC 为 `01:00:5e:00:00:6d`。`control_port` 同时指定 UDP 源端口和目的端口，默认使用标准端口 269。仿真可设置 1–65535 范围内的整数端口。互通节点需要配置相同的组播地址和端口。

外层 TTL 为 1。所有头、填充和 FCS 计入无线发送字节。TC 经 MPR 转发时重新封装本跳 IP，消息内 originator 和序号保持不变。

组件启动后按接口发送 HELLO。`Topology.hello_revision(interface_id)` 按接口记录 HELLO 通告版本。链路、邻居和 MPR 更新完成后，只复核受影响地址的通告条目，生成报文时复用这些条目。通告条目或本机意愿实际改变时，组件只给版本变化的接口安排提前通告。有效期续期、远端 TC 更新和周期报文携带的 INTERVAL_TIME 不改变版本。触发事件只会提前已有的 HELLO 或 TC 发送计划。触发式 HELLO 省略 INTERVAL_TIME。TC 在有通告需求时发送；重复处理和转发抑制由核心负责。每个实例使用稳定的节点/接口随机流，不同节点初始相位不同，网络时钟 offset 不改变控制有效期。reset 取消尚未执行事件，保留序号及已提交无线预约；未来 HLA 发送无法通过 reset 撤销。

同一批控制消息按网口和 MTU 打包后，立即提交带发射时间戳的 HLA 交互。`ProtocolManager.schedule_frame()` 返回已提交的 `RadioSignal`，接口按 `signal.duration` 更新下次可发射时间。发射机不可用时返回 `None`，不占用发射时间。转发 TC 的目标时间包含随机抖动。发射机按提交顺序串行预约，超过最早合法发送时间的额外等待默认最多为 0.5 s。远端碰撞由物理信道决定。

```bash
uv run python run.py --config resources/init_envs/offline_41_41.json
```

配置生成器为 `tests/gen_olsrv2_envs.py`，读取并覆盖 `offline_41_41.json`，保留原节点位置；`tests/gen_init_envs.py` 也使用同一转换生成标准 offline 场景。当前为红蓝各 41、共 82 个节点；小规模链式和备用路径用例仅用于单元测试。82 节点保留旧场景位置、UID 和名称，但本轮统一 Base Unit 类型、每节点一对无线电，以禁用侦察/干扰/任务分配等应用行为；名称中的旧角色标签不代表本轮执行该角色业务。通过现有移动入口调整节点位置，从 ROUTE 日志观察链路变化后的路由更新。

观察 `[olsrv2] START`（组件启动）、`NEIGHBOR`（对称邻居和 MPR）、`ROUTE`（目的、下一跳、接口、代价及撤销）；逐包收发、重复/拒绝判断及丢弃原因在 DEBUG，停止时输出累计计数。现有可视化没有接入 OLSRv2 路由绘图，不能用图上没有连线判断组网失败。

新增运行用例用独立字节交付网络覆盖 Manager 接入、链式邻接和 TC 转发、替代路径与失效；这不是 RTI 或 SINR 集成测试，实际信道结果需由上述场景验证。本阶段不修改 Unit 的移动命令、`send_to()`、应用消息或 Interaction 字段；调用 OLSRv2 应用发送仍明确报不支持。

下一阶段再规划业务单播承载、ARP 和逐跳转发。当前不构成完整 OLSRv2 实现，也未实现 RFC 7183 安全机制、RFC 7187 可选裁剪及 RFC 7466 二跳暂存优化。运行配置为固定 IPv4 接口，核心的 IPv6 能力不表示已提供 IPv6 无线承载；硬件热拔插、可靠业务传输和 MTU 内容分批不在本阶段范围。
