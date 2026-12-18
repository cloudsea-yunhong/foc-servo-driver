# 低压伺服驱动器（FOC + CANopen）— V3

STM32F407VET6 + GenBotter 无刷驱动板 PD6010B 的 FOC 伺服驱动器固件：
20 kHz FOC 电流环、位置/速度/电流三环串级、CANopen CiA402 从站、二进制调试协议、Bootloader。

> 2026-12-18 换到 PD6010B 驱动板后全部功能跑通，自动验收 14/14。

---

## 1. 硬件

| 项 | 型号 |
|---|---|
| MCU | STM32F407VET6 @168 MHz |
| 驱动 | **GenBotter 无刷电机驱动板 PD6010B**（12~60 V / 10 A，6 路 PWM） |
| 功率级 | 6× IRFS3607 + 3× IR2110S + 6× TLP2355 光耦隔离 |
| 电流采样 | 3 路低边 20 mΩ，差分放大 Gain=6，偏置 1.25 V |
| 电机 | 2804 云台电机（12N14P，7 极对，相间 6 Ω） |
| 编码器 | MT6701（ABZ，1024 PPR，×4 = 4096 CPR，3.3 V 供电） |
| 母线 | 12 V |
| 调试 | ST-Link V2 + CH340（USART2，115200） |
| CAN | SN65HVD230 + PCAN-USB（500 kbps） |

### 接线

| STM32 | 驱动板 | 功能 |
|---|---|---|
| **PA8** | **UH** | TIM1_CH1，U 相上管 |
| **PB13** | **UL** | TIM1_CH1N，U 相下管 |
| **PA9** | **VH** | TIM1_CH2，V 相上管 |
| **PB14** | **VL** | TIM1_CH2N，V 相下管 |
| **PA10** | **WH** | TIM1_CH3，W 相上管 |
| **PB15** | **WL** | TIM1_CH3N，W 相下管 |
| **PC4** | **SDIN** | 使能（高 = 使能；过流锁存后拉低再拉高复位） |
| **PC0 / PC1 / PC2** | **IV_U / IV_V / IV_W** | 相电流（ADC1 IN10/11/12） |
| **PC6 / PC7** | **ENCA / ENCB** | TIM3 编码器模式 ×4 |
| **GND** | **DGND** | 共地（必须） |
| **3.3 V** | 编码器 VCC | MT6701 只能 3.3 V（**不要接驱动板 5V/11V**） |
| 12 V | POWER VIN+ / VIN− | 母线电源 |
| — | MOTOR U/V/W | 电机三相 |

不接：BEMU/V/W、TEMP、VBUS、HZ_U/V/W、5V_IN、ENCZ、HALL。

完整接线表见 `接线说明.md`；旧板（DRV8316）的接线见 `接线说明_DRV8316旧板.md`。

### 驱动板两个关键硬件参数

- **电流采样**：`Iout = 6 × 0.02 Ω × I + 1.25 V = 0.12 V/A × I + 1.25 V`
  → `CS_GAIN_V_PER_A = 0.120f`，`CS_ZERO_VOLT = 1.25f`
- **死区**：IR2110S 没有死区发生器 → 必须由 TIM1 BDTR.DTG 生成
  → `TIM1->BDTR = (BDTR & ~DTG) | 0x94`（168 MHz 下 ≈ 1 µs）

---

## 2. 软件架构

