# BLEKey-8Bit v3.0 后续开发计划（Neon 评审修订版）

> 评审：经 **Gemini Neon** 复核，评审报告由 Chief（Mac Mini）回传；本文件为按评审意见调整后的计划。
> 评审原文见 `docs/plan-review-request.md`（我发出的问题与原始计划）与本文件"评审结论"章节。

## 零、精简定稿（按个人轻量小项目定位，2026-12-23）

按「个人自用、轻量稳定」的项目定位，最终只保留并完成 **Phase 0 + 5 项轻量收尾**：

- **已完成 Phase 0（测试基座 + 高危止血）**：`tests/` 桌面 `unittest` + MicroPython mock；`settings.py` 集中校验与真原子写 + `.tmp`/`.bak` 恢复；`/api/macro/USER%3A` URL 解码；`ble_name` ≤18 UTF-8 字节；后端双关口拦截 GPIO 6–11；去掉未知宏误降级 `F12_AUTO`；`_IRQ_GET_SECRET` 校验 `sec_type` + 延迟原子落盘；引用计数 6KRO + task token 消除竞态；`.b-trig`/`.b-hold` 徽章分离、跨图层引用统计、脏标记拆分。
- **已完成 5 项轻量收尾**：
  1. `main.py` 配置模式先停 BLE + `gc.collect()` 再连 WiFi/AP（降低双射频峰值内存；失败则直接重启回 BLE）。
  2. `main.py` 逐键非阻塞时间戳去抖（去掉串行 `await asyncio.sleep_ms(debounce_ms)`）。
  3. `web_config.py` + `main.py` 配置模式空闲超时自动重启（默认 10 分钟无 HTTP 请求）。
  4. `tools/build_gz.py` + `web_config.py` `.html.gz` 预压缩协商传输（保留普通 `.html` 回退）。
  5. `macro_editor.html` 修复录制器修饰键释放顺序（`recEmittedMod` 追踪，避免先松 Shift 再松 A 卡键）。
- **明确不做（按小项目定位砍掉）**：环形日志缓冲与诊断页（`/api/logs`、`/api/status`）、上一版配置回滚（`settings.json.prev`）、CSRF 头/密码脱敏/CSP/Web 口令、事件级循环（`loop_start`/`loop_end`）、子宏引用（`type:"macro"`）、多键 Chord 触发、浏览器流式 OTA 与救砖模式、GPIO 自动扫描、3 步安装向导。

---

## 一、评审基准：一个硬约束改变了原计划

**BLE 与 WiFi 在本项目中严格互斥**（经典 ESP32、无 PSRAM、堆紧张）：

- 配置模式会 `ble_hid._ble.active(False)` 关闭 BLE（`main.py:547`），暂停按键扫描，退出时 `machine.reset()` 强制重启（`main.py:575`）。
- 因此原计划中"配置网页与 BLE 同时在线"的功能 **不成立**：实时 BLE 连接监控、免重启网页热切 Profile 必须删掉。

**其他关键约束**：`web_config.py` 裸 socket、`MAX_CLIENTS=3`、`MAX_BODY_BYTES=8192`、`MIN_FREE_HEAP=3072`；`web_config.html` 已 64KB、`macro_editor.html` 已 63KB；`ble_hid` 是预编译固件库，改不了 HID Report Map。

---

## 二、A 节 Bug 列表核对结论（原 8 条 + 评审补充）

| # | 原评级 | 核对结论 | 处置 |
|---|---|---|---|
| 1 `main.py:426` finally `release_all()` 误弹其他键 | 高 | **属实 + 补充**：另有 `main.py:479-480` 松手二次释放；修饰键/普通键无引用计数；`macros.py:37`、`macro_editor.html:667,926` 会生成 `release(0,0)` 全清 6KRO；`active_tasks[idx]=None` 在 `finally` 无条件覆盖，cancel+重建时旧任务清掉新引用（孤儿任务），`tap_hold_tasks` 同类 | 修（Phase 0） |
| 2 `settings.py:58-68` 先 remove 再 rename | 高 | **属实 + 补充**：`load_settings` 不检测残留 `.tmp`；应 `rename(tmp, file)` 一步覆盖，失败再降级 `.bak`；加载失败自动恢复 `.tmp`/`.bak` | 修（Phase 0） |
| 3 `hold_macro` 不支持 CUSTOM | 高 | **部分属实（评级过高）**：`USER:<preset>` 已完整支持；正常 UI 选不到 CUSTOM；真正缺口是后端 `settings.py:188,209,424` / `web_config.py:349` 未拒绝 `CUSTOM`。改：UI 一键创建 `USER:` 并绑定，后端拒绝 `CUSTOM` | 降级 |
| 4 `main.py:480` cancel 后仍 release_all 叠加 | 中 | **属实（与 #1 重复）**，合并进 #1 | 合并 |
| 5 用户宏解析失败返回 None | 中 | **有误（方向判反）**：返回 None 是安全行为；危险的是 `main.py:54`、`main.py:65` 解析失败/未知宏名降级为 **F12_AUTO（50ms 连发 F12）** → 应统一返回 None + 告警 | 修（Phase 0） |
| 6 `save_profile` 尾部残留 | 低 | **有误（误判）**：`cleaned` 全量覆写，无残留 | 剔除 |
| 7 `/api/*` 无鉴权/CSRF | 低 | **属实**：另 `GET /api/settings` 明文返回 `wifi_password`/`ap_password`，默认 AP 无密码 | 修（Phase 1） |
| 8 `main.py:544` LED 任务泄漏 | 低 | **有误**：`main.py:538` 已 cancel；仅建议 `try/finally` 防 CancelledError | 小改 |

