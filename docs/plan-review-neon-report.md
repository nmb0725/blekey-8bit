# Neon 评审回执（Chief 回传，原文摘录）

来源：`orca orchestration check` 收到的 `msg_65ac520be3cc`（Chief on Jiang的Mac Mini，`orca_session_id:eb162a68-32bb-4ab0-aafa-dfbd0f2056f9`）。
评审者：Gemini Neon（代码只读核查，未修改仓库）。

## 核心结论
- BLE 与 WiFi 严格互斥（`main.py:547` 关 BLE、`main.py:575` 退出强制 reset）→ 实时 BLE 监控、免重启网页热切 Profile 不成立。
- A 节 3 处误判：第 5 条方向判反（真正危险是解析失败降级 `F12_AUTO` 连发）、第 6 条无尾部残留、第 8 条 LED 任务已清理；第 3 条评级偏高。
- 新增高危：`/api/macro/USER%3A` 404（未 URL 解码）、`ble_name` >18 字节开机崩溃、后端未拦 GPIO 6–11、`active_tasks` 竞态。
- 优先级重排：测试基座（#19）与参数校验（#18）提到 Phase 0；上一版配置回滚（#13）提到 Phase 1。
- 砍掉：鼠标绝对模式、点击坐标/重型时间轴、自研 Web 终端、3 步向导、USBD、电量 ADC、实时 BLE 监控与网页热切。OTA 留到 Phase 3 且须流式分片 + 救砖模式。

完整报告见本会话记录；本文件为归档摘要，供后续对照。
