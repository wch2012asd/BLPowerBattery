# 设备兼容性与测试

当前为 1.0.2。下面的“已实现”指代码和合成协议样本测试通过，不能等同于已完成型号实机认证。

| 层级 | 已实现范围 | 实机状态 |
| --- | --- | --- |
| Windows 属性 | 当前存在的 BTH / USB / HID 设备电量属性 | 本机 AJ159 APEX 蓝牙读取成功 |
| 标准 HID | Generic Device Controls 0x06 / Battery Strength 0x20，Feature 与 Input 报告 | 接口枚举已验证；有电量报告的硬件待测试 |
| SteelSeries | VID 1038，PID 1260（Arctis 7）、12AD（Arctis 7 2019）；接口 5 的厂商集合 | 协议样本测试通过，实机待测试 |
| Logitech | VID 046D，PID C52B / C532 / C539；Usage Page FF00、Usage 2；HID++ 2.0 功能 1004 / 1000 | 协议样本测试通过，实机待测试 |
| ASUS | VID 0B05，PID 1ACE（ROG Omni 接收器）；接口 2 厂商集合（FF00+），Report ID 03，命令 12 07 | 协议样本测试通过，实机待测试 |
| MACHENIKE | VID 369B，官方驱动 12 个 PID 白名单；Usage Page FFA0、Usage 2；命令 A0 50，应答 A1 50，电量位于 [8] | 协议样本测试通过，实机读取 98% 与官方驱动一致 |
| Razer | VID 1532，PID 007A / 007B（Viper Ultimate 有线 / HyperSpeed 接收器）；接口 0 鼠标集合，91 字节 Feature 报告，命令 07 80，电量位于参数 [1]（0~255 换算为百分比） | 协议样本测试通过，实机读取 83%（无官方软件对照） |
| MCHOSE | VID 3837，PID 1018（K7 V2 Pro 2.4G 接收器）；Usage Page FF01、Usage 1；被动监听 0x0d 推送帧，电量位于 [11] | 协议样本测试通过，实机推送帧 81% 与官方 M HUB 一致 |
| AUSDOM | VID 3554，PID F517（Nona 2.4G 接收器）；接口 1 厂商集合 FF02 / Usage 2；被动监听 17 字节推送帧，命令 `04`（BatteryLevel）：`[6]` 原始电量、`[7]` 充电标志、`[8-9]` 电压 mV，按官方电压表换算百分比；帧校验 sum ≡ 0x55 | 协议样本测试通过；实机 3922 mV → 56%，与官方网页驱动一致 |

Logitech 每个配对槽位动态发现电量功能，最多读取 6 个槽位；暂显示“Logitech 无线设备 N”。接收器型号匹配不保证每个配对设备都支持这些功能。暂不支持 HID++ 1.0、Bolt、仅电压/粗略等级上报、其他接收器 PID。不会把未知电量伪造为 0%。

SteelSeries 暂不覆盖 Nova / 7+ / Pro。请求仅查询电量，不写入设备配置；目前协议未提供明确离线/充电标志，接收器可能返回缓存电量，关机和重新连接行为需重点实测。

ASUS 协议依据用户提供的 G-Helper 参考实现（ROG Keris II Ace / 月刃2 ACE 的 Omni 接收器）：64 字节 Output Report `[03 12 07]`，电量位于响应 `[5]`，充电状态位于响应 `[10]`（按 0/1 解析，语义待实机确认）。仅匹配 PID 1ACE 接收器的接口 2 厂商集合，不覆盖有线直连、蓝牙及其他接收器 PID；鼠标休眠时接收器能否应答需重点实测。

MACHENIKE（机械师 L8 系列）协议依据官方驱动日志 `Iton_HIDMOU_Com_x86`：接收器厂商通道 Usage Page `0xFFA0` / Usage `2`（COL05），In/Out Report ID 分别为 `A1` / `A0`，报告长度 64 字节；发送 `[A0 50 ...]`（`report_device_status`）后收到 `[A1 50 ...]`，电量为响应字节 `[8]`（0~100，`0xFF` 视为无效）。该字段已与官方 L8 Driver 界面读数对照确认（98%）。仅匹配官方驱动支持的 12 个 PID（00A3 / 00B4 / 0013 / 0014 / 0053 / 0054 / 0043 / 0044 / 0133 / 0154 / 0123 / 0144），不写入任何配置；充电状态字段未确认，暂显示未知。

