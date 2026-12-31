# ESP32（经典款）+ MicroPython v1.25 开发注意事项

本文档记录 **BLEKey-8Bit** 在经典款 ESP32 实机开发与排错中踩过的核心硬件与固件坑，供后续维护、扩展功能或升级固件时对照遵守。

---

## 1. 硬件与固件基准

| 项目 | 实机规格 |
|---|---|
| 主控芯片 | 经典款 ESP32（`MixGo Libs with ESP32/F4`，4 MB Flash，**无 PSRAM**） |
| USB 接口 | Silicon Labs CP210x USB 转串口芯片（**无原生 USB OTG**） |
| 固件镜像 | [`bin/Generic_ESP32_lib-v1.25.0.bin`](../bin/Generic_ESP32_lib-v1.25.0.bin)（MicroPython v1.25.0 / ESP-IDF v5.3.3，内置 `ble_hid`） |
| 硬件约束 | 仅支持 **BLE HID** 无线键鼠模拟；板载 USB 只能用于供电、烧录与串口调试，无法刷成免驱 USB 键盘/鼠标 |

> 如需「原生 USB HID + BLE HID」双模，必须更换为 **ESP32-S3**（注意避坑：**ESP32-S2** 无蓝牙，**ESP32-C3** 仅有固定 USB-Serial/JTAG、不支持 USB HID）。

---

## 2. 双堆内存模型与扩堆红线（最核心）

在**无 PSRAM 的经典款 ESP32** 上，运行期存在两块互相竞争的内存池：

1. **MicroPython GC 堆**（`gc.mem_free()`）：存放 Python 对象、字节码和编译 AST 临时数据。
2. **ESP-IDF C 堆**（`esp32.idf_heap_info(esp32.HEAP_DATA)`）：底层 **NimBLE**（约需 **32 KB**）、**WiFi STA/AP 与 lwIP TCP 协议栈**（约需 **38–50 KB**）都必须从这里分配内存，**无法使用 MicroPython GC 堆**。

### `MICROPY_GC_SPLIT_HEAP_AUTO` 不可逆吞堆陷阱

MicroPython v1.25 默认启用自动扩堆：初始 GC 堆约 55 KB；当导入/编译较大的 `.py` 文件导致 GC 堆瞬间不足时，会从 ESP-IDF C 堆（Region 6，含两块约 55 KB 连续区）**永久划走一块 ~56 KB 内存**，且在重启前**永远不会归还给 ESP-IDF**。

本项目实机踩过的两次典型故障（均已修复）：

| 故障现象 | 根因与实测数据 |
|---|---|
| 开机循环重启：`hci inits failed` / `Core 1 panic (LoadProhibited)` | 单体 `main.py`（约 34 KB）在初始化 `MyHID()` 前导入全部模块，偷走 C 堆导致 NimBLE 可用堆降至 ~24 KB，无法完成初始化。 |
| 配置模式 WiFi 已连上并拿到 IP，但浏览器始终无法访问 80 端口 | 在同一次启动会话内从 BLE 原地关闭蓝牙再导入 `wifi_manager` + `web_config`，`gc.mem_free()` 看似仍有 ~91 KB，实际 **`idf_free` 跌至 472 B（`max_blk=136 B`）**，lwIP 饿死无法建立 TCP 连接。 |

### 必须长期守住的架构红线

1. **入口分发保持极简**：[`main.py`](../main.py)（< 1 KB）启动时检查并**立即删除**一次性标志文件 `.config_mode`（`os.remove` + `os.sync()`），保证断电或异常不会卡死在配置模式；随后按需导入单一模式。
2. **BLE 与 WiFi/Web 严格重启隔离**：
   - [`ble_app.py`](../ble_app.py) **严禁导入** `wifi_manager` 或 `web_config`，且必须在导入 `macros.py` 前先实例化 `hid_device.MyHID`（先占住 NimBLE 所需的 C 堆）。
   - [`config_app.py`](../config_app.py) **严禁导入** `hid_device`、`ble_hid` 或 `ble_app`。实机干净启动数据：干净启动 `idf_free ≈ 141 KB`（`max_blk ≈ 110 KB`），导入 `settings` / `wifi_manager` / `web_config` 并连上 WiFi STA、监听 80 端口并发响应 HTTP 后，仍稳定保留 **`idf_free ≈ 35–42 KB`（`max_blk ≈ 32–40 KB`）** 与 **`gc_free ≈ 87–96 KB`**。
3. **避免将模块重新合并成单一大文件**：单个 `.py` 体积越大，上机编译时越容易触发额外的 ~56 KB 分裂扩堆。

### REPL 快速排查堆内存片段

