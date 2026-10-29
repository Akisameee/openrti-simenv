# OLSRv2 基础模块

当前实现 RFC 5444 报文格式、RFC 6130 NHDP，以及 RFC 7181 的方向性度量、HELLO 扩展、MPR 选择、TC、拓扑信息维护和路由计算，包含 RFC 7188 的 TLV 解释规则。未注册到 ProtocolManager，也未接入无线电、RTI、周期发送或业务转发。

## 结构与接口

- `wire.py`：Scapy 原生 Packet/Message/地址块/TLV 定义，严格编码解码入口、时间与度量编码、OLSRv2 TLV 值字段。
- `information.py`：不可变信息元组、链路状态和接口参数。
- `nhdp.py`：本地接口变化、HELLO 生成与处理、信息过期。
- `neighborhood.py`：继承 NHDP 的 OLSRv2 邻域核心，扩展同一套信息库，维护度量、MPR 与 selector。
- `mpr.py`：从本机信息构建局部邻居图，执行确定性的 MPR 选择。
- `tc.py`：TC 的 Scapy 定义、语义校验和远端拓扑信息库。
- `routing.py`：有向最短路径计算，输出目的前缀、下一跳、出接口、本机地址、代价和跳数。
- `router.py`：继承 OLSRv2Neighborhood，维护 TC 通告、重复抑制和转发决定，统一处理信息过期与路由刷新。

```python
from sim_env.protocols.olsrv2 import NHDP
from sim_env.protocols.olsrv2.wire import ManetPacket, encode_packet, decode_packet

a = NHDP(address_family=4)
b = NHDP(address_family=4)
a.add_interface('radio', ['10.0.0.1'], now=0)
b.add_interface('radio', ['10.0.0.2'], now=0)

payload = encode_packet(ManetPacket(messages=[a.build_hello('radio', now=0)]))
for message in decode_packet(payload).messages:
    b.receive_hello(message, interface_id='radio', source_address='10.0.0.1', now=0)

links = b.links('radio')
neighbors = b.neighbors
deadline = b.next_expiry
if deadline is not None:
    b.expire(deadline)
```

`now` 是调用方提供的单调秒数；各节点的时钟起点无需相同。处理接收消息和生成 HELLO 前会推进有效状态。非法 HELLO 返回 `False`，不会更新信息库，甚至不会推进过期处理；传入不存在的接口或倒退的时间属于调用方错误，会抛出异常。

`decode_packet()` 对损坏的 Packet 头或无法确定边界的 Message 抛出 `ValueError`；若 Message 边界有效而内容非法，则仅丢弃该条 Message，保留包内其他合法消息。未知但格式合法的消息类型保留，由调用方分派，不会作为 HELLO 自动处理。

`source_address` 必须来自实际接收的 IP 数据报，接口 ID 来自本机接收上下文。HELLO 中没有 THIS_IF 时，按规范使用源 IP；不使用 Unit UID 或全局位置补全邻居身份。

查询得到的是不可变元组或只读映射。链路状态通过 `link.status(now)` 计算；先调用 `expire(now)` 可使相关邻居和二跳信息也保持一致。`next_expiry` 包含对称性、听到状态、记录保留时间等状态截止时间。较大的时间跳跃仍按截止时间顺序处理，避免延长丢失邻居的通告时间。

## OLSRv2 邻域与 MPR

```python
from sim_env.protocols.olsrv2 import OLSRv2Neighborhood

node = OLSRv2Neighborhood(originator='10.0.0.1', default_in_metric=1)
node.add_interface('radio', ['10.0.0.1'], now=0)
hello = node.build_hello('radio', now=0)

# 实际接收时使用对端 HELLO、IP 源地址和本机接收接口：
# node.receive_hello(message, interface_id='radio',
#                    source_address='10.0.0.2', incoming_metric=3, now=1)

flooding = node.flooding_mprs('radio')
routing = node.routing_mprs()
```

`originator` 是固定的同地址族 IP 身份，可以独立于接口地址存在；不会由 Unit UID 或其他节点位置推导。所有 MANET 接口均参与 OLSRv2，非 MANET 接口仍仅通告地址。纯 `NHDP` 可以单独使用，不携带 OLSRv2 状态字段。