Razer（Viper Ultimate，VID `1532`，PID `007B` 接收器 / `007A` 有线）协议依据 openrazer 参考实现与本机实测帧：MI_00 鼠标集合（Usage Page `0x0001` / Usage `0x02`）携带 91 字节 Feature 报告（报告 ID 字节 + 90 字节 Razer 报告；该集合 Out 长度为 0，走 Feature 通道）。90 字节布局：`[0]` 状态、`[1]` 事务 ID（本型号 `0xFF`）、`[2-3]` remaining_packets、`[5]` 数据长度、`[6]` 命令类、`[7]` 命令 ID、`[8-87]` 参数、`[88]` CRC（字节 `[2..87]` 异或）。电量查询为命令类 `0x07` / 命令 ID `0x80` / 数据长度 `02`，经 `HidD_SetFeature` + `HidD_GetFeature`（间隔约 60 ms）收发，应答校验命令类/ID 与 remaining_packets，状态 `01`/`02` 视为有效；电量为参数 `[1]`，原始值 0~255 换算为百分比。该帧格式与 CRC `0x85` 已在本机对真实接收器实测确认，唤醒后读取到状态 `02` 与电量 83%（无 Razer 官方软件可对照）；鼠标休眠时返回状态 `04`（TIMEOUT），按“无电量”处理而非报错。仅查询电量，不写入任何配置；不覆盖其他 Razer 型号。有线直连（007A）与其他型号待实测。

MCHOSE（K7 V2 Pro，VID `3837`，PID `1018` 2.4G 接收器）协议依据官方 M HUB 网页端源码与本机实机抓包：厂商集合 Usage Page `0xFF01` / Usage `1`（64 字节 Input 报告，Report ID `4D`）。官方网页端的电量命令（`sendReport(0, 55 30 A5 0B 2E ...)`，应答 `AA 30`、电量 `[8]`）在 Windows 上被驱动拒绝（合法长度的 reportId 0 输出写入一律 `ERROR_INVALID_PARAMETER`，Feature 读回被设备 NAK），因此本实现改为**纯被动监听**：接收器在鼠标唤醒/活动期间以约 1 帧/秒推送状态记录，其中 `0x0d` 记录在 `[8]=02`、`[9]=00` 时电量位于 `[11]`（0~100），且观测到 `[21]` 恒为电量+8（用作交叉校验）；休眠变体（`[8]=00`、`[9]=02`）不携带电量，按“无电量”处理。该字段已与官方 M HUB 显示值逐帧对照确认（未充电 81%、充电 81→82% 同步）。充电状态无法从该记录区分，暂显示未知。不发送任何厂商命令、不写入配置；仅匹配 PID 1018，其他 MCHOSE 型号（老接收器 0x100A、A7 V2 等使用不同协议）待实测。鼠标长时间休眠时推送停止，读数可能缺失，属预期行为；**建议在使用该鼠标的活动期内点“立即刷新”，动一下鼠标后再刷新即可再次命中推送帧**。与官方客户端一致，本程序会缓存最近一次推送读数（存于系统临时目录，24 小时内有效）：某次扫描未命中推送时显示缓存值，命中时自动更新——因此首次显示仍需命中一次推送，之后每次自动刷新均有读数。

