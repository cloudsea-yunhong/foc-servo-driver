# 硬件资料

按「现在用 / 以前用但现在不用」分成两级（**逐文件/逐压缩包打开内容后分类**）：

- `01_当前项目_在用/` —— V3 当前这套：**STM32F407VET6 + GenBotter PD6010B + 2804 + MT6701**
- `02_历史资料_已不用/` —— 之前用过、现在不用的（SimpleFOC mini V2 / DRV8316、Arduino/ESP32 套件、通用参考）

---

## 01_当前项目_在用

### 驱动板_PD6010B/  （GenBotter PD6010B，12~60V / 10A，6 路 PWM）

| 文件 | 说明 |
|---|---|
| `PD6010B_GenBotter_原理图_V1.1.pdf` | GenBotter 版原理图（当前板子） |
| `PD6010B_GenBotter_原理图_V1.0.pdf` | 旧版原理图 |
| `PD6010B_GenBotter_用户手册.pdf` | GenBotter 用户手册 |
| `PD6010B_GenBotter_板卡介绍_5-7.pptx` | 高博士第 5 章：驱动板讲解（芯片选型/接口） |
| `PD6010B_ATK_用户手册.pdf` / `原理图_V1.0.pdf` | 正点原子 ATK-PD6010B（同款设计） |
| `芯片_IR2110S_数据手册.pdf` | 半桥栅极驱动（无死区，MCU 必须产生） |
| `芯片_IRFS3607_MOS管数据手册.pdf` | 功率 MOSFET 75V/80A |
| `芯片_TLP2355_光耦数据手册.pdf` | 6 路 PWM 光耦隔离 |
| `GenBotter_高博士_全套资料/` | 高博士 GenBotter 电机教程仓库全套（原理图/PPT/用户手册/案例/教材，334 MB） |

### 电机_2804/

| 子目录 | 内容 |
|---|---|
| `资料/` | `规格书2804电机A0版.pdf`（×2 来源）、`16-规格书2804电机A0版.docx`、`2804电机工程图.png`、`M创动工坊销售2804电机参数.jpg`、`2804的PID值推荐.jpg`、`2804+simplefoc接线示意图.jpg`（×2）、`12-2804+编码器+驱动板电机测试编码器和电机.pdf` |
| `3D模型/` | `2804直流无刷电机-M创动工坊.rar`、`2804直流无刷总装配体.rar`、`2804电机和轮胎组件.rar`、`2804+AS5600圆/方总装配体.rar` |

### 编码器_MT6701/

| 子目录 | 内容 |
|---|---|
| `资料/` | `MT6701_Rev.1.6_中文版.pdf`（×2）、`使用说明书-STM32读取MT6701.pdf`、`STM32-MT6701-PWM输出.pdf`、`3.STM32测试电机说明-标准库-MT6701.pdf`、`如何在SimpleFOC中加入MT6701编码器.pdf` |
| `3D模型/` | `MT6701板-3D文件.zip`（×2）、`4015+MT6701编码器.rar` |
| `参考代码/` | STM32 标准库读取（`STM32测试电机说明-标准库-MT6701.zip`）、MT6701-arduino 读取源码、MT6701-ABZ/SSI/PWM 测试、ESP32-SimpleFOC 蓝牙控制（ABZ/SSI）、ESP32-S3-SimpleFOC-MT6701 等 10 个 |

### MCU_STM32F407VET6/

| 子目录 | 内容 |
|---|---|
| `STM32F407VET6_开发板资料/` | **STM32F405/407 数据手册**、**STM32_F4VE-M 核心板原理图**、元件封装定位图（PcbDoc/PcbLib/SchLib）、F407VE 标准库模板工程（CORE+FWLIB）、OLED/TFT/LCD 例程、**STM32F4xx 参考手册 / Cortex-M3/M4 权威指南 / STM32F4 固件库**、芯片手册（AMS1117/AT24C02/CH340/DHT11/GT811/GT9147…）、CH341 驱动、FlyMcu ISP 工具 |
| `例程_F407/` | `STM32F407-FOC-Open-loop-main.zip`、`STM32_FOC_Leran-main.zip`（STM32F407VET6） |

---

## 02_历史资料_已不用

| 目录 | 之前是什么 | 为什么不用了 |
|---|---|---|
| `MiniV2资料/` | **SimpleFOC mini V2（DRV8316）** 驱动板资料 | V3 起换成 PD6010B（6 路 PWM + 3 路采样） |
| `FOC无刷伺服硬件资料/` | 早期 Arduino FOC（LC-Motor-SPFOC）/ 创动工坊（2804 剩余部分、AS5600、ESP32）/ STM32F103 参考项目 | 换板/换主控，只剩参考价值 |
| `M创动工坊分享资料2.94.1_V2.0资料包/` | 创动工坊 2.94.1（其余 ESP32/Arduino/AS5600/4015 等） | 主控/驱动都不是这套 |
| `资料B_精选/` | 2020ZM_Xdrive 原理图 | 早期参考 |
| `资料C_精选/` | 无刷电机资料大全（电动车控制器/论文/培训） | 通用参考 |
| `资料D：STM32-FOC资料/` | STM32 FOC 开源工程合集（F1/F3/F4/F405…） | 通用参考 |

> 注：`02_历史资料_已不用/` 下除 `MiniV2资料/` 外都在 .gitignore 里，不入仓库。
> 已移走的 2804 / MT6701 / F407 资料曾属于 `FOC无刷伺服硬件资料/`、`M创动工坊…资料包/`、`资料D`。