每个实例只使用一种固定 `metric_type`（默认 0，部署约定的代价类型）。接收方向 `in_metric` 来自本机输入；默认策略明确设为每跳 1。`receive_hello(..., incoming_metric=...)` 可在当前接收时输入代价，省略则保留既有值，新链路使用默认值；`set_incoming_metric(interface_id, neighbor_address, value, now=...)` 可更新已发现链路。整数代价会向上量化为 RFC 7181 可表示的数值，例如 257 变为 258。

出方向 `out_metric` 通过对方 HELLO 通告的 incoming link metric 学习，未知值不会补成 1。对方明确通告本机接口地址却缺少该度量时撤销旧值；整个本机接口地址都未被此次部分通告提及，则保留原值。未知出方向度量的链路不能保持 OLSRv2 对称状态。没有引入 SINR、ETX 或丢包估计算法。

本机 `will_flooding`、`will_routing` 默认均为 7，可用 `set_willingness(flooding=..., routing=..., now=...)` 更新。泛洪 MPR 按接口使用出方向代价计算，节点级结果为并集；路由 MPR 按节点使用入方向代价计算。查询返回邻居 originator 的不可变集合。两类选择使用 RFC 7181 附录 B，按数值化地址顺序打破最终平局，不做可选裁剪。仅选择输入改变时重新执行选择器，单纯 HELLO 续期不会重算。

“我选择的 MPR”与“选择我的邻居”是不同状态。后者只能从收到的 HELLO 学习：`Link.flooding_mpr_selector` 表示该链路对端选择本机承担泛洪，`Neighbor.routing_mpr_selector` 表示该邻居选择本机承担路由拓扑通告。选择器不会直接修改其他实例。OLSRv2Router 使用这两个标记分别决定转发 TC 和生成拓扑通告。

