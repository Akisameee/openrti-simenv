# Base protocol consolidation

Goal: 将原有 JSON 语义消息协议明确归入 ProtocolType.Base。

用户已确认四份 base/offline 场景统一使用 Base。枚举名称沿用现有 Base，不增加 BASE 别名。

- [x] 将 semantic.py 中的旧实现迁移为 base/component.py 的 BaseProtocolComponent，保留字节格式与按时间发送行为。
- [x] 默认工厂只注册 Base；Unknown、Converter 不是电台协议，Link11/Link16 等各自实现注册。
- [x] 旧场景的节点、电台、频段统一 Base；默认频段及生成脚本同步更新，数值和节点位置不变。
- [x] TDMA 演示使用 Base + 固定 TDMA，继续测试调度；更新对应测试引用和说明。
- [x] 静态核对迁移与差异。编写回归测试供用户运行，不执行测试或仿真，不重新生成随机场景。

迁移只调整协议标记和频段名称；未运行生成脚本、测试或仿真。
