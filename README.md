# BLEKey-8Bit v3.0

[English](#english) | [简体中文](#简体中文)

> **Version**: v3.0 · **Author**: NMB

---

## English

A **BLE HID keyboard/mouse macro simulator** built on **ESP32 + MicroPython**, featuring **WiFi/AP fallback Web configuration**, an **online macro recorder & editor**, **multi-profile layers**, **6-Key Rollover**, and **bilingual Light/Dark UI** — no desktop flashing tools needed for daily use.

Wire physical buttons to ESP32 GPIO pins, and every press becomes a Bluetooth keyboard/mouse signal on the paired computer.

### Features (v3.0)

- **Keyboard & 6-Key Rollover (6KRO)**: map buttons to any standard key (A–Z, F1–F12, arrows, numpad, etc.) with true multi-key simultaneous hold and independent key release
- **Combination & Mouse Emulation**: Ctrl / Shift / Alt / Win modifier combos, left/middle/right mouse click, relative movement, and wheel scroll
- **Tap / Hold Dual Functions**: configure an optional secondary Hold Macro per button with adjustable `tap_hold_ms` threshold
- **Auto Repeat, Toggle & Long-Press Modes**: single shot, toggle loop, hold-to-run, and hold-to-repeat, plus optional random delay jitter (`jitter_ms`, `±0–500 ms`)
- **Multi-Profile Keymap Layers**: create and switch between multiple button profiles (`profiles/<name>.json`), either in the Web console or via a physical button combo with LED flash count feedback
- **Reusable Custom Preset Library**: save custom macros independently (`user_macros/<name>.json`), assign one preset to multiple buttons, or load as an editable template
- **Online Macro Recorder & Text-to-Macro**: record keyboard combos, standalone modifiers, and mouse clicks/wheel directly in the browser (zero ESP32 CPU cost), or convert ASCII text snippets into key sequences in one click
- **WiFi + AP Hotspot Fallback**: if WiFi is unconfigured or fails to connect, automatically starts an AP hotspot (`BLEKey-Setup` at `192.168.4.1`) so you never get locked out without a USB cable
- **Hardware Pin Live Tester**: toggle Pin Test in the Web console (`/api/pins`) to highlight buttons in real time as you press physical switches
- **Backup & Restore**: one-click full JSON export/import covering settings, custom presets, and all profiles
- **BLE Customization & Power Saving**: customizable BLE device name, one-click BLE pairing clear, adjustable debounce (`debounce_ms`), and optional idle CPU downclocking (`idle_sleep_min`, 160 MHz → 80 MHz)
- **Modern Bilingual Dual-Theme UI**: Light / Dark themes and Chinese / English toggle persisted across both console and editor pages

### Requirements

| Item | Spec |
|------|------|
| MCU | ESP32 (4 MB+ flash) |
| Firmware | MicroPython v1.25+ (with `ble_hid`) |
| Buttons | Up to 10 (default configuration) |
| LED | Onboard LED (GPIO2) |
| Wiring | Buttons to GND, GPIO pins as pull-up inputs |

### Default Pin Map

Freely editable via the web configuration page (with built-in protection against Flash pins GPIO 6–11 and duplicate/GND conflicts).

| GPIO | Function | Default Macro |
|------|----------|---------------|
| 5 | Button 0 | F12_AUTO |
| 18 | Button 1 | F11_AUTO |
| 26 | Button 2 | T_AUTO |
| 27 | Button 3 | R_AUTO |
| 12 | Button 4 | W_SWITCH |
| 13 | Button 5 | LONG_SHIFT_T |
| 23 | Button 6 | UP |
| 22 | Button 7 | LEFT |
| 32 | Button 8 | RIGHT |
| 33 | Button 9 | DOWN |
| 19/21/25 | GND output | Ground reference |

### Quick Start

#### 1. Flash MicroPython

Flash MicroPython **v1.25+** firmware to the ESP32 (must include the `ble_hid` library).

#### 2. Upload Files

With `mpremote` or `Thonny IDE`:

```bash
mpremote cp main.py :main.py
mpremote cp macros.py :macros.py
mpremote cp settings.py :settings.py
mpremote cp wifi_manager.py :wifi_manager.py
mpremote cp web_config.py :web_config.py
mpremote cp web_config.html :web_config.html
mpremote cp macro_editor.html :macro_editor.html
mpremote cp boot.py :boot.py
```

> `settings.json`, `ble_hid_key.py`, `user_macros/`, and `profiles/` are runtime data on the device and are ignored by Git.

#### 3. Configure WiFi (or Use Fallback AP)

1. Power on; the device starts BLE advertising as `ble_keyboard_mouse` (or your custom `ble_name`)
2. Hold **Button 0 + Button 1** for 3 s to enter config mode
3. The LED blinks fast while connecting to WiFi; if WiFi is not configured or times out, it starts AP hotspot **`BLEKey-Setup`**
4. Open `http://<IP>/` (or `http://192.168.4.1/` in AP mode) in a browser
5. Configure WiFi, pins, macros, presets, or profiles, then click **Save & Reboot**

#### 4. Pair with Your Computer

- Search for and pair the device in your computer's Bluetooth settings
- LED changes from blinking to solid on successful pairing
- Pairing keys are saved automatically in `ble_hid_key.py` (can be cleared from the Web console)

### Config Mode & Web APIs

| Action | Effect |
|--------|--------|
| Hold trigger keys for 3 s | Enter/exit config mode |
| Press profile switch combo | Cycle active profile in normal mode (LED flashes profile index) |
| Open device IP in browser | Web configuration console (EN / 中文, Light / Dark) |
| Click `✎ Edit` or `Presets` | Open Macro Editor with recorder & text-to-macro |

<details>
<summary>Web API Endpoints (v3.0)</summary>

| Endpoint | Methods | Description |
|----------|---------|-------------|
| `/` | GET | Serve `web_config.html` |
| `/editor` | GET | Serve `macro_editor.html` |
| `/api/settings` | GET / POST | Read/update global settings, macro list, profiles, network mode |
| `/api/button/<idx>` | POST | Single-button config save (supports `profile` and `hold_macro`) |
| `/api/custom_macros` | GET | List reusable preset summaries |
| `/api/custom_macro/<name>` | GET / POST / DELETE | Manage reusable preset `user_macros/<name>.json` |
| `/api/profiles` | GET | List profiles and active profile |
| `/api/profile/<name>` | GET / POST / DELETE | Read/save/delete `profiles/<name>.json` |
| `/api/profile_active` | POST | Set default boot profile |
| `/api/pins` | GET | Live physical button pressed states (`[0/1, ...]`) |
| `/api/ble/clear_bond` | POST | Remove `ble_hid_key.py` pairing keys |
| `/api/reboot` | POST | Trigger `machine.reset()` |

</details>

#### LED Status

| LED | Meaning |
|-----|---------|
| Solid, short blink every 5 s | BLE connected, working |
| 500 ms alternating blink | BLE advertising, waiting for pairing |
| Off (normal mode) | Idle power-save mode (`idle_sleep_min` active, 80 MHz) |
| N rapid flashes | Switched to Profile #N |
| 200 ms fast blink | Connecting to WiFi |
| Solid (config mode) | Web server listening |
| 80 ms fast blink (config mode) | Web server failed to listen (check `web_host` / `web_port`) |

### Project Structure

```
blekey-8bit/
├── main.py              # Main firmware: 6KRO HID, profiles, tap/hold, jitter, power-save
├── macros.py            # HID event model, preset macro registry, custom macro conversion
├── settings.py          # Config validation, atomic JSON storage, presets & profiles CRUD
├── wifi_manager.py      # WiFi STA async connect + AP hotspot fallback
├── web_config.py        # Non-blocking asyncio HTTP server + REST APIs
├── web_config.html      # Web configuration console (v3.0, Light/Dark, EN/中文)
├── macro_editor.html    # Macro editor & recorder (v3.0, Light/Dark, EN/中文)
├── user_macros/         # Reusable custom presets (runtime, git-ignored)
├── profiles/            # Multi-profile keymaps (runtime, git-ignored)
├── settings.json        # Device settings (runtime, git-ignored)
├── ble_hid_key.py       # BLE pairing keys (runtime, git-ignored)
├── boot.py              # MicroPython boot file
└── blekey-8bit.py       # Legacy firmware (hardware timer version)
```

### License

MIT · Author: **NMB**

---

## 简体中文

> **版本**：v3.0 · **作者**：NMB

基于 **ESP32 + MicroPython** 的 **BLE HID 键盘/鼠标宏按键模拟器**，支持 **WiFi / AP 热点兜底配网**、**浏览器按键与鼠标录制**、**多图层配置切换**、**真 6 键无冲 (6KRO)** 以及 **中英双语 & 亮暗双色界面**。

将物理按键连接到 ESP32 的 GPIO 引脚，即可将按键操作转换为蓝牙键盘/鼠标信号发送到已连接的计算机。

### 核心功能 (v3.0)

- **真多键并发 (6KRO) 与标准键鼠模拟**：支持标准键盘按键、Ctrl/Shift/Alt/Win 组合键、鼠标点击/移动/滚轮，支持多键同时按住与单键独立释放
- **单键短按 / 长按双功能 (Tap / Hold)**：每个物理按键可额外绑定一个「长按复用宏」，可调判定阈值 `tap_hold_ms`
- **多种触发模式与随机抖动 (Jitter)**：支持单次触发、开关循环、长按执行、长按连发，并支持 `±0–500 ms` 随机延迟抖动
- **多套按键图层 (Profiles)**：在 `profiles/<name>.json` 中保存多套键位方案，支持网页切换及物理组合键热切换（LED 闪烁次数提示当前图层）
- **独立可复用自定义方案库**：自定义宏独立存储在 `user_macros/<name>.json`，可同时绑定给多个按键或在编辑器中作为模板载入
- **在线宏录制与文本转宏**：纯浏览器端录制键盘组合键、独立修饰键及鼠标点击/滚轮（零 ESP32 算力开销），支持 ASCII 文本一键生成按键序列
- **WiFi + AP 热点兜底配网**：未填 WiFi 或连接超时自动开启兜底热点（默认 `BLEKey-Setup`，IP `192.168.4.1`），彻底摆脱数据线改配置
- **物理按键实时测试**：控制台点击「按键测试」后，按下实体键网页对应键帽实时高亮，快速排查接线
- **一键导出 / 导入备份**：全量导出系统设置、自定义方案与多图层为 JSON，并支持安全恢复
- **蓝牙与硬件调优**：支持自定义蓝牙名称、一键清除配对、去抖时长可调（5–50ms）、空闲自动降频省电（160MHz → 80MHz）
- **双语双色现代化界面**：主控制台与宏编辑器均支持 亮/暗主题 与 中/英文 一键切换并持久化

### 硬件要求

| 组件 | 规格 |
|------|------|
| 主控芯片 | ESP32（4MB+ 闪存） |
| 固件要求 | MicroPython v1.25+（需包含 `ble_hid` 库） |
| 物理按键 | 最多 10 个（默认配置） |
| LED | 板载 LED（GPIO2） |
| 连接线 | 按键接 GND，GPIO 引脚内部上拉输入 |

### 引脚分配（默认）

可通过 Web 配置页面自由修改（内置 Flash 引脚 GPIO 6–11 拦截与重复/GND 冲突检测）。

| GPIO | 功能 | 默认宏 |
|------|------|--------|
| 5 | 按键 0 | F12_AUTO |
| 18 | 按键 1 | F11_AUTO |
| 26 | 按键 2 | T_AUTO |
| 27 | 按键 3 | R_AUTO |
| 12 | 按键 4 | W_SWITCH |
| 13 | 按键 5 | LONG_SHIFT_T |
| 23 | 按键 6 | UP |
| 22 | 按键 7 | LEFT |
| 32 | 按键 8 | RIGHT |
| 33 | 按键 9 | DOWN |
| 19/21/25 | GND 输出 | 接地参考 |

### 快速开始

#### 1. 烧录 MicroPython 固件

将 MicroPython **v1.25+** 固件烧录到 ESP32（需包含 `ble_hid` 库）。

#### 2. 上传文件

使用 `mpremote` 或 `Thonny IDE`：

```bash
mpremote cp main.py :main.py
mpremote cp macros.py :macros.py
mpremote cp settings.py :settings.py
mpremote cp wifi_manager.py :wifi_manager.py
mpremote cp web_config.py :web_config.py
mpremote cp web_config.html :web_config.html
mpremote cp macro_editor.html :macro_editor.html
mpremote cp boot.py :boot.py
```

> `settings.json`、`ble_hid_key.py`、`user_macros/` 和 `profiles/` 为设备运行时数据，已加入 `.gitignore`。

#### 3. 首次配网

1. 上电后 ESP32 开始 BLE 广播（默认设备名 `ble_keyboard_mouse`）
2. 长按 **按键 0 + 按键 1** 3 秒进入配置模式
3. LED 快闪连接 WiFi；若未配置或超时，设备会自动开启热点 **`BLEKey-Setup`**
4. 浏览器访问 `http://<IP>/`（AP 模式下访问 `http://192.168.4.1/`）
5. 配置 WiFi、按键、自定义方案或图层后，点击 **保存并重启** 生效

#### 4. LED 状态指示

| LED 状态 | 含义 |
|----------|------|
| 常亮，每 5 秒短闪一次 | BLE 已连接，正常工作 |
| 500ms 交替闪烁 | BLE 广播中，等待配对 |
| 熄灭（工作模式） | 空闲省电模式（已降频至 80MHz，按任意键瞬间唤醒） |
| 连续快闪 N 次 | 已切换到第 N 个图层 (Profile) |
| 200ms 快速闪烁 | 正在连接 WiFi |
| 常亮（配置模式） | Web 服务器已监听 |
| 80ms 快速闪烁（配置模式） | Web 服务器未启动（检查 `web_host` / `web_port`） |

### 宏类型参考

| 模式 | long_press | auto_interval | 行为 |
|:----:|:----------:|:-------------:|------|
| 单击 | 0 | 0 | 按下执行一次事件序列 |
| 开关 | 0 | >0 | 按一次开启自动重复，再按一次关闭 |
| 长按 | 1 | 0 | 按住持续执行（需自行控制循环） |
| 长按自动 | 1 | >0 | 按住时以固定间隔循环执行，松开停止 |

## License

MIT · 作者：**NMB**