RFC 7181 §18.5 的二跳公式使用了 `N2_out_metric`；这里明确使用 `N2_in_metric`，与入方向选择目标、OONF 的行为及 [Formalising the Optimised Link State Routing Protocol §5](https://doi.org/10.4204/EPTCS.316.3) 的反例修正一致。这不是已确认 RFC 勘误的声明；不对称代价用例用于约束此行为。

## TC、拓扑与路由

`OLSRv2Router` 直接复用邻域类的信息库和 HELLO 接口，没有第二套邻居模型。调用方只需要传入实际接收接口、IP 源地址和本机时间：

```python
from sim_env.protocols.olsrv2 import OLSRv2Router

node = OLSRv2Router(originator='10.0.0.1')
node.add_interface('radio', ['10.0.0.1'], now=0)

# HELLO 交换方式与 OLSRv2Neighborhood 相同。
# 按 next_tc_time 安排周期调用；没有通告需求或未到最小间隔时返回 None。
tc = node.build_tc(now=0)

# 收到 TC 时：
# result = node.receive_tc(message, interface_id='radio',
#                          source_address='10.0.0.2', now=1)
# if result.forward is not None:
#     for interface_id in result.interfaces:
#         ...  # 在该接口发送 result.forward，使用本机接口的 IP 源地址

route = node.lookup_route('10.0.0.9')
deadline = node.next_expiry
```

本机默认只通告选择本机为 routing MPR 的对称邻居；额外拓扑冗余策略尚未加入。发送完整 TC，接收完整和不完整 TC。内容改变时更新 ANSN，每条生成的 TC 独立递增消息序号；内容未变化的周期消息只刷新远端有效期。最后一条非空通告之后，在 `advertisement_hold_time` 内继续允许空 TC，用新 ANSN 加快撤销旧拓扑。`next_tc_time` 表示周期截止时间；内容变化可触发提前调用 `build_tc()`，由该方法保证最小发送间隔。周期、触发事件和抖动的调度由后续运行层接入。

`receive_tc()` 返回 `TCReception`：`accepted` 表示通过校验并来自当前接口的对称邻居，`processed` 表示此次未命中处理重复缓存，**不表示拓扑一定改变**；旧 ANSN 可以被处理步骤忽略，却仍需独立考虑转发。`forward` 是修改 hop limit/count 后的独立报文对象；未知 TLV 保留。转发接口包括接收接口在内的所有 OLSRv2 接口。返回转发动作即记入 Forwarded Set，调用方应将整组动作入队；当前没有发送失败重试或确认接口。

重复状态按 RFC 7181 §14 分为节点级 Processed/Forwarded Set 和逐接口 Received Set。非 selector 的副本可被处理而不转发；随后同接口的重复副本不再转发，但另一个接口的首次副本仍可满足转发条件。非法 TC 在过期处理和信息修改之前丢弃。

拓扑分别保存 Advertising Router、Router Topology、Routable Address Topology、Attached Network 信息。完整 TC 仅清理更旧 ANSN 的记录，同 ANSN 分批通告不互相撤销；缺少所选度量的通告撤销对应边。通告者记录过期会连带删除其全部拓扑。`next_expiry` 包含邻域、拓扑和重复缓存截止时间。

路由按 RFC 7181 §19 先计算有向骨干最短路径，再添加接口地址和附加网络作为终点；这些终点不变成中转节点。可选二跳路由最后补充，不能替换已有骨干或 TC 路由。下一跳使用实际邻居接口 IP，保留本机出接口及本机地址，不能把远端 originator 当成无线电标识。相同代价优先较少跳数，再按地址确定平局。仅路由输入改变时重新计算；单纯续期不重算最短路径。

`set_attached_network(prefix, metric=..., hops=..., now=...)` / `remove_attached_network(prefix, now=...)` 配置本机作为网关可达的外部网络。该配置没有 TTL。附加前缀可以覆盖 MANET 地址，其所有权判断与接口地址不同；更具体 MANET 路由仍保留。`lookup_route()` 做最长前缀匹配；本地目的及应交给本机外部网络处理的目的返回 `None`，本模块不管理外部网络本身的路由。当前 routable 策略允许私有地址，排除组播、回环、链路本地和未指定地址；尚未提供部署自定义策略。

## 本阶段选择

- 每个实例使用一种地址族，支持 IPv4/IPv6、多接口、多地址及网络前缀。允许非 MANET 接口仅通告地址；非 MANET 接口不收发 HELLO。
- 参数采用 RFC 6130 §15 默认值。接口参数在该接口生命周期内固定；动态修改发送周期及其过渡规则留待调度接入。参数必须满足规范约束，通告的时间必须可由 RFC 5497 精确表示。
- 时间 TLV 使用 RFC 5497 §9.2 的编号：INTERVAL_TIME 为 0，VALIDITY_TIME 为 1；HELLO 必须包含一个 VALIDITY_TIME。
- 链路质量固定为 1，初始 pending 为 false（RFC 6130 §14.1）。没有额外 SINR 筛选，也没有全节点 ACTIVE 状态。
- 不允许不同 MANET 接口共享地址。RFC 6130 §6 允许在特定无线隔离条件下共享，本模块尚无表达或验证该条件的接口。
- HELLO 生成器通告全部本地及邻居信息，每个地址块最多 255 项。接收端接受部分邻居通告；发送端的 MTU 分批通告和发送抖动尚未接入。超过 RFC 5444 消息长度上限会报错，不会静默丢弃信息。
- 报文使用 Scapy 字段定义，不经过 FastPacket 或 XML 编译。解码保留未知 TLV、压缩形式和可选头字段。修改解码报文的长度时，需要将对应的显式长度字段恢复为 `None`，或构造新报文，让 Scapy 重新计算长度；严格编码入口不会接受陈旧长度。
- 长度校验按字段计算，不通过重复序列化获取长度。接收时忽略并保留保留位；发送使用 `encode_packet()` 清零保留位，必要时复制报文，保持原对象的字段不变。直接调用 Scapy 的 `bytes(packet)` 不提供这个发送边界保证。
- RFC 5444 §5.4.1 对多值 TLV 索引的文字与附录 C/D 示例存在矛盾。本实现接受附录示例和勘误 3497 中省略索引、作用于整个地址块的多值 TLV，并检查值是否能按地址数均分；生成器使用显式索引。

## 验证

验证用例覆盖独立报文字节、错误消息隔离、可选字段与保留位、时间 TLV 编号、度量编码、双向确认、部分通告、多接口及地址变化、邻居合并和过期，以及两类 MPR 的最小代价覆盖性质、选择通告和失效。新增 TC 用例覆盖 ANSN 回绕、分批通告、撤销、过期、重复抑制、多接口转发、IPv6、网关前缀及四实例交换 HELLO/TC 后的路由计算。按项目约定，这次实现未执行测试或仿真。使用项目现有 uv 环境运行：

```bash
uv run python -m unittest discover -s tests -p 'test_olsrv2_*.py'
```

下一阶段接入 ProtocolClock、Scheduler、接口与无线电映射、IP 承载及业务逐跳转发。当前不构成完整 OLSRv2 实现，也未实现 RFC 7183 安全机制、RFC 7187 可选裁剪及 RFC 7466 二跳暂存优化。