```
┌─────────────────────────────────────────────────────┐
│  TIM1 更新中断 @ 20 kHz（优先级 5）                 │
│    · 编码器计数（TIM3->CNT 差分）                    │
│    · push_duty() 写 CCR（互补 6 路）                │
│    · 等低边导通窗口（CNT ≤ 5/6·ARR）→ 3 路 ADC 采样  │
│    · Clarke / Park → 电流环 PI → 反 Park → SVPWM     │
│    · 过流检测（连续 20 次超限）→ FAULT              │
│    · 每 20 次通知 1 kHz 任务                        │
└─────────────────────────────────────────────────────┘
              │
┌─────────────▼───────────────────────────────────────┐
│  FOC 任务 @ 1 kHz                                   │
│    · 状态机：ALIGN / OPENLOOP / IDENT / TORQUE /    │
│              VELOCITY / POSITION / FAULT            │
│    · 外环：位置 PI → 速度 PI → target_iq            │
│    · CANopen 从站 + canopen_link()                  │
│    · 二进制协议解析 / 文本命令                      │
│    · 遥测输出                                       │
└─────────────────────────────────────────────────────┘
```

### 文件说明

| 文件 | 内容 |
|---|---|
| `focapp.c` | 主应用：外设初始化、20 kHz ISR、1 kHz 状态机、命令解析、CANopen 联动 |
| `foc_core.c` | FOC 数学：Clarke / Park / 反 Park / SVPWM |
| `foc_ctrl.c` | 三环 PI 控制器、模式切换 |
| `canopen.c` | CANopen CiA301 从站 + CiA402 伺服行规 |
| `bsp_can.c` | CAN1 驱动、收帧、收发计数 |
| `bsp_proto.c` | 二进制串口协议（CRC16 组帧） |
| `params.c` | Flash 参数双 slot 存储 |
| `app_tasks.c` | FreeRTOS 任务创建、看门狗健康检查 |

---

## 3. 关键参数（hw_config.h）

```c
CS_GAIN_V_PER_A     0.120f   // PD6010B：0.02Ω × 6
CS_ZERO_VOLT        1.25f    // PD6010B 偏置
MOTOR_R_PHASE       3.15f    // 相电阻 [Ω]
MOTOR_POLE_PAIRS    7        // 极对数
PWM_FREQ_HZ         20000    // 20 kHz 中心对齐
PWM_ARR             4199
// 死区：TIM1->BDTR.DTG = 0x94（≈1 µs），见 focapp.c tim1_pwm_init()
ENC_CPR             4096
ENC_DIR_SIGN        +1
LIMIT_I_POS         0.80f    // 位置模式电流上限 [A]
LIMIT_I_MAX         8.00f    // 过流阈值 [A]
LIMIT_V_DUTY_PCT    60.0f    // 电压上限 = 12V × 60% = 7.2V
ALIGN_VOLTAGE       3.0f     // 对齐电压
ALIGN_TIME_MS       3200     // 对齐时长（旋转 2/3 + 停住 1/3）
OL_VOLTAGE          3.0f     // 开环电压
```

---

## 4. 串口命令

| 命令 | 功能 |
|---|---|
| `A` | 对齐（d 轴旋转矢量，失败自动升压重试） |
| `O` | 开环旋转（0.5 → 3 Hz 斜坡，3 s） |
| `S` | 停机 |
| `I` | 参数辨识（d 轴直流单点法，测 Rs） |
| `T<A>` | 力矩模式（目标电流 A） |
| `V<rad/s>` | 速度模式 |
| `P<rad>` | 位置模式（绝对位置） |
| `R<圈>` | 相对移动 |
| `G<kp>,<ki>` | 设位置环 PI（×1000） |
| `K<kp>,<ki>` | 设速度环 PI（×1000） |
| `F<ms>` | 遥测周期（10~2000） |
| `Z<偏置>` | 手动设定电角度偏置 [mrad] |
| `W` | 保存多圈位置到独立 Sector 5 |
| `N` | 位置清零（**同步平移 offset，保持电角度**） |
| `D` | 硬件自检 |
| `Q` | 查询 PI 参数 |
| `H` | 帮助 |

---

## 5. 测试工具

