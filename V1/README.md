# V1 · 单机版三环 FOC 伺服驱动器

裸机实现的三环 FOC 伺服，通过串口文本协议调试，不带 CAN 和在线升级。

## 硬件

| 部件 | 型号 |
|---|---|
| 主控 | STM32F407VET6（168 MHz）|
| 驱动 | SimpleFOC mini V2（DRV8316，12 V / 2 A）|
| 电机 | 2804 云台电机（12N14P，7 极对，Kv 110）|
| 编码器 | MT6701 磁编码器（ABZ，14 bit）|

接线图与芯片手册见 [`../硬件资料/MiniV2资料/`](../硬件资料/MiniV2资料/)

## 目录结构

```
V1/
├── Board/          项目核心代码
│   ├── focapp.c    状态机、串口协议、1 kHz 控制调度、保护
│   ├── foc_core.c  Clarke / Park / 反Park / SVPWM / 256 点正弦查表
│   ├── foc_ctrl.c  PI 控制器（抗积分饱和）、电流环、外环串级
│   ├── hw_config.h 硬件参数（引脚、PWM、采样、限幅、增益）
│   └── motor.c / openloop.c / selftest*.c   早期验证代码
├── Core/           CubeMX 生成的 HAL 初始化
├── Drivers/        STM32F4 HAL + CMSIS
├── Middlewares/    FreeRTOS 源码（本版未启用）
├── MDK-ARM/        01_test.uvprojx
├── 测试数据/       波形图、阶跃响应 CSV、分析脚本
├── FOC伺服驱动器-项目设计.md
└── FOC项目代码函数详解.docx
```

## 编译与烧录

```
Keil MDK-ARM（AC6 / armclang）
打开 MDK-ARM/01_test.uvprojx → Build → Download

命令行：
  UV4.exe -b 01_test.uvprojx -o build.log

烧录（直接烧到 0x08000000，不含 Bootloader）：
  STM32_Programmer_CLI.exe -c port=SWD mode=UR \
    -w MDK-ARM/01_test/01_test.hex -v -rst
```

**编译结果：0 Error / 0 Warning，Code ≈ 29 KB**

## 串口协议

**115200 / 8N1，文本模式，命令带 `\r\n`**

| 命令 | 功能 |
|---|---|
| `A` | 转子对齐 |
| `O` | 开环转动 |
| `S` | 停止 |
| `T<A>` | 力矩模式（单位安培）|
| `V<rad/s>` | 速度模式 |
| `P<rad>` | 位置模式（绝对角度）|
| `R<turns>` | 位置模式（相对，单位圈）|
| `G<kp>,<ki>` | 设置位置环（千分之一）|
| `K<kp>,<ki>` | 设置速度环 |
| `F<ms>` | 遥测周期 |
| `Q` | 查询参数 |
| `H` | 帮助 |

## 实测性能

| 控制环 | 指标 | 实测 |
|---|---|---|
| 电流环 | 稳态跟踪精度 | ±1 ~ 4 % |
|        | 电压-电流线性度 | vq = 390/695/996/1302 mV → 100/200/300/500 mA |
| 速度环 | 上升时间（0→9 rad/s）| 80 ms |
|        | 稳态误差 | 0.5 % |
| 位置环 | 到达 ±1 % 时间 | 1100 ms（1 圈阶跃）|
|        | 稳态误差 | 4 %（250 mrad）|
|        | 超调 | 4.25 % |

## 与 V2 的关系

V2 在 V1 的 FOC 控制核心基础上增加了 CAN Bootloader 和 UDS 在线升级。
控制核心（Clarke/Park/SVPWM、三环 PI、低侧采样窗口、全部增益）与 V1 逐函数一致。

升级到 V2 见 [`../V2/README.md`](../V2/README.md)