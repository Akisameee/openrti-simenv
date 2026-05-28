# hx2
- 跳频
- 时隙
- 自组网接口优化

# hx3
- 协议仿真
- 协议编解码、转换接口

好，接下来我们该添加基于scapy的协议仿真了
我clone了我之前的项目ts2，里面实现了link11和link16的报文
我现在想把他集成进scapy，与我们现在的sim_env/messages结合

现在用新的RadioTransmitter和RadioReceiver替换Antenna，这会导致大改：
1. 给unit data添加txids 和rxids: List[int]，和host uid形成双向映射
2. 添加RadioTransmitter和RadioReceiver的handler，应该结构比较类似，注意复用
3. RadioTransmitter和RadioReceiver在MonitorFederate中创建，参考add_unit和add_link，sync attr后丢弃属性所有权，天线方向由UnitFederate接管，TransmitFederate订阅
4. TopologyFederate进行相应改动，应该比之前更方便了，只需要检测RadioTransmitter和RadioReceiver的attr update里面有没有target_uid就行了，如果有的话，加进building_links里面

# hx4


# hx5
- redis bridge