AUSDOM（Nona 2.4G 接收器，VID `3554`，PID `F517`）协议依据官方网页驱动 [ausdomhub.com](https://ausdomhub.com/) 源码（`assets/index-*.js`）与本机实机抓帧：接口 1 的厂商集合 Usage Page `0xFF02` / Usage `2`（COL05，In/Out 各 17 字节）在鼠标唤醒期间持续推送状态帧（约每秒 2 帧）。帧结构：`[0]=0x08` 报告 ID、`[1]` 命令、`[2]` 状态（`0` 为正常）、`[16]` 校验；校验规则为**全部 17 字节之和 ≡ `0x55`（mod 256）**（驱动侧 `Ue()` 计算 `85 - sum(data[0..14])` 后再减去报告 ID）。命令枚举：`1` EncryptionData、`3` DeviceOnLine、`4` BatteryLevel、`8` ReadFlashData（256 字节分片转储）、`14` GetCurrentConfig、`18` ReadVersionID 等。电量帧（命令 `4`）字段为 `[6]` 设备原始电量、`[7]` 充电标志（`1` 为充电中）、`[8-9]` 电压（大端 mV）。

**百分比按官方电压表换算**，而非直接使用 `[6]`：驱动在电压非零时使用 `O1(voltage, charging)` 在电压表 `Er = [3050, 3420, 3480, 3540, 3600, 3660, 3720, 3760, 3800, 3840, 3880, 3920, 3940, 3960, 3980, 4000, 4020, 4040, 4060, 4080, 4110]`（每档 5%）上插值，超过 4110 mV 时未充电记 100、充电记 99。实机对照：抓到的帧电压 3922 mV、设备原始电量 50，换算得 56%，与官方页面显示的 56% 一致（11:34 电压降至 3918 mV 时换算为 55%）。官方另有一层基于时间与 localStorage 的平滑（`sg`/`rg`/`ng`，使显示值缓慢跟随），本实现**不复现**该平滑，直接显示当次电压换算值，因此与官方可能存在瞬时 1~2 个百分点的差异。

实现为**查询 + 被动监听**：先发送官方驱动同款的只读电量查询（`sendReport(8, [04,0,…,0,49])`，即报告 ID `8`、命令 `4`、校验 `0x49`，与官方每 1.5 秒的轮询完全一致，只读取状态、不写入任何配置），再监听应答帧（窗口 2 秒）。**必须主动查询**：实机验证鼠标空闲时 20 秒内没有任何推送帧，而查询发出后应答在毫秒级返回；输出报告不可用（如被独占）时自动退回纯被动监听。鼠标休眠无应答时不产生读数（按“无电量”处理而非报错）。接口 1 的 `0xFF04` 通道可被动读出 8 字节 Feature 报告（rid `0x06`，恒为 `06 00 00 64 64 64 35 71`），字段含义未确认（三个 `0x64` 与官方读数不符），未使用；`0xFF06`（49 字节双向通道）无自发流量，未使用。仅匹配 PID F517 的接口 1 / FF02 集合，其他 AUSDOM 型号待实测。

标准 HID 依照系统解析的描述符确定报告长度、ID、逻辑范围和字段。Feature 失败后尝试 Input；仅读取首个可用电量字段，不解释厂商自定义字段或一个集合内的多电池语义。USB/HID 本身不能证明设备一定使用 2.4G。所有来源的读数在合并层统一过滤：电量 0% 视为休眠/无数据哨兵值（接收器在配对设备休眠时常报 0），不显示该卡片，设备列表为空时显示“未检测到无线设备”占位内容。

## 运行诊断

在项目根目录执行：

```powershell
python scripts/diagnose.py --output battery-diagnostics.json
```

也可以双击 `scripts/diagnose.bat`。诊断无需安装 PySide6。输出包含设备 VID/PID、固件版本、HID usage、标准电量字段、匹配适配器、错误及读数。实例路径被替换为散列标识，不导出原始序列号或 HID 路径。

- `ok`：得到有效读数。
- `unsupported`：无标准电量字段，也没有匹配当前厂商适配器。
- `no-battery`：存在适配路径，但设备未返回有效百分比（例如休眠或只上报粗略等级）。
- `query-failed` / 错误文字：报告读取或访问失败。
- `timeout`：单接口工作进程超时，已终止回收。
- `scan-budget-exhausted`：本轮时间用尽，该接口未执行；再次刷新重试。

单接口最多 3 秒，总 HID 扫描预算 20 秒，并发 4 个工作进程；枚举单独限时 4 秒。Windows 属性结果先显示，随后补充 HID 结果。未知设备只检查标准描述符，不发送厂商查询。与官方软件同时运行时可能遇到独占占用，应分别测试开启和关闭官方软件的情况。

## 实机测试记录建议

每个型号记录设备名、接收器 VID/PID、固件、Windows 版本、官方软件显示值与本程序显示值，并附诊断 JSON。依次检查：正常连接、低电量、充电、休眠唤醒、关机、接收器拔插、同接收器多设备、官方软件同时运行。报告错误电量时注明是否曾长时间断连。

## 协议依据

实现根据协议常量与字段布局独立编写，没有引入外部项目源码或依赖。

- [Microsoft HID API](https://learn.microsoft.com/en-us/windows-hardware/drivers/hid/hid-api)
- [HidD_GetFeature](https://learn.microsoft.com/en-us/windows-hardware/drivers/ddi/hidsdi/nf-hidsdi-hidd_getfeature)
- [HeadsetControl Arctis 7 定义](https://github.com/Sapd/HeadsetControl/blob/master/lib/devices/steelseries_arctis_7.hpp)
- [HeadsetControl SteelSeries 传输协议](https://github.com/Sapd/HeadsetControl/blob/master/lib/devices/protocols/steelseries_protocol.hpp)
- [Solaar HID++ 功能发现和电量字段](https://github.com/pwr-Solaar/Solaar/blob/master/lib/logitech_receiver/hidpp20.py)
- [G-Helper（ROG Omni 接收器电量查询参考，Keris II Ace / PID 1ACE）](https://github.com/seerge/G-Helper)
- 机械师 L8 Driver 官方驱动日志（`Iton_HIDMOU_Com_x86`，命令 0x50 `report_device_status` 与 rawdata 字段解码）
- [openrazer razerchromacommon.c（0x07/0x80 电量命令与 CRC 计算）](https://github.com/openrazer/openrazer/blob/master/driver/razerchromacommon.c)
- [openrazer razercommon.h（90 字节报告布局与状态码）](https://github.com/openrazer/openrazer/blob/master/driver/razercommon.h)
- AUSDOM Nona 接收器（VID `3554` / PID `F517`）：[官方网页驱动 ausdomhub.com 源码](https://ausdomhub.com/)（命令枚举、帧校验 `sum ≡ 0x55`、BatteryLevel 字段与电压表 `Er`）+ 本机实机被动抓帧对照
- [Microsoft HidD_SetFeature](https://learn.microsoft.com/en-us/windows-hardware/drivers/ddi/hidsdi/nf-hidsdi-hidd_setfeature)
- MCHOSE K7 V2 Pro：官方 M HUB 网页端源码（`getBatteryInfo` → `55 30 A5 0B 2E` 查询、`AA 30` 应答布局）与本机实机抓包（`0x0d` 推送帧 `[11]` 电量与官方显示值逐帧对照）；reportId 0 通道在 Windows 被拒的实测结论见上文

后续适配新型号应先确认协议、接口和响应字段，再加入白名单与协议测试；不能只添加一个 VID/PID 就宣称兼容。
