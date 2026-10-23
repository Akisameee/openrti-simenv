# 全 Link16 场景配置：41 对 41

文件：`resources/init_envs/offline_link16_41_41.json`。

`Link16ProtocolComponent` 已将 Heartbeat 映射到本项目 J2.2 仿真布局，
含 JTIDS 头共 36 字节，接收后更新本机参与者表。发送由既有 `FixedTDMAProtocolComponent` 控制，
Link16 必须配置固定时隙表。结构与字段依据见 `docs/link16-codec.md`、`docs/link16-j22.md`。
已接入 J0.0 入网与周期 J2.2，Clock 初始同步且本轮不校时。
完整业务报文、分片、跳频、动态时隙和路由尚未接入。

当前仅支持 Heartbeat；Topology、Task 等其他发送类型按 `MessageType` 在每个组件实例中
记录一次 error，然后忽略，不生成无线帧或占用时隙。因此本场景目前用于验证入网和位置发布，
原有拓扑广播与任务消息不会通过 Link16 传输。

通过原入口运行（初始化后按空格开始）：

```bash
uv run run_visualization.py --config resources/init_envs/offline_link16_41_41.json > /tmp/link16.log 2>&1
```

如需查看 `[tdma]` 和 `[scheduler]` 调试日志，将配置的 `log_level` 设为 `10`。
TDMA 在消息到达时预约并立即提交未来帧；`RESERVE`/`TX` 的 now 可以早于 start。
发送侧不再产生时隙准备或帧提交 scheduler 事件，接收与信号结束仍按逻辑时间调度。

## 入网过程

普通终端按 `STOPPED → WAITING_ENTRY → ACTIVE` 转换；NTR 启动后直接 ACTIVE。
NTR 每 12 秒成对发送 J0.0。终端收到配置中 NTR 站号发出的有效 J0.0 后进入 ACTIVE，
开始每 12 秒发布自身位置 J2.2。入网前不接受 Heartbeat 业务发送，重复 J0.0 不重复创建周期任务。

J0.0 和 J2.2 由协议组件内部消费。收到 J2.2 后，使用 payload 中的报告对象、位置、
发送者站号和本地接收时间更新 `participants`。该表只说明本机收到过报告，不证明反向可达，
也不生成 Base 的拓扑树或 RadioPath 可视化边。每次 PPLI 周期清理超过 60 秒的记录，
清理最多晚一个 PPLI 周期。组件不会查询其他 Unit 的位置或使用物理发送者 ID 推导协议身份。

`reset` 取消周期任务、清空参与者并进入 STOPPED，重新 `start` 后再次入网。
已提交的未来帧仍然保留，TDMA 游标继续避开已预约区间。本阶段不处理 NTR 丢失后的退网。

每队的 `link16` 配置由 `Link16NetworkConfig` 定义，红方示例：

```json
{
  "ntr_uid": 0,
  "radio_index": 0,
  "entry_interval": 12.0,
  "ppli_interval": 12.0,
  "participant_timeout": 60.0
}
```

蓝方 NTR 为 41。`ntr_uid` 必须属于本队 Link16 时隙表；`radio_index` 选择
UnitData.txids/rxids 中的一对 Link16 电台，当前均使用已有频段的第一对。
`participant_timeout` 必须大于 `ppli_interval`；原 `heartbeat_interval` 仍供 Base 使用。

INFO 日志包含 `[protocol] STATE`（`protocol=Link16`）和 `[link16] ENTRY_TX`、`ENTRY_RX`、`EXPIRE`；
`log_level=10` 时还可查看 `PPLI_TX/PPLI_RX`。入网取决于实际收到 NTR 报文。
状态可通过 `unit.protocol_manager.get_state(ProtocolType.Link16)` 查询，
参与者表位于 `unit.protocol_manager.components[ProtocolType.Link16].codec.participants`。

## 公共接口改动

`ProtocolContext.clock` 引用 Manager 的同一个 Clock；新增的 `send_frame` 通道让组件自产
控制帧与普通 Message 共用 TDMA 预约及游标。原生输入可以是 bytes，或接收最终 RTI
发送时刻并返回固定长度 bytes 的编码器。编码器先用于容量预估，再按最终时刻编码；
长度变化则拒绝发送，不占槽。J0.0 据此将自己的时间声明写入 payload，普通 Message 仍只编码一次。
没有新增时隙准备事件，也没有修改 RadioSignal/ReceiveSignal。

## 规模与业务

复制自现有 `offline_41_41.json`，保留节点 UID、名称、位置、目标、业务类型、
电台 ID、数量、功率、调制、天线及联邦成员数量。Link16 周期由新增入网参数单独配置。
红蓝各 41 个节点：1 指挥、15 侦察、10 打击、10 干扰、5 通信。
每节点 4 对电台，总计 328 个发射机与 328 个接收机。
节点、电台和可用频段均标记为 Link16，外部协议模拟服务保持关闭。

`UnitType` 决定业务行为，与 `ProtocolType` 没有固定映射。
电台的 protocol_type 选择协议组件；Link16 的入网角色由 link16.ntr_uid 指定。
因此 Command、Recon 等任一业务类型都可以使用 Link16。

## 频段与时间表

- 可用频段：960–1215 MHz，业务信道划分间隔 3 MHz。
- 红方组网频段：969–972 MHz；蓝方：975–978 MHz。
- 每队单独一张固定表，每节点分配一个 0.0078125 秒时隙。
- 红方时隙顺序 UID 0–40，蓝方 UID 41–81。
- 两张表的 epoch 均为 0.125 秒，周期均为 0.3203125 秒。
- 其余电台保持未配频，本阶段未使用。

这是框架中的静态场景配置，不构成完整 Link16 网络设计或标准符合性声明。
原场景功率和调制参数暂时保留，仍需验证 UHF 传播、收包效果及消息承载容量。
本轮没有运行仿真或测试。


## 待用户执行的检查

```bash
uv run python -m unittest discover -s tests -p 'test_link16_*.py' -v
uv run python -m unittest discover -s tests -p 'test_tdma.py' -v
uv run python -m unittest discover -s tests -p 'test_base_*.py' -v
```

检查覆盖入网、协议身份来源、重复入网、发送时间声明、参与者超时及停止重启，
以及 TDMA 原生编码器、Base JSON、Link16 J2.2、未知类型日志去重和电台注册。
测试中的简化电台对象只用于隔离 RTI 和传播环境，不参与正式场景运行。
