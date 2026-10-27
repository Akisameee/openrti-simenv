# 全 Link16 场景配置：41 对 41

文件：`resources/init_envs/offline_link16_41_41.json`。保留红蓝各 41 个节点、每节点四对电台及原有业务类型、位置、频段与功率，使用本项目 J0.0/J2.2 编解码。

## 入口与观察

```bash
uv run python run_visualization.py --config resources/init_envs/offline_link16_41_41.json
```

初始化后按空格开始。普通终端 `WAITING_ENTRY → ACTIVE` 表示收到配置 NTR 的有效项目 J0.0；NTR 启动直接 ACTIVE。
本阶段仍假定 Clock 初始同步，不实施 RTT 或被动校时。入网与 PPLI 使用 radio_index=0 的已配频电台，其他电台不取得本计划的发送资源。

INFO 包括 STATE、ENTRY_TX、ENTRY_RX、EXPIRE；log_level=10 可查看 PPLI_TX/PPLI_RX 及 `[link16] RESERVE`。
预约日志带消息类型、NPG、Net、时隙块、槽号、字数与最终发送时刻。GUI 闪线不等于成功接收。

```python
link16 = unit.protocol_manager.components[ProtocolType.Link16]
state = link16.state
participants = link16.participants
```

## 固定网络计划

| 项目 | 红方 | 蓝方 |
| --- | --- | --- |
| NTR | UID 0 | UID 41 |
| time_origin | 0.125 s | 0.125 s |
| 入网资源 | NPG 1、Net 0、A-0-6 | NPG 1、Net 0、A-0-6 |
| PPLI 资源 | NPG 5、Net 0、B-i-6，i=0…40 对应 UID 0…40 | NPG 5、Net 0、B-i-6，i=0…40 对应 UID 41…81 |
| 每块周期 | 12 s | 12 s |
| word_capacity | 3 | 3 |
| 参与者超时 | 60 s | 60 s |
| 外层工作频段 | 969–972 MHz | 975–978 MHz |

每队 link16.resources 有 42 个专用发送块：一个入网块、41 个 PPLI 块；tx_uid 标识发送站。不配置尚未接入接收流程的 RX 列表。
所有资源的时间机会互不交叠。两队外层频段按原场景分开，没有用 Net ID 模拟真实跳频。

原 tdma.Link16、entry_interval、ppli_interval 已删除。周期从 RRN 推导，不再每 0.3203125 秒重复 UID 表；每站 PPLI 资源每 12 秒出现一次。
配置结构与两终端示例见 [固定网络资源说明](link16-networking.md)。

## 发送与生命周期

Link16 组件自行选槽，ProtocolManager 不再用 FixedTDMA 包装它。应用调用 ProtocolManager.start() 开始参与网络；组件从 Unit 本机状态生成 J2.2，并使用本机 PPLI 资源。
未知类型每类记录一次 error 后忽略，不占槽。J0.0 每个入网机会发送一条项目消息，未实现真实终端的完整入网消息对规则。
内部已知类型的报文和公共字节发送入口均经过 Link16 的状态检查、资源选择和时隙分配；纯字节入口只读取标签识别类型，不完整解码，槽尾由网络计划决定。

一槽只提交一条完整消息，按 J 字数检查容量，不合包、不跨槽分片。word_capacity 是上限，不表示已生成真实 STD/P2/P4 波形。
现有 J0.0 两字、J2.2 三字，均在三字资源内；物理持续时间和 SINR 继续由既有无线层计算，RadioSignal/ReceiveSignal 未新增字段。

预约后立即提交带未来 RTI 时间戳的 Interaction，没有槽准备事件或逐槽唤醒。
reset 停周期任务、清参与者，但不能撤回已提交信号；RTI 预约区间保留，恢复后不重复占槽。
周期任务统一随状态切换创建和取消：ACTIVE 下发布 PPLI，NTR 另发布 J0.0；离开 ACTIVE 后停止后续生成报文。
参与者记录来自实际收到的 payload，不查询其他 Unit 真值，不证明双向连通，也不生成 Base 拓扑。
last_received 使用 Clock.to_monotonic(receive_time) 保存接收事件的单调时刻，超时与 Clock.monotonic_time 比较；网络校时不改变记录年龄。Clock.time 继续用于 TDMA 的网络时刻，当前尚无漂移模型。

严格接收门控尚未实现；动态时隙、时间同步、中继和路由未接入。
J 系列业务字段仍是有标注的项目定义，不因资源计划改造而成为完整标准格式。

原生入网报文在 Link16 内部按已知类型选槽，以最终预约的发射时刻编码时间声明，随后立即提交 ScheduledFrame。PPLI 保留生成报文时的位置采样，不等待发射时刻重新读取位置。
周期发布由协议组件维护，Unit 无须逐次触发。公共心跳消息与枚举项已删除，PPLI 不再经过应用 Message 编解码。
组件的 receive 调用 Codec 解码并处理协议行为，按需交付应用消息；不再要求组件实现 decode 到应用 Message 的接口。
ProtocolManager.send_to 目前只提供发送电台选择，Link16 未实现该选择接口；它不代表已有端到端寻址或多跳转发。

## 由用户运行的检查

```bash
uv run python -m unittest discover -s tests -p 'test_link16_*.py' -v
uv run python -m unittest discover -s tests -p 'test_tdma.py' -v
uv run python -m unittest discover -s tests -p 'test_base_*.py' -v
uv run python -m unittest discover -s tests -p 'test_protocol_clock.py' -v
```

本轮只作静态审阅，没有运行测试、仿真或性能测量。
