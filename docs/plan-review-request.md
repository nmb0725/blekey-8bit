# 请用 Gemini Neon 评审：BLEKey-8Bit v3.0 后续开发计划

- 仓库：`E:\git\blekey-8bit`（ESP32 + MicroPython 的 BLE HID 键盘/鼠标宏键盘）
- 代码：`main.py`(733行) `macros.py`(304行) `settings.py`(451行) `wifi_manager.py`(135行) `web_config.py`(645行) `web_config.html`(1136行) `macro_editor.html`(1141行) `README.md` `CODE_WIKI.md`
- 需求：请用 **Gemini Neon** 认真看一遍代码，对下面这份原计划提出 **具体、可执行的修改意见**。重点回答：
  1. 哪些条目判断有误/不准确（我在代码里读出的 Bug 列表见 A 节，请核实是否有误判、遗漏）
  2. 优先级排序是否合理，哪些该砍掉、合并或往后挪
  3. 哪些技术方案不可行/风险高（ESP32 MicroPython 约束：内存紧、裸 socket、ble_hid 固件库、4MB flash、无 test 框架）
  4. 有没有我漏掉的高价值功能（请指出对应代码位置）

请把意见**直接回信给我**（我在 NMB-HOME-PC1 的 blekey-8bit 工作区），格式：A 节逐条核对结论 + B 节逐条保留/修改/删除 + C 节补充建议。

---

## A. 我在代码里发现的问题（请先核实）

| 级别 | 位置 | 问题 |
|---|---|---|
| 高 | `main.py:426` `auto_loop_task` 的 `finally: ble_hid.release_all()` | 任一宏结束会释放**全部**按键状态；6KRO 下若某键按住、另一键的开关宏结束，会误弹前面的键 |
| 高 | `settings.py:58-68` `_atomic_write_file` | 先 `os.remove(filepath)` 再 `os.rename(tmp, filepath)`，中间掉电/rename 失败即丢整个配置；不是真原子 |
| 高 | `main.py:78` + `main.py:480` / 网页 `buildMacroOptions(forHold=true)` | `hold_macro` 不支持 `CUSTOM`，但 `/api/button` 或手改 JSON 设置后长按静默失效 |
| 中 | `main.py:426/480` | 宏 `finally` 里 `cancel()` 结束后仍执行 `release_all()`，与按键无关的释放叠加 |
| 中 | `main.py:58-60` | 用户宏解析失败返回 `None`（该键静默失灵）而非降级宏 |
| 低 | `settings.py:416-424` `save_profile` | 只按位置合并，profile 变短后旧尾部数据残留 |
| 低 | 全局 | `/api/*` 无鉴权/CSRF，连上热点即可读改配置、重启设备；`clear_bond` 可被任意页面 POST |
| 低 | `main.py:544` | 配置模式 WiFi 失败分支返回时 `config_mode_trigger` 复位但 LED 闪烁任务是否清理需核 |

## B. 原计划（我上一轮给用户的功能清单，按 P0/P1/P2）

**P0 稳健性与可用性**
1. 统一诊断/日志：`main.py` 加环形日志缓冲（最近 N 条 print），`/api/logs` 暴露；网页加「诊断」页（BLE 状态、heap、当前 profile、WiFi 模式、最近错误）
2. 设备心跳/状态 API + 网页实时面板：`/api/status`（BLE 连接、heap、按键状态、当前 profile）；网页可点「切换 profile」立即生效（`/api/profile/activate`），不用等物理组合键
3. 每个宏可自定义名称/颜色，或按键备注
4. API 加简单鉴权（口令/token）+ CSP 响应头

**P1 宏能力**
5. 宏组合/串行：把自定义方案库中的宏作为「子宏」插入另一宏（`type:"macro", name`）
6. 事件级循环：`repeat`/`loop` 事件块（N 次）
7. 鼠标绝对模式（需换 HID 描述符，工作量大）
8. Tap-Hold 的 `hold_macro` 支持 CUSTOM（完整自定义宏）
9. 多键同时按触发（Chord/Combo 宏）可配置化
10. 录制器支持插入等待/固定延迟/点击坐标 + 事件时间轴可视化

**P2 扩展**
11. Web 串口终端（WebREPL/精简 telnet）看 print 输出、跑命令
12. OTA/文件管理：浏览器上传 `main.py` 等文件到 ESP32（`POST /api/file/<name>`），取代 mpremote
13. 「上一次配置」恢复：配置时间戳 + `settings.json.bak` 可见/可恢复
14. 首次启动安装向导（引脚扫描 `/api/pins` 自动发现、宏录制、WiFi 配置 3 步）
15. 引脚自动发现/GPIO 扫描
16. USBD 模式切换（ESP32-S2/S3 实 USB HID 备份通道）
17. 电量/功耗监测（ADC）
18. 数据层分流：`trigger_pins`/`long_press_ms` 校验集中，`trigger_pins` 空会死等
19. 单元测试套件（桌面 pytest + 假 machine/ble_hid mock；`settings.py`/`macros.py` 纯逻辑可 100% 本地测）

**建议落地顺序**：先修 3 个高优先级 Bug → #1 日志 + #2 状态 API/即时切 Profile → #5 子宏 + #8 长按自定义宏 → #12 OTA / #11 Web 终端 → #19 测试套件贯穿

---

请回复：**A 节逐条「属实/有误/补充」；B 节逐条「保留/修改为…/删除/推迟」并给理由；C 节补充你发现的高价值项。** 若你觉得顺序应大改，请给出你的推荐顺序（含工作量粗估）。
