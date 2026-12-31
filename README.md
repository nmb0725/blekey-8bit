# BLEKey-8Bit

![Version](https://img.shields.io/badge/version-v3.0-2563eb)
![MCU](https://img.shields.io/badge/MCU-ESP32-0ea5e9)
![Firmware](https://img.shields.io/badge/MicroPython-v1.25%2B-059669)
![License](https://img.shields.io/badge/license-MIT-64748b)
![Author](https://img.shields.io/badge/author-NMB-7c3aed)

基于 **ESP32 + MicroPython** 的 **BLE HID 键盘/鼠标宏按键模拟器** —— 支持浏览器实时录制键鼠宏、多图层配置切换、WiFi / AP 热点兜底配网与中英双语亮暗双色界面。

An **ESP32 + MicroPython BLE HID keyboard & mouse macro keypad** featuring browser-side macro recording, multi-profile keymap layers, WiFi/AP hotspot fallback, and a bilingual Light/Dark Web console.

[界面预览 / Screenshots](#界面预览--screenshots) · [简体中文](#简体中文) · [English](#english)

---

## 界面预览 / Screenshots

### 网页控制台 · Web Console

| 亮色主题 · 简体中文 (Light · 中文) | 暗色主题 · 英文 (Dark · English) |
| :---: | :---: |
| ![Web Console Light ZH](docs/screenshots/console-light-zh.png) | ![Web Console Dark EN](docs/screenshots/console-dark-en.png) |

### 在线宏录制与编辑器 · Macro Recorder & Editor

| 亮色主题 · 简体中文 (Light · 中文) | 暗色主题 · 英文 (Dark · English) |
| :---: | :---: |
| ![Macro Editor Light ZH](docs/screenshots/editor-light-zh.png) | ![Macro Editor Dark EN](docs/screenshots/editor-dark-en.png) |

<details>
<summary>展开查看：系统设置、触发组合键、WiFi/AP 热点与备份恢复面板 (System & WiFi Settings)</summary>

<p align="center">
  <img src="docs/screenshots/console-settings-light-zh.png" alt="System Settings Light ZH" width="820">
</p>

</details>

---

## 简体中文

> **版本**：v3.0 · **作者**：NMB

### 项目简介

**BLEKey-8Bit** 将连接到 ESP32 GPIO 的物理微动/机械轴开关转换为标准蓝牙低功耗（BLE HID）键盘与鼠标信号。无需每次改动都连接数据线重刷固件：长按触发组合键即可随时进入网页控制台，修改引脚映射、切换多层按键方案或直接录制自定义键鼠宏。

### 核心特性 (v3.0)

#### 输入与宏引擎
- **真 6 键无冲 (6KRO) 与标准键鼠模拟**：支持常规键位、Ctrl / Shift / Alt / Win 修饰组合键、鼠标左/中/右键、相对位移及滚轮，支持多键同时按住与单键独立释放
- **单键短按 / 长按双功能 (Tap / Hold)**：每个物理按键均可独立绑定「短按主宏」与「长按复用宏」，并支持自定义判定阈值 `tap_hold_ms`（150–3000 ms）
- **四种触发模式与随机抖动 (Jitter)**：支持单次触发、开关循环、长按执行、长按连发，支持 `±0–500 ms` 随机延迟抖动
- **多套按键图层 (Profiles)**：在 `profiles/<name>.json` 中保存多套键位方案，支持网页切换以及实体组合键热切换（板载 LED 闪烁次数提示当前图层序号）

#### 网页控制台与配网
- **在线宏录制与文本转宏**：纯浏览器端实时录制键盘组合键、独立修饰键及鼠标点击/滚轮（零 ESP32 算力开销），并支持 ASCII 文本一键转换为按键序列
- **独立可复用自定义方案库**：自定义宏独立存储为 `user_macros/<name>.json`，可同时绑定给多个按键或在编辑器中作为模板载入
- **WiFi + AP 热点兜底配网**：未填 WiFi 或连接超时将自动开启兜底热点（默认 `BLEKey-Setup`，访问 `http://192.168.4.1/`），彻底摆脱 USB 数据线
- **物理按键实时测试**：控制台开启「按键测试」后，按下实体键网页对应键帽实时高亮，接线排查一目了然
- **一键导出 / 导入备份**：全量导出系统参数、自定义方案库与多图层为 `.json` 文件，支持安全校验与顺序导入恢复
- **双语双色现代化界面**：主控制台与宏编辑器均支持 **亮/暗主题** 与 **中/英文** 一键切换并持久化记忆

#### 硬件与可靠性
- **蓝牙与硬件调优**：支持自定义 BLE 广播名称（UTF-8 ≤18 字节安全截断）、Web 端一键清除配对密钥、去抖时长可调（5–50 ms）以及空闲自动降频省电（160 MHz → 80 MHz）
- **双模式重启隔离、USB 串口实时热生效与 Gzip 预压缩**：保留 WiFi/AP 独立配置模式（`.config_mode` 一次性标志隔离双堆，空闲 10 分钟自动重启回 BLE）；同时支持 **零安装 Web Serial 实时热生效模式**——通过 USB 串口直连运行中的 BLE 固件，改键位/宏/图层即时生效、蓝牙不断连（无需后台常驻程序）；支持 `.html.gz` 预压缩，页面传输体积缩减约 70%
- **原子配置存储**：`settings.json`、`ble_hid_key.py` 与宏文件采用临时文件写入 + 损坏备份与自动恢复机制，降低掉电损坏风险

### 硬件要求与默认引脚

| 组件 | 规格说明 |
|------|----------|
| 主控芯片 | ESP32（4 MB+ Flash，带 BLE 与 WiFi） |
| 固件要求 | MicroPython v1.25+（仓库 `bin/` 目录已附带包含 `ble_hid` 的预编译固件） |
| 物理按键 | 默认支持 10 路（可按需删减或自由调整 GPIO） |
| 状态指示灯 | 板载 LED（GPIO 2） |
| 接线方式 | 按键一端接 GPIO（内部上拉），另一端接 GND 或预设软 GND 引脚 |

Web 控制台内置引脚保护：拦截 ESP32 内部 SPI Flash 引脚（GPIO 6–11）、检查引脚重复与 GND 冲突，并在使用仅输入引脚（GPIO 34–39）时给出硬件上拉提示。

| 按键序号 | 默认 GPIO | 默认宏 | 说明 |
|:--------:|:---------:|--------|------|
| 按键 1 (索引 0) | 5 | `F12_AUTO` | 默认配置模式触发键之一 |
| 按键 2 (索引 1) | 18 | `F11_AUTO` | 默认配置模式触发键之一 |
| 按键 3 (索引 2) | 26 | `T_AUTO` | — |
| 按键 4 (索引 3) | 27 | `R_AUTO` | — |
| 按键 5 (索引 4) | 12 | `W_SWITCH` | 开关循环示例 |
| 按键 6 (索引 5) | 13 | `LONG_SHIFT_T` | 长按宏示例 |
| 按键 7 (索引 6) | 23 | `UP` | 方向上 |
| 按键 8 (索引 7) | 22 | `LEFT` | 方向左 |
| 按键 9 (索引 8) | 32 | `RIGHT` | 方向右 |
| 按键 10 (索引 9) | 33 | `DOWN` | 方向下 |
| GND 参考 | 19 / 21 / 25 | 软 GND 输出 | 方便面包板就近接地 |

### 快速上手

#### 1. 烧录 MicroPython 固件

仓库 [`bin/Generic_ESP32_lib-v1.25.0.bin`](bin/Generic_ESP32_lib-v1.25.0.bin) 已包含 MicroPython v1.25.0 及 `ble_hid` 驱动库，可直接使用 `esptool` 烧录（将 `COMx` 或 `/dev/ttyUSB0` 替换为实际串口）：

```bash
esptool --chip esp32 --port COMx erase_flash
esptool --chip esp32 --port COMx --baud 460800 write_flash -z 0x1000 bin/Generic_ESP32_lib-v1.25.0.bin
```

#### 2. 上传运行时文件

使用 `mpremote`（或 Thonny IDE）将运行时程序与网页资源上传至 ESP32 根目录：

```bash
# （可选）预压缩 HTML，显著加快 ESP32 网页加载速度（缺失 .gz 时自动回退到 .html）
python tools/build_gz.py

# 上传运行时文件（将 COMx 替换为实际串口）
mpremote connect COMx \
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
  fs cp macro_editor.html.gz :macro_editor.html.gz
```

> 增量升级时**只覆盖上述代码与网页文件**，设备 Flash 中自动生成的 `settings.json`、`ble_hid_key.py`、`user_macros/` 与 `profiles/` 请保留不动（它们均已加入 `.gitignore`，不会污染代码仓库）。

#### 3. 两种配置方式：USB 串口实时热生效（推荐） / WiFi 独立配置模式

**方式 A · USB 串口实时热生效（零安装 / 蓝牙不断连 / 无需常驻程序）**

1. 用桌面版 **Chrome / Edge** 打开安全上下文地址（浏览器禁止在 `file://` 下访问 Web Serial）：
   - **在线地址**（仓库开启 GitHub Pages 后）：`https://nmb0725.github.io/blekey-8bit/web_config.html`
   - **本地免依赖地址**：在项目目录运行 `python -m http.server 8000`，打开 `http://localhost:8000/web_config.html`
2. 点击 **连接 USB 串口** 并选择 ESP32 串口（首次连接 CP210x 可能触发一次约 2 秒的自动复位，页面会自动等待设备就绪）
3. 连接后即可边用蓝牙键鼠边改键位、录制宏（内嵌弹窗编辑不掉串口）、一键热切图层；点击 **保存并立即生效** 后蓝牙不断连，**按键测试** 会自动短时静音蓝牙输出，改完直接关闭标签页即可

**方式 B · 无线 WiFi / AP 兜底配置模式**

1. 上电后 ESP32 自动开始 BLE 广播（默认设备名 `ble_keyboard_mouse`，可在控制台修改）
2. 同时按住 **按键 1 + 按键 2（索引 0 + 1）** 约 **3 秒**，设备会自动保存配对信息并快速重启（约 2–3 秒）进入干净堆的独立配置模式
3. 设备尝试连接已保存的 WiFi；若尚未配置或连接超时，会自动启动兜底热点 **`BLEKey-Setup`**
4. 手机或电脑连接同一 WiFi（或连接 `BLEKey-Setup` 热点），浏览器打开 `http://<设备IP>/`（热点模式下固定为 `http://192.168.4.1/`）
5. 修改按键映射、录制宏或设置 WiFi 后，点击右上角 **保存并重启** 生效（再次长按触发键，或空闲超过 10 分钟，也会自动重启回 BLE 正常模式）

#### 4. 蓝牙配对与日常操作

- 在电脑/平板系统蓝牙中搜索并配对设备名，配对密钥会自动保存至 `ble_hid_key.py`，后续开机可自动重连
- 如需更换主机或重新配对，可在 Web 控制台「蓝牙、硬件与网络参数」卡片中点击 **清除蓝牙配对**
- 若配置了「图层切换组合键」，工作模式下同时按下即可循环切换 Profile 图层

### 宏触发模式与 LED 状态参考

#### 宏触发模式

| 模式 | `long_press` | `auto_interval` | 行为说明 |
|:----:|:------------:|:---------------:|----------|
| 单击 | 0 | 0 | 按下执行一次完整事件序列 |
| 开关 | 0 | > 0 | 按一次开启周期重复，再按一次停止 |
| 长按 | 1 | 0 | 按住持续执行（直到松开触发 `cancel` 释放） |
| 长按连发 | 1 | > 0 | 按住期间按固定间隔循环执行，松开即停 |

#### 板载 LED 状态指示

| LED 状态 | 含义说明 |
|----------|----------|
| 常亮 | BLE 已连接，工作正常 |
| 500 ms 交替闪烁 | BLE 广播中，等待主机配对/回连 |
| 熄灭（工作模式） | 已进入空闲降频省电（80 MHz），按任意物理键瞬间唤醒 |
| 连续快闪 N 次 | 物理热切换至第 N 个图层 (Profile) |
| 200 ms 快速闪烁 | 配置模式正在连接 WiFi |
| 常亮（配置模式） | Web 控制台已就绪并监听请求 |
| 80 ms 急促闪烁（配置模式） | Web 服务器启动失败（请检查 `web_host` / `web_port`） |

### Web REST API 参考 (v3.0)

<details>
<summary>点击展开完整 API 端点列表</summary>

| 端点 | 方法 | 说明 |
|------|------|------|
| `/` | `GET` | 返回主控制台 `web_config.html` |
| `/editor` | `GET` | 返回在线宏编辑器 `macro_editor.html` |
| `/api/settings` | `GET` / `POST` | 读取/保存全局配置、内置宏列表、图层列表与网络状态 |
| `/api/button/<idx>` | `POST` | 单键配置保存（支持 `profile` 图层及 `hold_macro` 长按宏） |
| `/api/custom_macros` | `GET` | 获取可复用自定义宏方案摘要列表 |
| `/api/custom_macro/<name>` | `GET` / `POST` / `DELETE` | 读取、保存或删除 `user_macros/<name>.json` |
| `/api/profiles` | `GET` | 获取全部图层名称与当前默认启动图层 |
| `/api/profile/<name>` | `GET` / `POST` / `DELETE` | 读取、保存或删除 `profiles/<name>.json` |
| `/api/profile_active` | `POST` | 设定开机默认激活图层 |
| `/api/pins` | `GET` | 返回所有物理按键当前实时状态 (`[0/1, ...]`) |
| `/api/macros` | `GET` | 获取内置宏名称列表 |
| `/api/macro/<name>` | `GET` | 获取指定内置宏的事件明细（用于编辑器加载模板） |
| `/api/ble/clear_bond` | `POST` | 清除本地 `ble_hid_key.py` 配对密钥 |
| `/api/reboot` | `POST` | 触发 ESP32 软件重启 (`machine.reset()`) |

</details>

### 项目目录结构

```text
blekey-8bit/
├── bin/
│   └── Generic_ESP32_lib-v1.25.0.bin  # 预编译 MicroPython v1.25.0 固件（含 ble_hid）
├── docs/
│   ├── esp32-dev-notes.md             # ESP32 双堆隔离、BLE IRQ、GPIO 与调试注意事项
│   └── screenshots/                   # Web 控制台与宏编辑器中英/亮暗截图
├── tests/                             # 桌面端单元测试（mock MicroPython 环境）
├── tools/
│   └── build_gz.py                    # 确定性 HTML Gzip 预压缩脚本
├── boot.py                            # MicroPython 启动引导脚本
├── main.py                            # 极简启动分发器（消费 .config_mode 隔离双模式）
├── ble_app.py                         # BLE 正常模式：扫描、多图层、Tap/Hold、Jitter、省电降频、串口热重载
├── config_app.py                      # 独立配置模式：WiFi/AP 连接与 Web 服务（不加载 BLE）
├── hid_device.py                      # 引用计数 6KRO BLE HID 封装与延迟原子配对存储
├── macros.py                          # HID 事件模型、内置预设宏、自定义宏校验与转换
├── settings.py                        # 配置校验、原子 JSON 存储、预设库与图层 CRUD
├── api_router.py                      # 协议无关共享 REST API 路由（供 HTTP 与 Web Serial 共用）
├── serial_config.py                   # 非阻塞 USB 串口实时配置服务（ASCII 分片 ACK 协议）
├── wifi_manager.py                    # 异步 WiFi STA 连接与 AP 热点自动兜底
├── web_config.py                      # 非阻塞 asyncio Web 服务器、Gzip 下发与 REST API
├── web_config.html                    # Web 配置控制台（v3.0，离线零依赖，双语双色）
├── macro_editor.html                  # 在线宏录制与编辑器（v3.0，离线零依赖，双语双色）
├── ble_hid_key.example.py             # BLE 配对密钥文件格式示例
├── blekey-8bit.py                     # 旧版固件存档（硬件定时器方案）
├── CODE_WIKI.md                       # 详细架构说明与开发文档
└── README.md                          # 项目主页说明
```

### 常见问题与开发注意事项

- **ESP32 实机开发必读**：关于经典款 ESP32 **双堆内存与重启隔离红线**、MicroPython v1.25 **BLE IRQ 常量核对**、GPIO 限制、Gzip 预压缩与 `mpremote` 增量部署/串口复位陷阱，详见 [`docs/esp32-dev-notes.md`](docs/esp32-dev-notes.md)。
- **本地单元测试**：改动固件或宏逻辑后可先在电脑运行 `python -m unittest discover -s tests -v` 做快速回归。
- **GPIO 34–39 无法触发？**：ESP32 的 GPIO 34–39 为仅输入引脚且**无内部上拉电阻**；若使用这些引脚接按键，必须外接 10 kΩ 上拉电阻到 3.3 V。
- **忘记 WiFi 密码或更换网络无法访问网页？**：长按配置模式触发键后，等待约 10 秒连接超时，设备会自动开启 `BLEKey-Setup` 热点，连接后访问 `http://192.168.4.1/` 即可重新配网。
- **固件升级或换板迁移**：升级前先在「系统与 WiFi → 配置备份与恢复」点击 **导出全部配置 (.json)**，新设备刷好后直接 **导入恢复配置** 即可还原全部图层与自定义宏。

---

## English

> **Version**: v3.0 · **Author**: NMB

### Overview

**BLEKey-8Bit** turns physical switches wired to an ESP32 into a **Bluetooth Low Energy (BLE HID) keyboard and mouse macro keypad**. Daily customization requires no USB cable or firmware re-flashing: hold the trigger combo at any time to launch the on-device Web Console, remap GPIO pins, manage multiple keymap layers, or record new keyboard/mouse macros right inside your browser.

### Features (v3.0)

#### Input & Macro Engine
- **True 6-Key Rollover (6KRO) & Mouse Emulation**: full standard key mapping, Ctrl / Shift / Alt / Win combos, mouse clicks, relative movement, and scroll wheel with independent key release
- **Per-Key Tap / Hold Dual Functions**: assign an optional secondary `hold_macro` per button with configurable `tap_hold_ms` threshold (150–3000 ms)
- **4 Trigger Modes & Random Delay Jitter**: single shot, toggle loop, hold-to-run, and hold-to-repeat, plus optional random timing jitter (`jitter_ms`, `±0–500 ms`)
- **Multi-Profile Keymap Layers**: store multiple layouts in `profiles/<name>.json` and switch via the Web Console or a physical button combo with LED flash count feedback

#### Web Console & Provisioning
- **Browser Macro Recorder & Text-to-Macro**: capture keyboard combos, standalone modifiers, and mouse clicks/wheel directly in the browser (zero ESP32 CPU overhead), or convert ASCII snippets into key sequences in one click
- **Reusable Custom Preset Library**: save macros independently under `user_macros/<name>.json`, assign one preset across multiple buttons, or load presets as templates
- **WiFi + AP Hotspot Fallback**: if WiFi is unconfigured or times out, automatically launches an AP hotspot (`BLEKey-Setup` at `http://192.168.4.1/`)
- **Hardware Pin Live Tester**: toggle **Pin Test** in the console to highlight buttons in real time as you press physical switches
- **Backup & Restore**: one-click full JSON export/import covering global settings, custom presets, and all profiles
- **Modern Bilingual Dual-Theme UI**: synchronized **Light / Dark** themes and **English / 简体中文** switching persisted across both pages with zero external CDN dependencies

#### Hardware & Reliability
- **BLE & Power Tuning**: customizable BLE advertising name (UTF-8 ≤18-byte safe truncation), one-click bond clearing, configurable debounce (`5–50 ms`), and idle CPU downclocking (`160 MHz → 80 MHz`)
- **Clean-Heap Dual-Mode Isolation & Gzip Pre-Compression**: BLE and Web Config run in isolated reboots via a one-shot `.config_mode` flag to prevent classic ESP32 heap exhaustion; config mode auto-reboots back to BLE after 10 min idle, and optional `.html.gz` assets cut page transfers by ~70%
- **Atomic Persistence**: temporary-file write + backup recovery prevents config corruption on sudden power loss (`settings.json`, `ble_hid_key.py`, macros, and profiles)

### Requirements & Default Pin Map

| Item | Specification |
|------|---------------|
| MCU | ESP32 (4 MB+ Flash, BLE + WiFi) |
| Firmware | MicroPython v1.25+ (pre-built binary with `ble_hid` included in `bin/`) |
| Buttons | Up to 10 by default (freely configurable) |
| Status LED | Onboard LED (GPIO 2) |
| Wiring | Switches wired between GPIO (internal pull-up) and GND |

The Web Console automatically blocks internal SPI Flash pins (**GPIO 6–11**), checks duplicate/GND conflicts, and warns on input-only pins (**GPIO 34–39**, which lack internal pull-ups).

| Button | Default GPIO | Default Macro | Notes |
|:------:|:------------:|---------------|-------|
| Button 1 (Idx 0) | 5 | `F12_AUTO` | Default config mode trigger key |
| Button 2 (Idx 1) | 18 | `F11_AUTO` | Default config mode trigger key |
| Button 3 (Idx 2) | 26 | `T_AUTO` | — |
| Button 4 (Idx 3) | 27 | `R_AUTO` | — |
| Button 5 (Idx 4) | 12 | `W_SWITCH` | Toggle repeat example |
| Button 6 (Idx 5) | 13 | `LONG_SHIFT_T` | Hold macro example |
| Button 7 (Idx 6) | 23 | `UP` | Up arrow |
| Button 8 (Idx 7) | 22 | `LEFT` | Left arrow |
| Button 9 (Idx 8) | 32 | `RIGHT` | Right arrow |
| Button 10 (Idx 9) | 33 | `DOWN` | Down arrow |
| GND Reference | 19 / 21 / 25 | Software GND | Convenient ground pins |

### Quick Start

#### 1. Flash MicroPython Firmware

A pre-built MicroPython **v1.25.0** binary containing `ble_hid` is included at [`bin/Generic_ESP32_lib-v1.25.0.bin`](bin/Generic_ESP32_lib-v1.25.0.bin):

```bash
esptool --chip esp32 --port COMx erase_flash
esptool --chip esp32 --port COMx --baud 460800 write_flash -z 0x1000 bin/Generic_ESP32_lib-v1.25.0.bin
```

#### 2. Upload Runtime Files

Using `mpremote` (or Thonny IDE):

```bash
# (Optional) Pre-compress HTML assets for faster loading (auto-falls back to .html if absent)
python tools/build_gz.py

# Upload runtime files (replace COMx with your serial port)
mpremote connect COMx \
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
  fs cp macro_editor.html.gz :macro_editor.html.gz
```

> When upgrading, **overwrite only the runtime code and HTML files above**. User files on flash (`settings.json`, `ble_hid_key.py`, `user_macros/`, and `profiles/`) should be kept intact (and are ignored by Git).

#### 3. Configure Live via USB Serial (Recommended) or WiFi/AP

**Option A · Zero-Install Web Serial Live Mode (No WiFi / No Daemon)**

1. Open the console in desktop **Chrome / Edge** over a Secure Context (`file://` is blocked by browsers for Web Serial):
   - **Hosted** (with GitHub Pages enabled): `https://nmb0725.github.io/blekey-8bit/web_config.html`
   - **Local zero-dependency server**: run `python -m http.server 8000` and visit `http://localhost:8000/web_config.html`
2. Click **Connect USB Serial** and pick the ESP32 port (first connect may trigger a ~2 s CP210x auto-reset; the UI automatically waits until ready)
3. Remap buttons, edit macros (via embedded modal to keep the serial handle open), and switch profiles live without dropping BLE; **Pin Test** automatically mutes HID output while active. Close the tab when done.

**Option B · Wireless WiFi / AP Fallback Config Mode**

1. Power on the ESP32; it starts BLE advertising as `ble_keyboard_mouse` (or your custom `ble_name`).
2. Hold **Button 1 + Button 2 (Index 0 + 1)** for **3 s**; the board flushes pairing data and does a quick clean reboot (~2–3 s) into isolated configuration mode.
3. The device tries connecting to WiFi; if unconfigured or timed out, it starts AP hotspot **`BLEKey-Setup`**.
4. Open `http://<IP>/` (or `http://192.168.4.1/` when connected to `BLEKey-Setup`).
5. Customize pins, macros, presets, or profiles, then click **Save & Reboot** (holding the trigger combo again or 10 min of HTTP inactivity also reboots back into BLE mode).

#### 4. Pair with Your Host

- Search for the device in your OS Bluetooth settings and pair. Keys are persisted in `ble_hid_key.py` for automatic reconnect.
- To pair with a different computer, clear saved keys in the Web Console via **Clear BLE Bond**.

### Trigger Modes & LED Status

#### Trigger Modes

| Mode | `long_press` | `auto_interval` | Behavior |
|:----:|:------------:|:---------------:|----------|
| Single Shot | 0 | 0 | Runs the event sequence once per press |
| Toggle Repeat | 0 | > 0 | Press once to start looping, press again to stop |
| Hold Macro | 1 | 0 | Runs continuously while held (`cancel` releases on key-up) |
| Hold Repeat | 1 | > 0 | Repeats at fixed interval while held, stops on release |

#### Onboard LED Indicators

| LED Pattern | Meaning |
|-------------|---------|
| Solid | BLE connected and active |
| 500 ms alternating blink | BLE advertising, waiting for pairing/reconnect |
| Off (normal mode) | Idle power-save mode (80 MHz); any key wakes instantly |
| N rapid flashes | Switched to Profile #N |
| 200 ms fast blink | Connecting to WiFi |
| Solid (config mode) | Web server listening |
| 80 ms rapid blink (config mode) | Web server failed to bind (check `web_host` / `web_port`) |

### Web REST API Reference (v3.0)

<details>
<summary>Expand full v3.0 REST API endpoints</summary>

| Endpoint | Methods | Description |
|----------|---------|-------------|
| `/` | `GET` | Serve `web_config.html` |
| `/editor` | `GET` | Serve `macro_editor.html` |
| `/api/settings` | `GET` / `POST` | Read/save global settings, macro list, profiles, and network mode |
| `/api/button/<idx>` | `POST` | Single-button config save (supports `profile` and `hold_macro`) |
| `/api/custom_macros` | `GET` | List reusable preset summaries |
| `/api/custom_macro/<name>` | `GET` / `POST` / `DELETE` | Read, save, or delete `user_macros/<name>.json` |
| `/api/profiles` | `GET` | List available profiles and active default profile |
| `/api/profile/<name>` | `GET` / `POST` / `DELETE` | Read, save, or delete `profiles/<name>.json` |
| `/api/profile_active` | `POST` | Set boot default profile |
| `/api/pins` | `GET` | Live physical button pressed states (`[0/1, ...]`) |
| `/api/macros` | `GET` | List built-in macro names |
| `/api/macro/<name>` | `GET` | Inspect a built-in macro definition |
| `/api/ble/clear_bond` | `POST` | Delete stored `ble_hid_key.py` pairing keys |
| `/api/reboot` | `POST` | Trigger `machine.reset()` |

</details>

### Project Structure

```text
blekey-8bit/
├── bin/
│   └── Generic_ESP32_lib-v1.25.0.bin  # Pre-built MicroPython v1.25.0 firmware (with ble_hid)
├── docs/
│   ├── esp32-dev-notes.md             # ESP32 heap isolation, BLE IRQ, GPIO & debugging notes (ZH)
│   └── screenshots/                   # Bilingual Light/Dark UI screenshots
├── tests/                             # Desktop unit tests (mocked MicroPython environment)
├── tools/
│   └── build_gz.py                    # Deterministic HTML gzip pre-compression helper
├── boot.py                            # MicroPython boot script
├── main.py                            # Lightweight mode dispatcher (consumes .config_mode flag)
├── ble_app.py                         # BLE normal mode: scan, profiles, tap/hold, jitter, power-save, live reload
├── config_app.py                      # Isolated config mode: WiFi/AP + Web server (no BLE imports)
├── hid_device.py                      # Ref-counted 6KRO BLE HID + deferred atomic bonding storage
├── macros.py                          # HID event model, built-in macros, custom macro validation
├── settings.py                        # Config validation, atomic JSON storage, presets & profiles CRUD
├── api_router.py                      # Protocol-agnostic shared REST router (HTTP + Web Serial)
├── serial_config.py                   # Non-blocking USB Serial live config server (ASCII chunked ACK)
├── wifi_manager.py                    # Async WiFi STA connect + AP hotspot fallback
├── web_config.py                      # Non-blocking asyncio HTTP server, gzip serving & REST APIs
├── web_config.html                    # Web configuration console (v3.0, zero-CDN, bilingual dual-theme)
├── macro_editor.html                  # Online macro recorder & editor (v3.0, zero-CDN, bilingual dual-theme)
├── ble_hid_key.example.py             # Example BLE bond key file format
├── blekey-8bit.py                     # Legacy firmware (hardware timer version)
├── CODE_WIKI.md                       # Detailed architecture & developer documentation
└── README.md                          # Project documentation
```

### Troubleshooting & Developer Notes

- **ESP32 hardware & firmware notes (ZH)**: see [`docs/esp32-dev-notes.md`](docs/esp32-dev-notes.md) for classic ESP32 dual-heap isolation rules, verified MicroPython v1.25 BLE IRQ constants, GPIO red lines, gzip asset workflow, and serial/CP210x debugging pitfalls.
- **Desktop unit tests**: run `python -m unittest discover -s tests -v` before deploying firmware changes.
- **GPIO 34–39 not responding?** On ESP32, GPIO 34–39 are input-only and **have no internal pull-up resistors**. Add external 10 kΩ pull-up resistors to 3.3 V if using those pins.
- **Locked out after changing WiFi?** Hold the config trigger combo and wait ~10 s for STA timeout; the device automatically launches `BLEKey-Setup` at `http://192.168.4.1/`.
- **Migrating to a new board**: Export a `.json` backup via **System & WiFi → Backup & Restore** before flashing or swapping hardware, then import it back with one click.

---

MIT License · Author: **NMB**
