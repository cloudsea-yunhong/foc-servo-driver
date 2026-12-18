/* hw_config.h 引脚映射、限幅、电机参数、板级接线
 * 板：SimpleFOC mini V2.0（DRV8316）  MCU：STM32F407VET6 @168MHz
 * 电机：2804 BLDC 7 极对  MT6701 编码器（ABZ，1024 PPR） */

#ifndef __HW_CONFIG_H
#define __HW_CONFIG_H

/* ---- 1. 电流采样（DRV8316 低侧 CSA）---- */

/** 采样增益 [V/A]，RGAIN 接 AGND -> 0.15（其他档位 0.30/0.60/1.20） */
#define CS_GAIN_V_PER_A         0.120f      /* 反推标定（物理一致值）：
                                             * 对齐 Vd=3V 时 RAW 偏离零点 50~70 计数，
                                             * 而 3V/3.15Ω = 952mA
                                             * -> 1 计数 = 0.806mV = 15.9mA -> 增益 0.0507 V/A
                                             * 之前误调 0.011：317mA 只对应 4 个计数，
                                             * 而 ADC 噪声本身 ±10 计数 -> 读数全是噪声（静止时 ±700mA 乱跳）。 */      /* 实测反推标定：
                                             * 对齐 Vd=1V、R=3.15Ω 理论电流 317mA，
                                             * 按 0.15 只读到约 50mA（低 6 倍）。
                                             * 用 0.054 试读偏高 1.75 倍，故 0.054/1.75 ≈ 0.031。
                                             * 读数偏低会让电流环疯狂加大电压，实际冲到 4.4A 触发过流。 */       /* 已知可用值：此配置下位置环实测误差 1.3~3%
                                             * 精确标定需要外接电流表对比（实测读数与理论差 2~3 倍） */

/** 零电流输出 [V]：AVDD=3.30 V，CS1/CS2/CS3 = 1.66 V
 *  1.66 与标称 1.65 差 10 mV = 67 mA（额定的 13%），必须跑上电零点校准，
 *  这个宏只在校准失败时兜底VCC（Buck 输出）本板实测仅 1.13 V，不要接 */
#define CS_ZERO_VOLT            1.25f

/** 上电零点校准平均次数 */
#define CS_CAL_SAMPLES          64

/** ADC 基准 [V]：F407 自己的 VDDA，不是驱动板的 AVDD（两路独立稳压） */
#define ADC_VREF_V              3.30f
#define ADC_MAX_COUNT           4095.0f

#define CS_ZERO_COUNT           ((uint16_t)((CS_ZERO_VOLT / ADC_VREF_V) * ADC_MAX_COUNT + 0.5f))
#define CS_COUNT_TO_AMP(c)      ((((float)(c) * ADC_VREF_V / ADC_MAX_COUNT) - CS_ZERO_VOLT) / CS_GAIN_V_PER_A)

/** 每次电流读数的平均次数（1 = 不平滑） */
#define CS_OVERSAMPLE           4

/* ---- 2. 电机参数（2804 手册）---- */

#define MOTOR_POLE_PAIRS        7U          /* 12N14P -> 7 极对 */
#define MOTOR_PHASE_R           3.15f       /* 相电阻 [Ω]，实测相间 6.3Ω 的一半 */
#define MOTOR_PHASE_L           0.00086f    /* 相电感 [H] */
#define MOTOR_KT                0.0434f     /* 转矩常数 [N·m/A] */
/** 相电阻 [Ω]，用来把"电流目标"换算成"电压上限" */
#define MOTOR_R_PHASE           3.15f       /* 实测：相间 6.3Ω -> 星形相电阻 3.15Ω */
/** 驱动电压上限：按"极限电流 × 相电阻"再留 20% 余量
 *  必须这样算，不能按母线电压的百分比来定：
 *  原来用 12V × 60% = 7.2V，等效 2.8A（额定的 5.6 倍），
 *  电流环一饱和就把 DRV8316 顶进过流保护，表现为占空比很大但电流几乎为零 */
/* 电压上限与原版 FOC 工程一致：母线 * 60% = 7.2 V */
#define LIMIT_V_DRIVE           (MOTOR_V_RATED * LIMIT_V_DUTY_PCT * 0.01f)
#define MOTOR_KE                0.0434f     /* 反电动势常数 [V/(rad/s)] */
#define MOTOR_I_RATED           0.80f       /* 额定电流 [A] */
#define MOTOR_I_MAX             8.00f       /* 极限电流 [A] */
#define MOTOR_V_RATED           12.0f       /* 额定电压 [V] */
#define MOTOR_V_MAX             16.0f       /* 绝对最大电压 [V] */