### 评审新发现（原计划遗漏）
1. **【高】`/api/macro/USER%3Axxx` 404**：`macro_editor.html:542,557` 用 `encodeURIComponent("USER:xxx")`，而 `web_config.py` 的 `_try_parse`（`path = first[1].split("?")[0]`）**未做 URL 解码** → `startswith("USER:")` 恒 False，方案库载入编辑器 100% 404。补 ~10 行 `%XX` 解码。
2. **【高】自定义 `ble_name` 超 18 字节**：广播头 13B、传统广播上限 31B，名称最多 18B；默认名正好 18B，但前端 `maxlength=20`、`main.py:42` `[:20]`，19–20 ASCII 或 ≥7 中文即开机 `gap_advertise` 抛异常 → 应移入 Scan Response 或按 UTF-8 字节截断 ≤18B，前后端同步。
3. **【高】后端未拦截 GPIO 6–11**：仅前端拦，API/导入备份写入后 `Pin(6,...)` 可能硬件 Flash 总线崩溃（except 捕不住）→ `settings.py` 与 `main.py:_build_config` 双关口强制拦截。
4. **【高】`active_tasks`/`tap_hold_tasks` 竞态**（见 #1 补充）。
5. **【中】`_IRQ_GET_SECRET` 忽略 `sec_type`**：`ble_hid_key.example.py` 里 `sec_type=1/2` 的 `k[1]` 相同，`main.py:180` 只比 `k[1]` 不校验 `k[0]==data[0]`；且中断内写文件非原子 → 精确匹配 `(data[0], raw_key_info)`，落盘移出 IRQ。
6. **【中】录制器修饰键释放顺序卡键**：`macro_editor.html:667,926,937` 松 Shift 后再松 A 时 `getModMask(e)=0`，漏发 Shift 释放；`(0,0,False)` 清空 6KRO。
7. **【低】UI 细节**：`.b-trig` 徽章与长按徽章共用 class（`web_config.html:763,769,877`）切换触发键误删/漏渲染；方案引用统计与删除漏查 `hold_macro` 与非 Default 图层（`web_config.html:788-795,1069`、`settings.py:362`）；切换图层 `setDirty(false)` 吞掉系统 Tab 脏标记（`web_config.html:680`）。

### 评审补充的高价值项
- **`.html.gz` 预压缩传输**：两个 HTML 各 64KB→约 15KB，`_send_file` 检测同名 `.gz` 加 `Content-Encoding: gzip`（~10 行），省 ~95KB Flash 且打开快 4 倍。
- **非阻塞逐键去抖**：`_scan_once` 串行 `await sleep(debounce_ms)` 会互相延迟、组合键易误触单键 → 每键 `last_change_ms[i]` 时间戳去抖。
- **配置模式先停 BLE 再连 WiFi + 无 HTTP 活动超时自动退出重启**：避免峰值内存 & 防误入耗电/失联。
- **同步更新 `CODE_WIKI.md`**（第 5/7/10 节仍描述旧版非 6KRO、128B 分块、LED 熄灭=配置模式）。

---

## 三、原计划 B 节逐条处置