在 MicroPython REPL 中随时可用以下片段同时检查 GC 堆与 ESP-IDF C 堆：

```python
import esp32, gc
gc.collect()
h = esp32.idf_heap_info(esp32.HEAP_DATA)
print("gc_free=", gc.mem_free(), "idf_free=", sum(x[1] for x in h), "max_blk=", max(x[2] for x in h))
```

---

## 3. MicroPython v1.25 BLE 栈要点

### 已实机核对的 IRQ 常量

不同教程或早期 MicroPython 版本的 BLE IRQ 编号存在差异，在 [`bin/Generic_ESP32_lib-v1.25.0.bin`](../bin/Generic_ESP32_lib-v1.25.0.bin) 上实测如下（见 [`hid_device.py`](../hid_device.py)）：

| 常量 | 数值 | payload 说明与注意点 |
|---|:---:|---|
| `_IRQ_CENTRAL_CONNECT` | `1` | `(conn_handle, addr_type, addr)` |
| `_IRQ_CENTRAL_DISCONNECT` | `2` | `(conn_handle, addr_type, addr)` |
| `_IRQ_MTU_EXCHANGED` | `21` | **2 元组** `(conn_handle, mtu)`；切勿误当成 `GET_SECRET` |
| `_IRQ_ENCRYPTION_UPDATE` | `28` | `(conn_handle, encrypted, authenticated, bonded, key_size)` |
| `_IRQ_GET_SECRET` | `29` | **3 元组** `(sec_type, index, key)`；需同时支持按 `(sec_type, key)` 精确查询及 `key is None` 时按 `index` 枚举 |
| `_IRQ_SET_SECRET` | `30` | `(sec_type, key, value)`；`value is None` 表示删除 |

> 历史坑：曾误写 `_IRQ_GET_SECRET = 21`、`_IRQ_SET_SECRET = 20`，导致 MTU 协商时触发 `ValueError: need more than 2 values to unpack`，配对与回连全部失效。

### IRQ 与广播约束

- **禁止在 BLE IRQ 回调内直接做 Flash 文件读写**：在 `_IRQ_SET_SECRET` 中只更新内存字典并置 `_secrets_dirty = True`，由主循环及切入配置模式重启前调用 `flush_secrets()` 执行原子落盘。
- **广播包上限 31 字节**：扣除 Flags / Appearance / Service UUID 头后，设备名最大保留 **18 个 UTF-8 字节**，统一使用 `settings.truncate_utf8()` 截断，避免直接按字节切片截断中文多字节字符。

---

## 4. GPIO 引脚红线与电气注意

- **禁用引脚 GPIO 6–11**：连接内部 SPI Flash，误用会直接导致崩溃或重启。已在 `settings.py`、`ble_app.py`、`config_app.py` 三处双重拦截。
- **仅输入引脚 GPIO 34–39**：内部**无上拉电阻**；若用于按键，必须外接 **10 kΩ 上拉电阻到 3.3 V**。
- **启动敏感引脚（Strapping Pins）**：GPIO `0`、`2`、`12`、`15` 影响上电启动模式或 Flash 电压（例如 GPIO 12 启动时被外部拉高可能导致无法正常读 Flash，GPIO 2 连接板载 LED），接线调试时需留意默认电平。
- **软 GND 引脚（`gnd_pins`，默认 `[19, 21, 25]`）**：**[`ble_app.py`](../ble_app.py) 与 [`config_app.py`](../config_app.py) 两个模式都必须把它们拉低输出 `Pin(g, Pin.OUT, 0)`**；否则进入配置模式后，接在这些引脚上的按键会导致 `/api/pins` 检测失效且长按无法退出配置模式。

---

## 5. Flash 存储、WiFi 与 Web 服务要点

- **原子写入防掉电损坏**：[`settings.py`](../settings.py) 与 `hid_device.flush_secrets()` 统一采用「写 `.tmp` → `flush()` → `os.sync()` → `os.rename()` 覆盖（不支持时走 `.bak` 回退）」模式，启动加载时自动尝试从残留 `.tmp` / `.bak` 恢复。
- **关闭 WiFi 省电防超时**：连接 STA 或开启 AP 后立即执行 `wlan.config(pm=PM_NONE)`（[`wifi_manager.py`](../wifi_manager.py)），防止传输网页 HTML 时偶发 `ETIMEDOUT`。
- **静态 HTML Gzip 预压缩**：修改网页后运行 `python tools/build_gz.py` 生成确定性（level 9, `mtime=0`）压缩包：
  - `web_config.html`（67,577 B）→ `web_config.html.gz`（19,005 B，体积缩减约 **72%**）
  - `macro_editor.html`（64,753 B）→ `macro_editor.html.gz`（18,772 B，体积缩减约 **71%**）
  - [`web_config.py`](../web_config.py) 在请求带 `Accept-Encoding: gzip` 时优先返回 `.html.gz`（附 `Content-Encoding: gzip` 与 `Vary: Accept-Encoding`），缺失压缩包时自动回退至 `.html`。