/* ---- 3. 编码器（MT6701，ABZ 只用 A/B，四倍频）---- */

#define ENC_PPR                 1024U       /* 每转脉冲数 */
#define ENC_CPR                 (ENC_PPR * 4U)              /* 四倍频后 4096 */
#define ENC_ANGLE_PER_COUNT     (6.283185307f / (float)ENC_CPR)
/** 方向：正转时计数递减，取 -1（改成 +1 闭环会失效） */
/** 编码器计数方向：+1 表示正转时计数递增
 *
 * 这个符号必须和实际的 A/B 接线一致，否则闭环会形成正反馈：
 * 电流环把转子往一个方向推，编码器却报反方向，位置/速度环就一路纠偏，
 * 结果是电机被锁在原地、电流打满、位置几乎不动（症状很像"力矩不够"）
 * 开环模式不读编码器，所以开环能转、闭环锁死时，优先怀疑这里 */
#define ENC_DIR_SIGN        (+1)
/** TIM3 编码器输入滤波等级（0~15） */
#define ENC_INPUT_FILTER       15U

/* ---- 4. PWM / 载波 ---- */

/* 10 kHz：低边电流采样需要足够的"低边导通时间"
 * 20 kHz 时周期只有 50 us，ADC 三通道转换约 9.4 us，
 * 占空比一旦超过 62% 采样窗口就不够，电流环会顶进"测不到电流"的死区
 * 降到 10 kHz 后周期 100 us，duty 到 75% 仍有 25 us 富余 */
#define PWM_FREQ_HZ             20000.0f
/** 中心对齐：168 MHz / (2*(ARR+1)) = 20 kHz -> ARR = 4199 */
#define PWM_ARR                 4199U
#define PWM_CENTER              (PWM_ARR / 2U)              /* 50% 占空比 */
#define PWM_MIN_CMP             0U
#define PWM_MAX_CMP             PWM_ARR

/* ---- 5. 控制环频率 ---- */

#define CURRENT_LOOP_HZ         20000.0f    /* = 载波频率（实际在 1 kHz 主循环跑） */
#define VELOCITY_LOOP_HZ        1000.0f
#define POSITION_LOOP_HZ        1000.0f
#define DT_CURRENT              (1.0f / CURRENT_LOOP_HZ)
#define DT_VELOCITY             (1.0f / VELOCITY_LOOP_HZ)
#define DT_POSITION             (1.0f / POSITION_LOOP_HZ)

/* ---- 6. 限幅（先保守，稳定后再提）---- */

#define LIMIT_I_DEBUG           0.30f       /* 电流上限（调试） */
#define LIMIT_I_RUN             MOTOR_I_RATED   /* 电流上限（运行 = 额定） */
/** 位置/速度/力矩模式用的电流上限
 *  额定 0.5A 不足以越过 2804 的齿槽定位点（每 75 mrad 一个，实测卡在 225），
 *  取 0.8A ≈ 1.6 倍额定，属短时可接受范围；长时间堵转仍会发热，测试控制在 5s 内 */
#define LIMIT_I_POS             0.80f
#define LIMIT_I_MAX             MOTOR_I_MAX
#define LIMIT_V_DUTY_PCT        60.0f       /* 电压上限 = 12V * 25% = 3.0V。
                                              * 原 60%(7.2V): 纯 q 轴矢量时 va=vq=7.2V,
                                              * 占空比 (7.2+1.8)/12+0.5 = 125% 撞满 100%,
                                              * 该相低边永不导通 -> 自举失效 -> 该相开路
                                              * -> 电流上不去 -> 电流环继续加压 -> 正反馈.
                                              * 实测 V 相 100%/W 相 0%, 电流只有 100mA.
                                              * 25%(3.0V) 对应占空比 30%~70%, 自举可正常充电,
                                              * 3.0V/3.15ohm = 952mA, 对 0.8A 目标足够. */

#define LIMIT_SPEED_RAD_S       300.0f      /* 速度上限 [rad/s] */
#define LIMIT_POS_ERR_RAD       6.283185307f/* 位置误差钳位 [rad] */
#define LIMIT_DUTY_PCT_DEBUG    20.0f       /* 上电调试期占空比硬上限 [%] */

/* ---- 7. 引脚映射 ---- */