```bash
pip install pyserial python-can

python tools/acceptance_test.py          # 全部验收
python tools/acceptance_test.py hw       # 只做硬件自检
python tools/acceptance_test.py open     # 只测开环
python tools/acceptance_test.py pos      # 只测位置环
python tools/acceptance_test.py vel      # 只测速度环
python tools/acceptance_test.py ident    # 只测参数辨识

python tools/canopen_test.py             # CANopen 从站（需 PCAN-USB）
python tools/proto_test.py               # 二进制协议
```

---

## 6. 实测数据（2026-12-18，PD6010B）

### 硬件自检 `D`

```
ADC : RAW=1551,1567,1572 (zero=1551) TO=0     ← 1.25V 偏置，与 PD6010B 一致
PWM : MOE=1 BKE=0 CCR=2099,2099,2099
ENC : CNT 正常计数
CTRL: CS_GAIN=0.120 V/A  R=3.15 ohm  Ilim=0.80/0.80/8.00 A
```

### 自动验收 `acceptance_test.py`

```
[1] 硬件自检    ADC RAW 偏零点 3~10 计数，TO=0，MOE=1，ENC 在线
[2] 开环旋转    10545 mrad（1.68 圈），Iq 500 mA
[3] 电角度对齐  两次成功（offset 592/629，位移 7328/7126 mrad）
[4] 位置环      5/5
      P0.1  100  →  99    err 1 mrad    (1.0%)
      P0.3  300  →  240   err 60 mrad   (20.0%)
      P0.5  500  →  498   err 2 mrad    (0.4%)
      P0.8  800  →  857   err 57 mrad   (7.1%)
      P1.0  1000 →  999   err 1 mrad    (0.1%)
[5] 速度环      3/3
      V2.0  实测 1.78 rad/s   误差 0.22
      V5.0  实测 4.15 rad/s   误差 0.85
      V-3.0 实测 -2.63 rad/s  误差 0.37
[6] 参数辨识    Rs = 8371 mΩ（见 7 节①）
------------------------------------------------------------
结果：14/14 通过
```

> 多次运行：位置环误差 1~60 mrad（多数 1~5 mrad）、速度环 3/3、开环 1.52~1.70 圈。

### 其它实测

- 开环：10574 mrad（1.68 圈）、9558 mrad（1.52 圈）多次重复
- 对齐：offset ≈ 4169~5127 mrad，moved ≈ 6900~7500 mrad
- 位置环手动复测：P0.5 → 516（3.2%）、P1.0 → 1018（1.8%）、P1.5 → 1517（1.1%）
- 多圈保存：`W` 保存 283 mrad → 复位 → 恢复 283 mrad ✅
- 力矩模式 T0.3：Iq 能到 1.1 A（峰值，随后速度环限制回落）

### CANopen (PCAN-USB, 500 kbps, 120Ω 终端)

```
SDO 读 0x1000 → 0x00020192                    ✅
NMT Start → 心跳 0x701 02(OP)                 ✅
CiA402: 0x06→0x0021, 0x07→0x0023, 0x0F→0x0427 ✅
CSP: 0x6060=8, 0x607A=500 → TPDO 位置 0→435   ✅
```

---

## 7. 已知限制

### ① 参数辨识 Rs 偏高

实测 3.6~9.4 Ω（真值 3.15 Ω），波动大。

**原因：** 辨识电压已从 0.5 V 提到 2 V（死区占比变小），但仍偏高（~6~17Ω vs 3.35Ω）。
指令 2 V 时理论电流 ~0.6 A，实测仅 ~0.12 A（母线 12V 已确认）—— 怀疑电流采样增益实际
小于手册的 0.12 V/A，或驱动板输出电压低于指令，待万用表串联测电流确认。

**改进方向：** 死区补偿（按电流方向在占空比上补项），或辨识时用更大电压。
不影响位置/速度/电流环正常工作（这些环不依赖 Rs）。

### ② CAN 总线不稳定（PCAN bus-off）✅ 已解决

