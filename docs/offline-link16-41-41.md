# 全 Link16 场景配置：41 对 41

文件：`resources/init_envs/offline_link16_41_41.json`。

`Link16ProtocolComponent` 已将 Heartbeat 映射到本项目 J2.2 仿真布局，
含 JTIDS 头共 36 字节，接收后恢复位置心跳。发送由既有 `FixedTDMAProtocolComponent` 控制，
Link16 必须配置固定时隙表。结构与字段依据见 `docs/link16-codec.md`、`docs/link16-j22.md`。
尚未实现完整 Link16 业务报文、分片、跳频或入网同步。

当前仅支持 Heartbeat；Topology、Task 等其他发送类型按 `MessageType` 在每个组件实例中
记录一次 error，然后忽略，不生成无线帧或占用时隙。因此本场景目前用于验证位置心跳，
原有拓扑广播与任务消息不会通过 Link16 传输。

通过原入口运行（初始化后按空格开始）：

```bash
uv run run_visualization.py --config resources/init_envs/offline_link16_41_41.json > /tmp/link16.log 2>&1
```

如需查看 `[tdma]` 和 `[scheduler]` 调试日志，将配置的 `log_level` 设为 `10`。
TDMA 在消息到达时预约并立即提交未来帧；`RESERVE`/`TX` 的 now 可以早于 start。
发送侧不再产生时隙准备或帧提交 scheduler 事件，接收与信号结束仍按逻辑时间调度。

## 规模与业务

复制自现有 `offline_41_41.json`，保留节点 UID、名称、位置、目标、业务类型、
电台 ID、数量、功率、调制、天线、业务周期及联邦成员数量。
红蓝各 41 个节点：1 指挥、15 侦察、10 打击、10 干扰、5 通信。
每节点 4 对电台，总计 328 个发射机与 328 个接收机。
节点、电台和可用频段均标记为 Link16，外部协议模拟服务保持关闭。

`UnitType` 决定业务行为，与 `ProtocolType` 没有固定映射。
电台的 protocol_type 选择协议组件；节点的 protocol_type 参与组网兼容性判断。
因此 Command、Recon 等任一业务类型都可以使用 Link16。

## 频段与时间表

- 可用频段：960–1215 MHz，业务信道划分间隔 3 MHz。
- 红方组网频段：969–972 MHz；蓝方：975–978 MHz。
- 每队单独一张固定表，每节点分配一个 0.0078125 秒时隙。
- 红方时隙顺序 UID 0–40，蓝方 UID 41–81。
- 两张表的 epoch 均为 0.125 秒，周期均为 0.3203125 秒。
- 非组网电台保留初始未激活状态，由原有业务拓扑逻辑后续分配频段。

这是框架中的静态场景配置，不构成完整 Link16 网络设计或标准符合性声明。
原场景功率和调制参数暂时保留，仍需验证 UHF 传播、收包效果及消息承载容量。
本轮没有运行仿真或测试。


## 待用户执行的检查

```bash
uv run python -m unittest discover -s tests -p 'test_*protocol.py' -v
uv run python -m unittest discover -s tests -p 'test_tdma.py' -v
```

检查覆盖 Base JSON 保留、Link16 J2.2 二进制心跳及量化、未知类型日志去重、
丢弃消息不占时隙、电台注册、消息接收及缺少时隙表的报错。
测试中的简化电台对象只用于隔离 RTI 和传播环境，不参与正式场景运行。