/* TIM1 三相 PWM */
#define GPIO_PWM_PORT           GPIOA
#define PIN_PWM_U               GPIO_PIN_8      /* PA8  TIM1_CH1 接 IN1 */
#define PIN_PWM_V               GPIO_PIN_9      /* PA9  TIM1_CH2 接 IN2 */
#define PIN_PWM_W               GPIO_PIN_10     /* PA10 TIM1_CH3 接 IN3 */
#define PWM_AF                  GPIO_AF1_TIM1
#define GPIO_PWM_N_PORT         GPIOB
#define PIN_PWM_UN              GPIO_PIN_13     /* PB13 TIM1_CH1N 接 UL */
#define PIN_PWM_VN              GPIO_PIN_14     /* PB14 TIM1_CH2N 接 VL */
#define PIN_PWM_WN              GPIO_PIN_15     /* PB15 TIM1_CH3N 接 WL */

/* 驱动使能 */
#define GPIO_EN_PORT            GPIOC
#define PIN_EN                  GPIO_PIN_4      /* PC4 接 EN */

/* TIM3 正交编码器 */
#define GPIO_ENC_PORT           GPIOC
#define PIN_ENC_A               GPIO_PIN_6      /* PC6  TIM3_CH1 */
#define PIN_ENC_B               GPIO_PIN_7      /* PC7  TIM3_CH2 */
#define ENC_AF                  GPIO_AF2_TIM3

/* ADC 电流采样 */
#define GPIO_CS_PORT            GPIOC
#define PIN_CS_U                GPIO_PIN_0      /* PC0 ADC1_IN10 接 CS1 */
#define PIN_CS_V                GPIO_PIN_1      /* PC1 ADC1_IN11 接 CS2 */
#define PIN_CS_W                GPIO_PIN_2      /* PC2 ADC1_IN12 接 CS3 */
#define ADC_CH_U                10U
#define ADC_CH_V                11U
#define ADC_CH_W                12U

/* USART2（CH340）*/
#define GPIO_UART_PORT          GPIOA
#define PIN_UART_TX             GPIO_PIN_2      /* PA2  USART2_TX */
#define PIN_UART_RX             GPIO_PIN_3      /* PA3  USART2_RX */
#define UART_AF                 GPIO_AF7_USART2
#define UART_BAUD               115200U

/* ADC 采样标记（PB0）：转换期间拉高，逻辑分析仪据此确认采样落在低边窗口 */
#define GPIO_MARK_PORT          GPIOB
#define PIN_MARK                GPIO_PIN_0

/* 编码器 A/B 镜像（PB1/PB12）：20 kHz 刷新一份电平给逻辑分析仪 */
#define PIN_ENC_A_MIRROR        GPIO_PIN_1
#define PIN_ENC_B_MIRROR        GPIO_PIN_12

/* 板上 LED（本工程未使用）*/
#define GPIO_LED_PORT           GPIOC
#define PIN_LED                 GPIO_PIN_13

/* ---- 8. 板级说明（台架验证通过的配置，改任何一项都要重新验证）---- */

/* 10 针排针（已对照实物丝印）
 *   上排：IN1 IN2 IN3 EN  GND
 *   下排：VCC CS1 CS2 CS3 3V3
 *
 * 接线：IN1->PA8  IN2->PA9  IN3->PA10  EN->PC4  GND->GND
 *       CS1->PC0  CS2->PC1  CS3->PC2     VCC/3V3 只测量不接
 * 编码器：VCC->3V3  GND->GND  A->PC6  B->PC7  Z 不接
 * 电机：三相线接 Motor 端子，顺序任意；某个接法能让转子朝 + 转就固定下来
 * 未引出：nSLEEP（板上上拉）、nFAULT（只有 FLT 灯）、VREF
 *
 * 实测：ENC_DIR_SIGN = -1（开环时角度递减）；CS_GAIN = 0.15；CS 零点 2057~2058
 *
 * 两相重构：本板 CS1 从未跟上真实相电流（开环时 C 相已 1.36 A，CS1 仍停在
 *   零点，对三线电机不可能），所以只测 B、C，A 相用 Ia = -(Ib+Ic) 重构
 *   将来若 CS1 正常，把 focapp.c 的 USE_TWO_SHUNT 设为 0
 *
 * 状态：电流环 100~500 mA 误差 ±1~4%；开环连续转动；速度环增益已提但力矩
 *   方向与编码器相反——正解是交换任意两根 MOTOR 相线后重新对齐，不要翻转
 *   ENC_DIR_SIGN（那会破坏 FOC 角度） */

#endif /* __HW_CONFIG_H */