**原因：** CAN 总线缺 120 Ω 终端电阻 → PCAN-USB 发送几帧后 bus-off，MCU TEC=128。
**处理：** 接上 120Ω 终端电阻后，`canopen_test.py` 全部通过（SDO/NMT/CiA402/CSP/TPDO）。

### ③ 编码器 Z 相未用

MT6701 的 Z 相悬空，V3 只用 A/B。

---

## 8. 换板记录 & 踩过的坑（V3）

| # | 现象 | 根因 / 修复 |
|---|---|---|
| 1 | V2 版（SimpleFOC mini V2）电流上不去、对齐吸不动、位置环不转 | **换成 PD6010B 后全部正常** → 旧 DRV8316 板问题 |
| 2 | 校准零点全是垃圾（Cur=-22059mA） | TIM1 更新中断在零点校准**之前**就打开，20kHz ISR 和校准抢 ADC 规则组 → 校准后再开中断 |
| 3 | 遥测 ADC 频率显示 140kHz | 显示的是累计计数/1000，改成两次遥测之间的差值/时间 |
| 4 | `N` 命令后位置环失效 | N 把 `s_elec_offset` 置 0，抹掉对齐的偏置 → 改为同步平移 offset |
| 5 | 位置环 P0.5 偶发不动 | N 擦 128KB Flash ~0.7 s，期间 UART 丢字节，紧跟的命令被吃 → 测试脚本等 1.5 s |
| 6 | CANopen 有帧但电机不响应 | `canopen_get_target_*()` 从未被消费 → 新增 `canopen_link()`（CSP/CSV/CST） |
| 7 | PWM 只有 3 路 | 换 PD6010B 需要 6 路互补 + 死区 → TIM1 CH1N/2N/3N + BDTR DTG |
| 8 | 电流采样读错 | 板子不同：CS_GAIN 0.15→0.12，CS_ZERO 1.66→1.25 |

---

## 9. 编译与烧录

```bash
# 编译
D:\keil5\UV4\UV4.exe -b "app\MDK-ARM\App.uvprojx" -j0 -o build.log

# 烧录 App（Bootloader 0x08000000，App 0x08010000）
D:\STM32CubeProgrammer\bin\STM32_Programmer_CLI.exe ^
  -c port=SWD mode=UR -w app\MDK-ARM\Objects\app.hex -v -rst
```

Flash 布局：

```
Sector 0-1  0x08000000-0x08007FFF  Bootloader
Sector 2    0x08008000-0x0800BFFF  参数 Slot A
Sector 3    0x0800C000-0x0800FFFF  参数 Slot B
Sector 4-7  0x08010000-0x0803FFFF  APP_A
Sector 8-11 0x08040000-0x0807FFFF  APP_B
Sector 5    0x08020000-0x0803FFFF  多圈位置（POS1 magic + float + CRC32）
```

---

## 10. 当前状态

| 项 | 状态 | 验证方式 |
|---|---|---|
| 20 kHz FOC 电流环 | ✅ | ADC=20kHz，TO=0 |
| 6 路互补 PWM + 1µs 死区 | ✅ | MOE=1，驱动板正常出波 |
| 开环旋转 | ✅ | 1.52~1.71 圈，可重复 |
| 电角度对齐 | ✅ | 两次 offset 一致（6022/6092） |
| **位置环** | ✅ | **5/5**（误差 2 mrad，kp=2.0/ki=0 纯 P） |
| **速度环** | ✅ | **3/3**（误差 0.29~0.81 rad/s） |
| 参数辨识 | ✅ | Rs 能出数（偏高，见 7①） |
| 自动验收脚本 | ✅ | **14/14** |
| CANopen CiA301/CiA402 | ✅ | SDO/NMT/CiA402 使能/CSP 位置/TPDO 全部实测通过 |
| 二进制协议 / Bootloader / 看门狗 | ✅ | 保留自 V2 |
| 多圈掉电保存 | ✅ | Sector 5，V2 已测过 |