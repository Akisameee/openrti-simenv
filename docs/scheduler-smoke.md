# Scheduler 小场景检查

从项目根目录运行，使用项目原有 OpenRTI Python 绑定和地形数据环境。
先启动 RTI 节点（如果已经启动则不需要重复启动）：

```bash
bash run_node.sh
```

另一个终端启动现有可视化入口并保存完整日志：

```bash
uv run run_visualization.py --config resources/init_envs/scheduler.json > /tmp/scheduler.log 2>&1
```

窗口初始化完成后按空格开始，再按空格可暂停。场景上限为 5 秒逻辑时间，
速度上限为 1 倍；所有仿真成员退出后窗口关闭。不带 `--config` 时仍加载原来的
`offline_41_41.json`。

## 场景

两个静止 Base 节点（UID 1、2）各有一对同频全向电台，分别由两个 UnitFederate
管理。保留一个 MobilityFederate、TransmitFederate 和 TopologyFederate，
使用现有初始化、对象同步、调度和时间推进流程。没有指挥节点，不触发任务分配。

- 更新周期：0.125 秒。
- 心跳周期：0.4375 秒，刻意不取更新周期的整数倍。
- lookahead：0.0009765625 秒。
- 日志级别：10（DEBUG），主进程和仿真成员均生效；改回 20 可关闭逐事件日志。

以上时间取二进制可精确表示的值，方便第一轮核对；不是数据链标准时序参数。
电台的 Link11 标签仍使用现有 SemanticJsonProtocolComponent，心跳只用于触发
定时发射、传输完成和接收事件，不验证载荷编码，也不表示已实现 Link11 轮询。
本配置没有覆盖 Link16 时隙。

## 看日志

每行带进程名；事件 handle 只在各自进程内唯一，应结合进程名与 owner（节点 UID）看。

| 标记 | 含义与观察点 |
| --- | --- |
| `START` | 成员完成初始化并配置调度；Unit/Transmit 为 nmr，Mobility/Topology 为 tar |
| `SCHEDULE` | 初次入队，包含 at、interval、priority、owner、callback |
| `REQUEST` | 发起时间推进，包含 current、target 和 next_event |
| `GRANT` | 已获 RTI 授时；early=True 表示在请求目标之前获授时 |
| `EXECUTE` | 即将执行回调；scheduled 是计划时间，granted 是当前逻辑时间，late 是二者之差 |
| `REPEAT` | 周期回调成功返回后安排下一次执行，handle 保持不变 |
| `CANCEL` | 取消事件；本静态场景不主动触发取消 |
| `FAILED` | 回调抛异常，后面带堆栈 |
| `STOP` | 下一个推进目标超过 max_run_time，成员结束调度循环 |

优先确认：

1. 五个仿真成员均出现 START，时间持续向前推进。
2. `BaseUnit.update` 每 0.125 秒执行；`BaseUnit.heartbeat` 每 0.4375 秒执行。
   按现有初始相位算法，UID 1 首次在 0.125 秒、UID 2 首次在 0.25 秒执行心跳。
3. 发射引发 TransmitFederate 的提前授时，并入队 `_process_ready_radio_signals`；
   成功收包后，UnitFederate 入队 `_on_receive_signal.<locals>.<lambda>`。
   后续心跳应能在两个更新时刻之间执行；不能仅凭周期 update 在跑就认定收发调度正常。
4. 同一进程 GRANT 的 granted 不倒退；正常按时执行的 EXECUTE 应有 late=0
   （日志显示到小数点后九位）。若非零，保留附近 REQUEST/GRANT/SCHEDULE 日志定位。
5. 各成员接近或到达 5 秒时出现 STOP，无 FAILED 或其他异常。
   现有推进循环在下一个目标超界时退出，最后授时不一定恰好是 5 秒。

这是人工观察用的小场景，未自动断言测试通过，也没有覆盖取消、优先级和所有边界情况。
接收仍经过原来的传播/信噪比逻辑，不能要求每个心跳都成功接收。
如果卡住，请保留完整 `/tmp/scheduler.log`，尤其是最后一次 REQUEST 及其后的记录。

## 现有框架限制

通用 HLA 子进程 worker 会捕获异常并写日志，进程退出码不一定反映失败。
因此窗口退出或退出码为 0 都不能单独视为检查通过，需查看日志。此次没有修改这个行为。

本轮仅作静态审阅，未启动仿真或执行测试，运行结果由实际 OpenRTI 环境确认。