- **非阻塞监听 + 有界阻塞发送**：`s.accept()` 使用 `settimeout(0)` 避免卡死事件循环；收完请求体后切回带超时的阻塞发送 `conn.settimeout(3)`，避免部分 MicroPython 版本下非阻塞 `send()` 返回 `None` 或抛非 `EAGAIN` 错误。
- **配置模式自动兜底退出**：无 HTTP 请求超过 10 分钟（`CONFIG_IDLE_TIMEOUT_MS`）自动重启回 BLE 正常模式。

---

## 6. 串口部署、保留配置与实机调试规范

### 增量上传（严禁覆盖用户数据）

日常更新代码时**只上传运行时脚本与网页资源**，保留设备 Flash 中的 `settings.json`、`ble_hid_key.py`、`profiles/`、`user_macros/`：

```bash
# 如修改了 HTML，先重新生成 .gz
python tools/build_gz.py

# 仅上传运行时文件（将 COM3 替换为实际端口）
mpremote connect COM3 \
  fs cp boot.py :boot.py + \
  fs cp main.py :main.py + \
  fs cp ble_app.py :ble_app.py + \
  fs cp config_app.py :config_app.py + \
  fs cp hid_device.py :hid_device.py + \
  fs cp macros.py :macros.py + \
  fs cp settings.py :settings.py + \
  fs cp api_router.py :api_router.py + \
  fs cp serial_config.py :serial_config.py + \
  fs cp wifi_manager.py :wifi_manager.py + \
  fs cp web_config.py :web_config.py + \
  fs cp web_config.html :web_config.html + \
  fs cp web_config.html.gz :web_config.html.gz + \
  fs cp macro_editor.html :macro_editor.html + \
  fs cp macro_editor.html.gz :macro_editor.html.gz + \
  fs ls
```

### CP210x 串口自动复位陷阱

用 Python `pyserial` 默认打开 `COMx` 时会翻转 `DTR/RTS` 触发 ESP32 硬件复位，导致刚打开串口就发出的 `\x03` / raw REPL 指令被 ROM bootloader 阶段吞掉。自动化调试脚本务必先禁用打开复位并确认进入 `raw REPL`：

```python
ser = serial.Serial()
ser.port = "COM3"
ser.baudrate = 115200
ser.timeout = 0.2
ser.dtr = False
ser.rts = False
ser.open()
# 发送 \x03\x03 后再发 \x01，确认回显包含 "raw REPL" 后再执行后续命令
```

### 上机前与上机后验证清单

1. **本地验证（上机前）**：
   - `python -m py_compile main.py ble_app.py config_app.py hid_device.py macros.py settings.py api_router.py serial_config.py wifi_manager.py web_config.py`
   - `python -m unittest discover -s tests -v`（覆盖配置校验、宏引擎、6KRO、BLE IRQ 常量与延迟写盘、模式分发、共享路由、串口分片协议、热重载/静音测试、录制器 JS 逻辑等）
2. **实机双模式与串口实时热生效闭环（上机后）**：
   - **Web 配置模式**：确认串口打印 `Network ready (STA|AP)` 与 `Web server listening on 0.0.0.0:80`，并从 PC 实测访问 `/`、`/editor`（返回 `200` 及 `gzip`）、`/api/settings`、`/api/pins`、`/api/custom_macros`。
   - **BLE 正常模式**：调用 `POST /api/reboot` 后确认重启直进 BLE 模式，串口出现 `Starting advertising` 与 `BLE System Started`，**无 Traceback、无 panic、未再次误入配置模式**。
   - **USB 串口实时热生效（Web Serial）**：通过 `https://`（如 GitHub Pages）或 `http://localhost:8000/web_config.html`（`python -m http.server 8000`）用桌面版 Chrome/Edge 打开控制台（`file://` 会被 Secure Context 策略禁用 `navigator.serial`）。首次 `port.open()` 可能触发一次 CP210x 硬件复位，前端会自动重试 `GET /api/ping` 约 4.5 s 等待上线；大 JSON 载荷按 96 字符停等 ACK 分片（适配 ESP32 UART0 128 B 硬件 RX FIFO），纯 7-bit ASCII（中文用 `\uXXXX`）避免编码截断；按键测试通过 `/api/pins?mute=1` 自动短时静音蓝牙输出。