| 原编号 | 内容 | 处置 |
|---|---|---|
| 1 | 环形日志 + `/api/logs` + 诊断页 | **合并精简**：#1+#2 合成轻量诊断；≤40 条、每条截断 100B，按键高频路径不打日志；补 Flash 剩余 `os.statvfs('/')` |
| 2 | 心跳/状态 API + 实时面板 + 网页即时切 Profile | **改**：只留静态 `/api/status`（heap/Flash/WiFi/IP/RSSI/密钥数/当前启动 Profile/告警摘要）并入 #1；**删**实时 BLE 监控、心跳轮询、网页即时切 Profile（BLE/WiFi 互斥；`/api/profile_active`、`/api/pins` 已存在） |
| 3 | 宏自定义名称/颜色、按键备注 | **改**：只做按键备注 `label`（≤16 字符，<30 行），删颜色；降到 P1 |
| 4 | API 鉴权 + CSP | **改**：先做自定义头 `X-BLEKey-Req: 1` 防 CSRF + 密码脱敏 + 兼容内联脚本的 CSP（必须含 `'unsafe-inline'`）；口令/Token 推迟到 P2 可选 |
| 5 | 子宏 `type:"macro"` | **保留 + 约束**：防循环引用、嵌套 ≤3、直接引用 `user_cache` 已解析对象省 RAM；删除方案时联动检查引用 |
| 6 | 事件级循环 | **保留，改扁平指令对** `loop_start(count≤99)`/`loop_end`（1–2 层嵌套），循环内查 `cancellable`/`auto_enabled` 防死锁 |
| 7 | 鼠标绝对模式 | **删除**（改不了预编译 Report Map，多屏支持碎片化，ROI 极低） |
| 8 | `hold_macro` 支持 CUSTOM | **改**：不新增 `hold_custom_events`；UI 一键创建/绑定 `USER:` 方案，后端拒绝 CUSTOM |
| 9 | Chord/Combo 多键触发 | **推迟 P2**（依赖非阻塞扫描重构；会给参与键加 30–50ms 延迟） |
| 10 | 录制器插入延迟/坐标/时间轴 | **改**：删"点击坐标"（依赖已砍 #7）、删"固定延迟"与"delay 事件"（已存在）；仅保留"行间快捷插入延迟"（~15 行）；时间轴降级为只读总耗时摘要 |
| 11 | Web 串口终端 | **删除**（固件已带 webrepl；裸 socket 上造轮子吃内存且引入 RCE 风险；只读日志够用） |
| 12 | OTA/文件管理 | **保留但留到 Phase 3**（现 8KB 上限装不下 24KB `main.py`/64KB HTML，必须流式分片 4KB/片 + 白名单 + 校验和；且须先在 `boot.py` 做救砖安全模式） |
| 13 | 上一版配置回滚 | **保留并升级到 Phase 1**：每次成功保存留 `settings.json.prev`，一键回滚 API |
| 14 | 3 步安装向导 | **删除**，简化为 10 行 AP 首次引导横幅（`wifi_mode==='AP' && !wifi_ssid`） |
| 15 | GPIO 自动发现/扫描 | **推迟 P2**：只能安全白名单扫描（避开 6–11/1/3/0/2/12/15/34–39/gnd_pins） |
| 16 | USBD 模式切换 | **删除**（经典 ESP32 无原生 USB OTG，属换芯片分支） |
| 17 | 电量/功耗监测 | **删除**（通用板无固定分压，ADC2 与 WiFi 冲突，ADC1 与按键冲突） |
| 18 | 数据层分流/校验集中 | **强提到 P0**（防变砖：GPIO 6–11、`trigger_pins` 非空、`ble_name` 长度、`hold_macro` 合法性） |
| 19 | 单元测试套件 | **强提到 P0 最先落地**（~50 行垫片，100% 离线覆盖 settings/macros/路由/6KRO） |

---

## 四、修订后的落地顺序与工作量（来自 Neon 评审 D 节）

### Phase 0 · 测试基座 + 高危止血（约 1.5 天）
1. 桌面 pytest + MicroPython 轻量 mock（原 #19）
2. `settings.py` 集中参数校验：GPIO 6–11、trigger 非空、`ble_name` ≤18B、`hold_macro` 合法性（原 #18 强提）
3. 高危 Bug 一次性清零：
   - `/api/macro/USER%3A` URL 解码
   - `ble_name` 截断/Scan Response
   - `_atomic_write_file` 真原子写 + `.tmp`/`.bak` 恢复（A#2）
   - 6KRO 精确释放 + `active_tasks` 竞态（A#1/#4）
   - 去掉 `F12_AUTO` 误降级（A#5）
   - `_IRQ_GET_SECRET` `sec_type` 校验
   - `.b-trig` 徽章冲突修复

### Phase 1 · 可观测性 + 安全 + 体验（约 1.5 天）
1. 轻量环形日志 + `/api/status` + `/api/logs` + 诊断面板（原 #1+#2 合并）
2. `settings.json.prev` 上一版配置回滚（原 #13 升级）
3. 自定义头防 CSRF + 密码脱敏 + 兼容版 CSP（修改版 #4）
4. `.html.gz` 传输加速 + 配置模式超时自动重启 + 按键备注 `label`（精简版 #3）
5. 非阻塞逐键去抖 + 先停 BLE 再连 WiFi

### Phase 2 · 宏引擎增强（约 1.5–2 天）
1. 事件级循环 `loop_start`/`loop_end`（修改版 #6）
2. 子宏组合 `type:"macro"` + 防环/深度限制 + 删除引用检查（#5）
3. 编辑器行间快捷插入延迟 + 长按宏一键创建/编辑 `USER:` 方案（替代 #8/#10）
4. 修复录制器修饰键释放顺序防卡键
5. 同步更新 `CODE_WIKI.md`

### Phase 3 · 按需进阶（可选，2–3 天）
1. `boot.py` 救砖安全模式 + 流式分片 OTA（安全版 #12）
2. Chord/Combo 多键触发（#9，依赖 Phase 1 非阻塞扫描）
3. 可选 Web 口令（#4 扩展）与白名单 GPIO 扫描（#15）

### 明确砍掉不做的条目
`#7` 鼠标绝对模式、`#10` 点击坐标与重型时间轴、`#11` 自研 Web 串口终端、`#14` 3 步全屏向导、`#16` USBD 模式切换、`#17` 电量 ADC 监测、`#2` 里的实时 BLE 监控与免重启热切 Profile。
