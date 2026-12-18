/* focapp.c 外设初始化、20 kHz ISR、1 kHz 控制步、状态机、串口命令
 *
 * 时序：全部控制周期来自 TIM1 更新中断，不用 HAL_GetTick（时基不可靠）
 * 电流：DRV8316 为低侧采样，必须在低边 MOSFET 导通窗口内采 */

#include "focapp.h"
#include "main.h"
#include "hw_config.h"
#include "foc_core.h"
#include "foc_ctrl.h"
#include "canopen.h"
#include "bsp_proto.h"
#include "params.h"
#include "flash_if.h"

/* FreeRTOS：TIM1 ISR 用任务通知唤醒 FOC 任务 */
#include "FreeRTOS.h"
#include "task.h"

#include <stdarg.h>
#include <stdio.h>
#include <math.h>
#include <stdlib.h>
#include <string.h>

/* CS1 读数异常，改用两相重构 */
#define USE_TWO_SHUNT       1

/* 相电流一阶低通系数：
 * 20 kHz 采样下开关噪声约 ±300 mA，而电流环带宽通常 <500 Hz，
 * 用 alpha=0.25 的低通（截止 ≈ 20k*0.25/2π ≈ 800 Hz）压掉噪声，
 * 引入的相位滞后在电流环带宽内可接受。0 = 关闭滤波。 */
#ifndef I_FILT_ALPHA
#define I_FILT_ALPHA        0.25f
#endif
#define ADC_OVERSAMPLE      1u           /* 过采样试过 4 次：背靠背 SWSTART 导致 ADC 读回垃圾值，回退到 1 */
#define I_FILT_ENABLE       0            /* V1 没有这个滤波；开启后在电流环穿越频率处引入约 60 度相位滞后，导致电流环失稳/响应迟缓 */

/* 1 = ADC 注入组由 TIM1_CC4 硬件触发
 * 0 = 由 TIM1 更新中断在低边窗口内软件触发（当前使用）
 *
 * 硬件触发虽然省 CPU，但中心对齐下 CC4 每周期有两次下降沿，
 * 下行那次会和注入组的连续转换重叠开关沿，电流噪声大到不可用。 */
#ifndef ADC_USE_HW_TRIGGER
#define ADC_USE_HW_TRIGGER  0
#endif

#define DT_STEP             0.001f       /* FOC 计算步长：挪到 1kHz 任务后使用（与 V1 一致） */
#define ISR_DIV_1KHZ        20u         /* 20 kHz ÷ 20 = 1 kHz */

#define ALIGN_VOLTAGE       5.0f        /* 和 OL_VOLTAGE 一致：开环 5V 实测能带动转子 */
#define ALIGN_FREQ          3.0f        /* 对齐旋转频率 [Hz 电角度]：和开环目标频率一致（开环 3Hz 实测能带动转子） */
#define ALIGN_SLOW_FREQ     0.3f         /* 对齐末段慢速频率 [Hz]，让转子跟上磁场相位 */
#define ALIGN_TIME_ISR      (60000u)    /* 20 kHz 下计 3 秒（和开环的爬升时间相当） */

#define OL_RAMP_ISR         (20000u)    /* 频率斜坡持续 1 秒 */
#define OL_F_START          0.5f        /* 起始电频率 [Hz] */
#define OL_F_TARGET         3.0f        /* 目标电频率 [Hz]，约 26 rpm */
/* 开环施加的 q 轴电压
 *
 * 这个值必须按"额定电流 × 相电阻"来定，不能凭"能转起来"来定：
 * 相电阻约 2.54 Ω，额定电流 0.5 A → 安全电压只有 1.27 V
 * 原来设 5.0 V，等效 2 A（4 倍额定、10 W），空载跑十几秒就能闻到焦味
 * 取 1.2 V ≈ 0.47 A，既在额定内又能让转子起转 */
#define OL_VOLTAGE          5.0f        /* V1 原注释：低于这个值转子起不来。
                                         * 之前降到 1.2V 是为了防过热，但 380mA 根本推不动齿槽，
                                         * 开环完全起不来。恢复 5V，靠下面的限流回退控制发热 */
/** 开环最长运行时间 [ms]，到点自动停，防止无人值守时长时间堵转 */
#define OL_TIMEOUT_MS       3000u
/** 开环限流回退步长 [V/ms] 与最低电压 */
#define OL_BACKOFF_STEP     0.02f
#define OL_V_MIN            0.3f

static TIM_HandleTypeDef  s_htim1;
static TIM_HandleTypeDef  s_htim3;
static UART_HandleTypeDef s_huart2;
static foc_ctrl_t         s_ctrl;

typedef enum {
    ST_IDLE = 0,
    ST_ALIGN,
    ST_OPENLOOP,
    ST_TORQUE,
    ST_VELOCITY,
    ST_POSITION,
    ST_IDENT,       /* 参数辨识：d 轴施加可编程电压 */
    ST_FAULT,
    ST_CALIB                /* 电角度自校准扫描 */
} app_state_t;

static volatile app_state_t s_state;

/* ---- 中断域 ---- */
static volatile uint32_t s_isr_count;        /* TIM1 中断累计次数 */
static volatile uint32_t s_adc_count;        /* ADC 注入组中断累计次数（应 ≈ 20 kHz） */
static volatile uint32_t s_adc_timeout;      /* ADC 转换超时次数（正常应为 0） */
static uint32_t s_fault_ticks;               /* FAULT 持续计时（1kHz） */

/* 电角度自校准 */
static uint8_t  s_cal_step;                 /* 当前扫描序号 */
static uint8_t  s_cal_best_idx;             /* 最佳序号 */
static float    s_cal_best_err;             /* 最佳（最小）误差 */
static float    s_cal_best_off;             /* 最佳偏置 [rad] */
static uint16_t s_cal_ms;                   /* 本步计时 */
static float    s_cal_base_pos;             /* 扫描基点 */

/* 自举电容维持抖动（dither）
 *
 * DRV8316 用单电源 + 自举给高边供电，自举电容只在该相【低边导通】时充电。
 * 位置/速度模式下角度来自编码器，转子不动时角度恒定 -> 电压矢量静止
 * -> 某相占空比长期偏低/偏高 -> 低边导通时间不足 -> 自举电容放干
 * -> 该相高边失效 -> 三相缺相 -> 电流骤降 -> 力矩不足 -> 转子更不动（死锁）。
 *
 * 给电角度叠加一个高频小幅抖动，让占空比持续变化，自举电容就能一直充电。
 * 幅度 0.15 rad（8.6° 电角度）足以让三相占空比产生几 % 的摆动，
 * 对电流的影响 <5%，对位置精度几乎无感。
 */
#define DITHER_AMP_RAD      0.15f
#define DITHER_FREQ_HZ      300.0f
static float s_dither_phase;

/* 对齐重试 */
static float    s_align_mech0;              /* 对齐开始时的机械角 */
static uint8_t  s_align_retry;              /* 已重试次数 */
static float    s_align_freq = 0.0f;        /* 对齐时的旋转频率 [Hz电] */
static volatile uint32_t s_align_cnt;
static volatile uint32_t s_ol_cnt;
static float            s_ol_v;
static volatile uint8_t s_oc_cnt;   /* 连续过流计数 */
static volatile uint8_t s_fault_msg;/* 过流故障待打印标志（ISR 里不 printf） */

/* 1 kHz 决策层给 20 kHz 执行层用的指令 */
static volatile float    s_ol_freq;          /* 开环电频率 [Hz]，任务每 1 ms 更新 */

/* ---- 参数辨识 ---- */
#define IDENT_V_RS          0.50f       /* Rs 低电压点 [V]：R=3.15Ω -> 159mA */
#define IDENT_V_LD          1.00f       /* Rs 高电压点 / Ld 阶跃 [V]：-> 317mA，在额定 0.5A 内 */
#define IDENT_ALIGN_MS      1500u       /* 对齐时间 */
#define IDENT_STEP_MS       2u          /* 电感阶跃后读取时刻 [ms] */

static volatile float    s_ident_vd;        /* ISR 施加的 d 轴电压 */
static uint8_t           s_id_step;
static uint32_t          s_id_ms;
static float             s_id_v1, s_id_i1, s_id_i2;
static float             s_id_rs, s_id_ld;
static float             s_id_acc;
static uint32_t          s_id_n;
static uint32_t          s_id_n_saved;
static volatile uint8_t  s_ld_arm;      /* 1 = 下一周期阶跃，开始计时 */
static volatile uint8_t  s_ld_cnt;      /* 阶跃后经过的中断周期数 */
static volatile float    s_ld_i0;       /* 阶跃前电流 */
static volatile float    s_ld_i1;       /* 阶跃后 50us 电流 */

static volatile float    s_theta_e;          /* 电角度 [rad] */
static volatile float    s_theta_ol;         /* 开环角度 [rad] */
static volatile float    s_align_vd;         /* 对齐时强加的电压 */

static volatile uint16_t s_raw[3];
static volatile float    s_ia, s_ib, s_ic;   /* 实测相电流（滤波后） */
static float             s_ia_f, s_ib_f, s_ic_f;   /* 低通状态 */
static volatile float    s_id, s_iq;         /* Park 变换后 */

static volatile uint16_t s_ccr[3];

/* ---- 编码器 ---- */
static int16_t  s_enc_last;                  /* 只在 20 kHz ISR 里读写 */
static int32_t  s_enc_total;                 /* 带符号，可跨多圈 */
static float    s_mech_angle;                /* 机械角 [rad]，20 kHz ISR 连续累加 */
static float    s_mech_vel;                  /* 机械角速度 [rad/s]，1 kHz 差分 */
static float    s_enc_angle_prev;            /* 1 kHz 差分求速度用 */

/* ---- 校准 / 对齐 ---- */
static uint16_t s_zero[3];
static float    s_elec_offset;               /* 编码器到电角度零点的偏置 */

/* 软限位：enter_position() 会把目标钳到这个区间内，防止撞机械限位。
 * 默认 ±1000 rad，够大部分台架用；上位机可通过 PROTO_CMD_SET_LIMITS 改。 */
static float    s_soft_min = -1000.0f;
static float    s_soft_max =  1000.0f;
static float    s_mech_at_align;             /* 对齐时的机械角 */

/* ---- 外环计时 ---- */
static volatile uint8_t s_tick_1khz;
static uint32_t s_last_step;
static uint32_t s_last_telemetry;
static uint32_t s_telemetry_ms = 250u;   /* 遥测周期，可用 F<ms> 设置 */
static uint32_t s_last_vel;
static uint32_t s_last_pos;

/* FOC 任务句柄：TIM1 ISR 通过它发任务通知 */
static TaskHandle_t s_foc_task;


#define RX_RING_SIZE   64u

static volatile uint8_t  s_rx_ring[RX_RING_SIZE];
static volatile uint16_t s_rx_head;
static volatile uint16_t s_rx_tail;

#define TX_RING_SIZE   512u

static volatile uint8_t  s_tx_ring[TX_RING_SIZE];
static volatile uint16_t s_tx_head;
static volatile uint16_t s_tx_tail;

void USART2_IRQHandler(void)
{
    /* ---- 发送：把环形缓冲排空 ---- */
    if (USART2->SR & USART_SR_TXE) {
        if (s_tx_tail != s_tx_head) {
            USART2->DR = s_tx_ring[s_tx_tail];
            s_tx_tail = (uint16_t)((s_tx_tail + 1u) % TX_RING_SIZE);
        } else {
            USART2->CR1 &= ~USART_CR1_TXEIE;
        }
    }

    if (USART2->SR & USART_SR_RXNE) {
        uint8_t b = (uint8_t)(USART2->DR & 0x00FFu);
        uint16_t nx = (uint16_t)((s_rx_head + 1u) % RX_RING_SIZE);
        if (nx != s_rx_tail) {
            s_rx_ring[s_rx_head] = b;
            s_rx_head = nx;
        }
    }
    if (USART2->SR & (USART_SR_ORE | USART_SR_FE | USART_SR_NE)) {
        (void)USART2->DR;                       /* 清错误标志 */
    }
}

static int rx_get(uint8_t *out)
{
    if (s_rx_head == s_rx_tail) {
        return 0;
    }
    *out = s_rx_ring[s_rx_tail];
    s_rx_tail = (uint16_t)((s_rx_tail + 1u) % RX_RING_SIZE);
    return 1;
}
static void uart2_init(void)
{
    GPIO_InitTypeDef gpio = {0};

    __HAL_RCC_USART2_CLK_ENABLE();
    __HAL_RCC_GPIOA_CLK_ENABLE();

    gpio.Pin       = PIN_UART_TX | PIN_UART_RX;
    gpio.Mode      = GPIO_MODE_AF_PP;
    gpio.Pull      = GPIO_PULLUP;
    gpio.Speed     = GPIO_SPEED_FREQ_VERY_HIGH;
    gpio.Alternate = UART_AF;
    HAL_GPIO_Init(GPIO_UART_PORT, &gpio);

    s_huart2.Instance          = USART2;
    s_huart2.Init.BaudRate     = UART_BAUD;
    s_huart2.Init.WordLength   = UART_WORDLENGTH_8B;
    s_huart2.Init.StopBits     = UART_STOPBITS_1;
    s_huart2.Init.Parity       = UART_PARITY_NONE;
    s_huart2.Init.Mode         = UART_MODE_TX_RX;
    s_huart2.Init.HwFlowCtl    = UART_HWCONTROL_NONE;
    s_huart2.Init.OverSampling = UART_OVERSAMPLING_16;
    HAL_UART_Init(&s_huart2);

    /* 中断 + 环形缓冲：阻塞发送期间到达的命令字节会被丢掉 */
    __HAL_UART_ENABLE_IT(&s_huart2, UART_IT_RXNE);
    HAL_NVIC_SetPriority(USART2_IRQn, 6, 0);
    HAL_NVIC_EnableIRQ(USART2_IRQn);
}

/* 状态号 -> 短标签（ASCII：AC6 不能发多字节字面量） */
static const char *state_name(unsigned st)
{
    switch (st) {
    case 0u: return "STOP";
    case 1u: return "ALIGN";
    case 2u: return "OPEN";
    case 3u: return "TORQUE";
    case 4u: return "SPEED";
    case 5u: return "POS";
    default: return "FAULT";
    }
}

static char s_txbuf[230];

/* 公开接口：把 n 个字节塞进 USART2 的 TX 环形缓冲（bsp_uart_printf 转发用） */
void FocLogWrite(const char *s, int n)
{
    int k;

    if (n <= 0) {
        return;
    }
    for (k = 0; k < n; k++) {
        uint16_t nx = (uint16_t)((s_tx_head + 1u) % TX_RING_SIZE);
        if (nx == s_tx_tail) { break; }
        s_tx_ring[s_tx_head] = (uint8_t)s[k];
        s_tx_head = nx;
    }
    USART2->CR1 |= USART_CR1_TXEIE;
}

static void log_printf(const char *fmt, ...)
{
    va_list ap;
    int n;

    va_start(ap, fmt);
    n = vsnprintf(s_txbuf, sizeof(s_txbuf), fmt, ap);
    va_end(ap);

    if (n > 0) {
        if (n > (int)sizeof(s_txbuf) - 1) {
            n = (int)sizeof(s_txbuf) - 1;
        }
        FocLogWrite(s_txbuf, n);
    }
}

/* newlib-nano 没有浮点 printf，手工拆整数和小数 */

static void en_init(void)
{
    GPIO_InitTypeDef gpio = {0};

    __HAL_RCC_GPIOC_CLK_ENABLE();
    gpio.Pin   = PIN_EN;
    gpio.Mode  = GPIO_MODE_OUTPUT_PP;
    gpio.Pull  = GPIO_NOPULL;
    gpio.Speed = GPIO_SPEED_FREQ_LOW;
    HAL_GPIO_Init(GPIO_EN_PORT, &gpio);

    /* EN 必须保持高电平：SimpleFOC mini 把 EN 接到了 DRV8316 的
     * nSLEEP，拉低会让整颗芯片进入休眠、内部 AVDD 也随之关断，
     * 于是低边电流采样（CSA）输出 0 V，零点校准全部失败
     * （实测 raw 从 ~2059 掉到 ~200）。
     *
     * 所以「上电不动」不能靠 EN，而是靠占空比恒为 50%（零矢量）
     * 且状态机停在 ST_IDLE。 */
    HAL_GPIO_WritePin(GPIO_EN_PORT, PIN_EN, GPIO_PIN_SET);
}

/* 保留这个接口：将来若改用独立的 nSLEEP 引脚做安全关断，
 * 必须确认不会同时切断 CSA 供电。当前不使用。 */
static inline void en_set(int on)
{
    (void)on;
}


/* PB0 采样标记、PB1 编码器镜像，给逻辑分析仪看。
 *
 * 注意：PB12 不再作为编码器 B 相镜像！
 * PB12 同时是 TIM1_BKIN（刹车输入），一旦它被拉低，
 * 硬件会自动清 MOE、关断三相输出（实测 BDTR 的 BKE=1、MOE=0，
 * 现象是 CCR 正常变化但电机完全没有电流）。
 * 调试需要看 B 相时改用其它空闲引脚。 */
static void enc_mirror_init(void)
{
    GPIO_InitTypeDef gpio = {0};

    /* PB1 只做 A 相镜像输出。
     * PB12 不能配成输出：它是 TIM1_BKIN（刹车输入），
     * 被拉低会触发硬件刹车、清掉 MOE、三相输出全关。 */
    gpio.Pin   = PIN_ENC_A_MIRROR;
    gpio.Mode  = GPIO_MODE_OUTPUT_PP;
    gpio.Pull  = GPIO_NOPULL;
    gpio.Speed = GPIO_SPEED_FREQ_VERY_HIGH;
    HAL_GPIO_Init(GPIOB, &gpio);

    gpio.Pin   = PIN_ENC_B_MIRROR;      /* PB12 -> 上拉输入，保证 BKIN 为高 */
    gpio.Mode  = GPIO_MODE_INPUT;
    gpio.Pull  = GPIO_PULLUP;
    gpio.Speed = GPIO_SPEED_FREQ_LOW;
    HAL_GPIO_Init(GPIOB, &gpio);
}

static void mark_init(void)
{
    GPIO_InitTypeDef gpio = {0};

    __HAL_RCC_GPIOB_CLK_ENABLE();
    gpio.Pin   = PIN_MARK;
    gpio.Mode  = GPIO_MODE_OUTPUT_PP;
    gpio.Pull  = GPIO_NOPULL;
    gpio.Speed = GPIO_SPEED_FREQ_VERY_HIGH;
    HAL_GPIO_Init(GPIO_MARK_PORT, &gpio);
    HAL_GPIO_WritePin(GPIO_MARK_PORT, PIN_MARK, GPIO_PIN_RESET);
}

static void tim1_pwm_init(void)
{
    GPIO_InitTypeDef        gpio = {0};
    TIM_OC_InitTypeDef      oc   = {0};
    TIM_ClockConfigTypeDef  csc  = {0};
    TIM_MasterConfigTypeDef msc  = {0};

    __HAL_RCC_TIM1_CLK_ENABLE();
    __HAL_RCC_GPIOA_CLK_ENABLE();

    gpio.Pin       = PIN_PWM_U | PIN_PWM_V | PIN_PWM_W;
    gpio.Mode      = GPIO_MODE_AF_PP;
    gpio.Pull      = GPIO_NOPULL;
    gpio.Speed     = GPIO_SPEED_FREQ_VERY_HIGH;
    gpio.Alternate = PWM_AF;
    HAL_GPIO_Init(GPIO_PWM_PORT, &gpio);

    s_htim1.Instance               = TIM1;
    s_htim1.Init.Prescaler         = 0;
    s_htim1.Init.CounterMode       = TIM_COUNTERMODE_CENTERALIGNED1;
    s_htim1.Init.Period            = PWM_ARR;
    s_htim1.Init.ClockDivision     = TIM_CLOCKDIVISION_DIV1;
    s_htim1.Init.RepetitionCounter = 1;   /* 每个 PWM 周期一次更新 */
    s_htim1.Init.AutoReloadPreload = TIM_AUTORELOAD_PRELOAD_ENABLE;
    HAL_TIM_PWM_Init(&s_htim1);

    csc.ClockSource = TIM_CLOCKSOURCE_INTERNAL;
    HAL_TIM_ConfigClockSource(&s_htim1, &csc);

    oc.OCMode       = TIM_OCMODE_PWM1;
    oc.Pulse        = PWM_CENTER;
    oc.OCPolarity   = TIM_OCPOLARITY_HIGH;
    oc.OCFastMode   = TIM_OCFAST_DISABLE;
    oc.OCIdleState  = TIM_OCIDLESTATE_RESET;
    oc.OCNIdleState = TIM_OCNIDLESTATE_RESET;
    HAL_TIM_PWM_ConfigChannel(&s_htim1, &oc, TIM_CHANNEL_1);
    HAL_TIM_PWM_ConfigChannel(&s_htim1, &oc, TIM_CHANNEL_2);
    HAL_TIM_PWM_ConfigChannel(&s_htim1, &oc, TIM_CHANNEL_3);

    /* CH4：只做 ADC 注入组的硬件触发源，不配置 GPIO、不输出引脚。
     * 中心对齐模式下 CNT 每次经过 CCR4 产生一次比较事件，
     * ADC 的 JEXTSEL = TIM1_CC4 直接触发注入组，CPU 不参与采样启动。
     * 采样点沿用 ARR×5/8（低边导通窗口、开关噪声最小处） */
    {
        TIM_OC_InitTypeDef oc4 = {0};
        oc4.OCMode       = TIM_OCMODE_PWM1;
        oc4.Pulse        = (uint32_t)(PWM_ARR * 5u / 8u);
        oc4.OCPolarity   = TIM_OCPOLARITY_HIGH;
        oc4.OCFastMode   = TIM_OCFAST_DISABLE;
        oc4.OCIdleState  = TIM_OCIDLESTATE_RESET;
        oc4.OCNIdleState = TIM_OCNIDLESTATE_RESET;
        HAL_TIM_PWM_ConfigChannel(&s_htim1, &oc4, TIM_CHANNEL_4);
    }

    /* TRGO=update，留给将来硬件触发 ADC */
    msc.MasterOutputTrigger = TIM_TRGO_UPDATE;
    msc.MasterSlaveMode     = TIM_MASTERSLAVEMODE_DISABLE;
    HAL_TIMEx_MasterConfigSynchronization(&s_htim1, &msc);

    __HAL_TIM_CLEAR_FLAG(&s_htim1, TIM_FLAG_UPDATE);
    __HAL_TIM_ENABLE_IT(&s_htim1, TIM_IT_UPDATE);
    /* 优先级 5：必须 >= configLIBRARY_MAX_SYSCALL_INTERRUPT_PRIORITY(5)，
     * 这样 ISR 里才能调用 FreeRTOS 的 vTaskNotifyGiveFromISR() */
    HAL_NVIC_SetPriority(TIM1_UP_TIM10_IRQn, 5, 0);
    HAL_NVIC_EnableIRQ(TIM1_UP_TIM10_IRQn);
}

static void tim3_encoder_init(void)
{
    GPIO_InitTypeDef        gpio = {0};
    TIM_Encoder_InitTypeDef enc  = {0};
    TIM_MasterConfigTypeDef msc  = {0};

    __HAL_RCC_TIM3_CLK_ENABLE();
    __HAL_RCC_GPIOC_CLK_ENABLE();

    gpio.Pin       = PIN_ENC_A | PIN_ENC_B;
    gpio.Mode      = GPIO_MODE_AF_PP;
    gpio.Pull      = GPIO_PULLUP;
    gpio.Speed     = GPIO_SPEED_FREQ_VERY_HIGH;
    gpio.Alternate = ENC_AF;
    HAL_GPIO_Init(GPIO_ENC_PORT, &gpio);

    s_htim3.Instance               = TIM3;
    s_htim3.Init.Prescaler         = 0;
    s_htim3.Init.CounterMode       = TIM_COUNTERMODE_UP;
    s_htim3.Init.Period            = 65535u;
    s_htim3.Init.ClockDivision     = TIM_CLOCKDIVISION_DIV1;
    s_htim3.Init.AutoReloadPreload = TIM_AUTORELOAD_PRELOAD_DISABLE;

    enc.EncoderMode  = TIM_ENCODERMODE_TI12;
    enc.IC1Polarity  = TIM_ICPOLARITY_RISING;
    enc.IC1Selection = TIM_ICSELECTION_DIRECTTI;
    enc.IC1Prescaler = TIM_ICPSC_DIV1;
    enc.IC1Filter    = ENC_INPUT_FILTER;
    enc.IC2Polarity  = TIM_ICPOLARITY_RISING;
    enc.IC2Selection = TIM_ICSELECTION_DIRECTTI;
    enc.IC2Prescaler = TIM_ICPSC_DIV1;
    enc.IC2Filter    = ENC_INPUT_FILTER;
    HAL_TIM_Encoder_Init(&s_htim3, &enc);

    msc.MasterOutputTrigger = TIM_TRGO_RESET;
    msc.MasterSlaveMode     = TIM_MASTERSLAVEMODE_DISABLE;
    HAL_TIMEx_MasterConfigSynchronization(&s_htim3, &msc);
}

/* ADC1：注入组 3 通道（IN10/IN11/IN12），由 TIM1_CC4 硬件触发
 *
 * 触发链：TIM1 计数器经过 CCR4(=ARR×5/8) -> ADC 注入组自动启动
 *        -> 三通道转换完 -> JEOC 中断
 * CPU 完全不参与"等窗口 + 启动转换"，采样时刻由硬件保证落在低边
 * 导通窗口内，因此电流环可以跑在 20 kHz。
 *
 * 上电零点校准阶段 TIM1 还没开始 20 kHz 触发，用 JSWSTART 软件触发。 */

static void adc1_init(void)
{
    GPIO_InitTypeDef gpio = {0};

    __HAL_RCC_ADC1_CLK_ENABLE();
    __HAL_RCC_GPIOC_CLK_ENABLE();

    gpio.Pin  = PIN_CS_U | PIN_CS_V | PIN_CS_W;
    gpio.Mode = GPIO_MODE_ANALOG;
    gpio.Pull = GPIO_NOPULL;
    HAL_GPIO_Init(GPIO_CS_PORT, &gpio);

    /* ADCCLK = PCLK2 / 4 = 84 / 4 = 21 MHz */
    ADC->CCR = (ADC->CCR & ~ADC_CCR_ADCPRE) | ADC_CCR_ADCPRE_0;

    ADC1->CR1 = 0;
    /* 调试：打开 SCAN —— 部分手册提到注入组的多通道扫描也受此位影响 */
    ADC1->CR1 |= ADC_CR1_SCAN;
    ADC1->CR2 = 0;

    /* 采样时间 84 周期 = 4 µs：
     * DRV8316 低边 CSA 的输出阻抗较高，15 周期（0.71 µs）采样不足，
     * 采到的值会随上一通道的残余电荷漂移，表现为 ±300 mA 噪声。
     * 84 周期下三通道共 3 × (84+12) / 21 MHz ≈ 13.7 us，仍远小于 50 us 周期 */
    ADC1->SMPR1 = (1u << 0) | (1u << 3) | (1u << 6);   /* 15 周期 */
    ADC1->SMPR2 = 0;

    /* 规则组：保留单通道（兜底用） */
    ADC1->SQR1 = 0;
    ADC1->SQR2 = 0;
    ADC1->SQR3 = ADC_CH_U;

    /* 注入组：JSQ1=IN10 -> JDR1，JSQ2=IN11 -> JDR2，JSQ3=IN12 -> JDR3 */
    ADC1->JSQR = (2UL << 20)                     /* JL = 2：3 次转换 */
               | ((uint32_t)ADC_CH_W << 10)      /* JSQ3 */
               | ((uint32_t)ADC_CH_V << 5)       /* JSQ2 */
               | ((uint32_t)ADC_CH_U);           /* JSQ1 */

    /* 注入组外部触发：JEXTSEL = 0001 (TIM1_CC4)
     *
     * 极性必须是【下降沿】，不是上升沿：
     * 中心对齐 + PWM1 时 OC4REF 在 CNT=0 和 CNT=ARR(峰值) 上升，
     * 在 CNT=ARR×5/8 下降。峰值处三个低边全关，采到的是开关噪声；
     * 只有 5/8 处低边才全部导通，能反映真实相电流。 */
    ADC1->CR2 &= ~(ADC_CR2_JEXTSEL | ADC_CR2_JEXTEN);
    ADC1->CR2 |= (1UL << ADC_CR2_JEXTSEL_Pos);
#if ADC_USE_HW_TRIGGER
    ADC1->CR2 |=  (2UL << ADC_CR2_JEXTEN_Pos);   /* 10 = 下降沿 */
#else
    ADC1->CR2 &= ~ADC_CR2_JEXTEN;                /* 调试：只用软件触发 */
#endif

    ADC1->CR2 |= ADC_CR2_ADON;
    for (volatile uint32_t k = 0; k < 30000u; k++) { __NOP(); }

    ADC1->CR2 |= (1u << 3);
    for (volatile uint32_t w = 0; (ADC1->CR2 & (1u << 3)) && w < 2000000u; w++) { ; }
    ADC1->CR2 |= (1u << 2);
    for (volatile uint32_t w = 0; (ADC1->CR2 & (1u << 2)) && w < 2000000u; w++) { ; }
}

/* 规则组单通道软件触发读：每次只转 1 个通道，通道之间有指令间隔，
 * 比注入组 3 通道连转稳定性好得多（实测噪声 ±26 mA vs ±300 mA）。 */
static uint16_t adc_read_ch(uint32_t ch)
{
    volatile uint32_t w;

    ADC1->SR = ~ADC_SR_EOC;
    ADC1->SQR3 = ch;
    ADC1->CR2 |= ADC_CR2_SWSTART;

    /* 超时上限 150 次 ≈ 3.5us。
     * 原来 3000 次 ≈ 53~71us，比 20kHz 的整个周期(50us)还长；
     * 三次通道全超时就是 160~213us，ISR 直接崩溃（实测 ADC 掉到 3kHz），
     * 占空比被冻结在上一拍 → 磁场不旋转 → 有电流但不产生转矩。
     * 正常转换只需约 55 个循环，150 有 3 倍余量。 */
    for (w = 0; w < 150u; w++) {
        if (ADC1->SR & ADC_SR_EOC) {
            return (uint16_t)(ADC1->DR & 0x0FFFu);
        }
    }
    s_adc_timeout++;
    return 0xFFFFu;
}

/* 等 TIM1 计数器进入低边导通窗口。
 *
 * 只有零点校准阶段需要：那时用 JSWSTART 软件触发，触发时刻是随机的，
 * 如果落在高边导通区，CSA 输出的是母线电压而非相电流，零点会算错，
 * 结果就是运行电流带上 ±400~500 mA 的恒定偏置。
 *
 * 正式运行时 ADC 由 TIM1_CC4 硬件触发，窗口由硬件保证，不用这段。 */
static void wait_low_side_window(void)
{
    uint32_t guard = 0;

    while (TIM1->CNT > (PWM_ARR / 4u) && guard++ < 20000u) {
        ;
    }
    guard = 0;
    while (TIM1->CNT < (PWM_ARR * 5u / 8u) && guard++ < 20000u) {
        ;
    }
}

/* 软件触发一次注入组转换并轮询结果。
 * 只用于上电零点校准（这时 TIM1 还没有以 20 kHz 触发 ADC）。 */
static int adc1_read_injected(uint16_t out[3])
{
    volatile uint32_t w;

    /* 等进入低边导通窗口再采样。
     * 无论正式运行用哪种触发方式，校准阶段都必须自己等窗口：
     * 否则零点会被母线电压/开关瞬态污染，运行电流上会叠一个固定偏置。 */
    wait_low_side_window();

    /* 每次转换前重写序列长度和通道表：
     * 实测上电后直接读只拿到 JDR1，重写一次才稳定 */
    ADC1->JSQR = (2UL << 20)                     /* JL = 2：3 次转换 */
               | ((uint32_t)ADC_CH_W << 10)      /* JSQ3 */
               | ((uint32_t)ADC_CH_V << 5)       /* JSQ2 */
               | ((uint32_t)ADC_CH_U);           /* JSQ1 */

    ADC1->SR = ~ADC_SR_JEOC;            /* F4：写 0 清标志 */
    ADC1->CR2 |= ADC_CR2_JSWSTART;

    for (w = 0; w < 300000u; w++) {
        if (ADC1->SR & ADC_SR_JEOC) {
            out[0] = (uint16_t)(ADC1->JDR1 & 0x0FFFu);
            out[1] = (uint16_t)(ADC1->JDR2 & 0x0FFFu);
            out[2] = (uint16_t)(ADC1->JDR3 & 0x0FFFu);
            ADC1->SR = ~ADC_SR_JEOC;
            return 0;
        }
    }
    return -1;
}

/* 零点校准完成后打开 JEOC 中断，20 kHz 电流环开始运行。
 *
 * 必须在 cs_calibrate() 之后调用：否则校准期间中断会抢走 JEOC，
 * 轮询就拿不到结果。 */
static void adc1_irq_enable(void)
{
    /* 电流环已挪回 TIM1 更新中断（用规则组软件触发采样），
     * ADC 注入组中断不再使用。绝不能再开 JEOCIE/NVIC：
     * ADC_IRQHandler 已经不存在，进中断就直接跑 Default_Handler。 */
    ADC1->CR1 &= ~ADC_CR1_JEOCIE;
}
static int cs_calibrate(void)
{
    uint32_t acc[3] = {0, 0, 0};
    uint32_t i, k;
    int bad = 0;
    uint16_t raw[3];

    /* 必须和运行时用同一条采样路径（规则组单通道 + 窗口等待），
     * 否则注入组和规则组的转换时序不同，零点会差出上百 mA，
     * 表现为某一路电流带一个恒定偏置（实测 Ic 偏 +1500 mA）。 */
    for (i = 0; i < CS_CAL_SAMPLES; i++) {
        wait_low_side_window();
        raw[0] = adc_read_ch(ADC_CH_U);
        raw[1] = adc_read_ch(ADC_CH_V);
        raw[2] = adc_read_ch(ADC_CH_W);

        if (raw[0] == 0xFFFFu || raw[1] == 0xFFFFu || raw[2] == 0xFFFFu) {
            log_printf("!! cal: ADC timeout (SR=0x%04X)\r\n", (unsigned)ADC1->SR);
            return -1;
        }
        acc[0] += raw[0];
        acc[1] += raw[1];
        acc[2] += raw[2];
    }
    for (k = 0; k < 3u; k++) {
        s_zero[k] = (uint16_t)(acc[k] / CS_CAL_SAMPLES);
        if (s_zero[k] < 1500u || s_zero[k] > 2600u) {
            bad++;
        }
    }
    return bad;
}

static float cs_raw_to_amp(uint16_t raw, int ch)
{
    int32_t d = (int32_t)raw - (int32_t)s_zero[ch];
    return (((float)d * ADC_VREF_V / ADC_MAX_COUNT) / CS_GAIN_V_PER_A);
}

static void encoder_update(float dt)
{
    float dth = s_mech_angle - s_enc_angle_prev;

    s_enc_angle_prev = s_mech_angle;

    /* 位置累加已经搬到 20 kHz 的 ADC_IRQHandler 里（FOC 角度必须 20 kHz 更新），
     * 这里只对 1 kHz 的机械角做差分求速度——
     * 两边都去读 TIM3->CNT 会把编码器计两遍。 */
    {
        float v = dth / dt;
        s_mech_vel += 0.12f * (v - s_mech_vel);
    }
}

/* 只计算并保存占空比，不写硬件。
 * 真正的 CCR 写入放在 TIM1 更新中断（CNT=ARR）里统一做：
 * 在 ADC 中断（CNT≈3/4 ARR）里写 CCR 会让本周期的比较值在
 * 计数中途变化，产生额外的开关沿，电流采样噪声从 ±26 mA 涨到 ±500 mA。 */
static inline void apply_duty(float du, float dv, float dw)
{
    uint32_t a = (uint32_t)(du * (float)PWM_ARR);
    uint32_t b = (uint32_t)(dv * (float)PWM_ARR);
    uint32_t c = (uint32_t)(dw * (float)PWM_ARR);

    if (a > PWM_ARR) a = PWM_ARR;
    if (b > PWM_ARR) b = PWM_ARR;
    if (c > PWM_ARR) c = PWM_ARR;

    s_ccr[0] = (uint16_t)a;
    s_ccr[1] = (uint16_t)b;
    s_ccr[2] = (uint16_t)c;

    /* 与 V1 一致：算完立刻写 CCR。
     * 之前 V2 只存 s_ccr[]、靠 20kHz 中断里的 push_duty() 输出，
     * 一旦中断时序和 FOC 计算错位，输出的电压矢量就会滞后或错相
     * —— 表现为「有大电流但转子不转」（实测 4.3A / 位移 539 mrad）。
     * V1 直接在 FOC 里写 CCR，不存在这个错位。 */
    __HAL_TIM_SET_COMPARE(&s_htim1, TIM_CHANNEL_1, s_ccr[0]);
    __HAL_TIM_SET_COMPARE(&s_htim1, TIM_CHANNEL_2, s_ccr[1]);
    __HAL_TIM_SET_COMPARE(&s_htim1, TIM_CHANNEL_3, s_ccr[2]);
}

/* 把 s_ccr[] 推到硬件，只在 TIM1 更新中断里调用 */
static inline void push_duty(void)
{
    __HAL_TIM_SET_COMPARE(&s_htim1, TIM_CHANNEL_1, s_ccr[0]);
    __HAL_TIM_SET_COMPARE(&s_htim1, TIM_CHANNEL_2, s_ccr[1]);
    __HAL_TIM_SET_COMPARE(&s_htim1, TIM_CHANNEL_3, s_ccr[2]);
}

static void output_zero(void)
{
    apply_duty(0.5f, 0.5f, 0.5f);
}

/* 20 kHz 更新中断：推占空比 + 在低边窗口内软件触发 ADC + 1 kHz 任务通知。
 *
 * 为什么不用 ADC 硬件触发（TIM1_CC4）：
 *   中心对齐下 CC4 的下降沿每个周期出现两次（上行一次、下行一次），
 *   而下行那次注入组 3 通道连续转换（3.86 us ≈ 650 计数）会跨过
 *   CNT=CCR 的开关沿，采到的电压被开关瞬态污染，实测三相电流互不
 *   一致、噪声 ±300~500 mA。这里改成在更新点之后按 CNT 精确等到
 *   低边导通窗口，再用 JSWSTART 触发，采样时序与原工程一致。 */
static void foc_20k_step(void);   /* 20 kHz 电流环，定义在后面 */

void TIM1_UP_TIM10_IRQHandler(void)
{
    /* 编码器电平镜像到 PB1/PB12 */
    {
        uint32_t idr = GPIOC->IDR;
        uint32_t bs  = 0u;

        bs |= (idr & GPIO_PIN_6) ? GPIO_BSRR_BS_1 : GPIO_BSRR_BR_1;
        GPIOB->BSRR = bs;
    }
    if (__HAL_TIM_GET_FLAG(&s_htim1, TIM_FLAG_UPDATE) == RESET) {
        return;
    }
    __HAL_TIM_CLEAR_FLAG(&s_htim1, TIM_FLAG_UPDATE);
    s_isr_count++;

    /* 在更新点（CNT=ARR）统一写 CCR：这是唯一不会在计数中途
     * 改变比较值的时刻，避免产生额外的开关沿污染电流采样 */
    push_duty();

    /* 更新点位于峰值（CNT=ARR），此刻三个高边全开、低边全关，
     * 不能采样。等计数器下行到 ARR×5/8（低边全部导通、且离开关沿
     * 足够远）再启动注入组。
     * ARR=4199、168 MHz：峰值到 5/8 是 1575 计数 ≈ 9.4 us。 */
    {
        uint32_t guard = 0;
        /* 必须留够整串 3 通道的转换时间：3 × (15+12)/21MHz ≈ 3.86 us ≈ 650 计数。
         * 若从 5/8 ARR(2624) 起转，末尾会掉到 1976，跨过 CCR=2099 的开关沿，
         * 最后一个通道采到开关瞬态（实测三相电流互不一致、噪声 ±300 mA）。
         * 改从 5/6 ARR(3499) 起转，结束在 ~2850，整串都落在低边导通区。 */
        /* guard 上限压到 2000：8000 次约 140~190us，是 20kHz 周期(50us)的 3~4 倍，
         * 一旦计数器没按预期下行，会把整个 ISR 拖死、占空比冻结、磁场不转。 */
        while ((TIM1->CNT > (PWM_ARR * 5u / 6u)) && (guard++ < 2000u)) {
            ;
        }
    }
    /* 在低边导通窗口内采样：每相连续读 ADC_OVERSAMPLE 次取平均。
     *
     * 为什么要过采样：本板 DRV8316 的 CSA 有效增益只有约 0.05 V/A，
     * 12 位 ADC 下 1 个计数 = 16 mA，而噪声有 ±16 计数 = ±258 mA —— 
     * 对 0.5 A 额定的电机，信噪比只有 2:1，电流环等于"看不见"电流。
     * 4 次平均能把噪声降到 1/2，信噪比提升到约 4:1。
     * 时间预算：4 × 1.3us × 3 相 = 15.6us，20kHz 周期 50us，够用。 */
    {
        uint16_t sum[3] = { 0u, 0u, 0u };
        uint8_t  n[3]   = { 0u, 0u, 0u };
        uint8_t  k;
        uint16_t v;
        const uint32_t chs[3] = { ADC_CH_U, ADC_CH_V, ADC_CH_W };

        for (k = 0u; k < ADC_OVERSAMPLE; k++) {
            uint8_t i;
            for (i = 0u; i < 3u; i++) {
                v = adc_read_ch(chs[i]);
                if (v != 0xFFFFu) {
                    sum[i] = (uint16_t)(sum[i] + v);
                    n[i]++;
                }
            }
        }

        if (n[0] > 0u && n[1] > 0u && n[2] > 0u) {
            s_raw[0] = (uint16_t)(sum[0] / n[0]);
            s_raw[1] = (uint16_t)(sum[1] / n[1]);
            s_raw[2] = (uint16_t)(sum[2] / n[2]);
        }
    }

    /* FOC 电流环必须在 20 kHz 跑：电流环带宽决定整个串级的稳定性。
     *
     * 曾经把 foc_20k_step() 挪到 1kHz 任务里（"对齐 V1 架构"），结果
     * 电流环带宽掉到 1kHz 的 1/10，位置环变成临界稳定：同样参数
     * 有时能动（P0.3 误差 61 mrad）、有时完全不动。
     * 正确分层：电流环 20kHz，位置/速度外环 1kHz，带宽比 20:1。 */
    foc_20k_step();

    if ((s_isr_count % ISR_DIV_1KHZ) == 0u) {
        s_tick_1khz = 1u;
        /* 唤醒 FOC 任务（任务通知，比 vTaskDelayUntil 抖动小得多） */
        if (s_foc_task != NULL) {
            BaseType_t hpw = pdFALSE;
            vTaskNotifyGiveFromISR(s_foc_task, &hpw);
            portYIELD_FROM_ISR(hpw);
        }
    }
}

/* ------------------------------------------------------------------ */
/* ADC 注入组中断：20 kHz 电流环（执行层）                             */
/*                                                                    */
/* 触发链：TIM1 计数器经过 CCR4(=ARR×5/8) -> ADC 注入组自动启动        */
/*        -> 三通道转换完 -> JEOC 中断                                 */
/*                                                                    */
/* 职责：编码器 -> 电流采样 -> Clarke/Park -> 电流环 PI ->             */
/*       反 Park -> SVPWM -> 更新 CCR                                 */
/*                                                                    */
/* 决策（状态机迁移、外环、保护判断、打印）全部留在 1 kHz 任务，       */
/* 这里只按 s_state 执行，避免在 20 kHz 中断里做耗时的事。             */
/* ------------------------------------------------------------------ */
static void foc_20k_step(void)
{
    foc_ab_t ab, vab;
    foc_dq_t dq, vdq;
    float    s_th, c_th;
    float    duty[3];

    s_adc_count++;

    /* ---- 1. 电流：s_raw 已由 TIM1 更新中断在低边窗口内采好 ---- */
    {
        uint16_t r1 = s_raw[1];
        uint16_t r2 = s_raw[2];

#if USE_TWO_SHUNT
        /* 两相重构：CS1 不可信，Ib+Ic 反推 Ia */
        s_ib = cs_raw_to_amp(r1, 1);
        s_ic = cs_raw_to_amp(r2, 2);
        s_ia = -(s_ib + s_ic);
#else
        s_ia = cs_raw_to_amp(s_raw[0], 0);
        s_ib = cs_raw_to_amp(r1, 1);
        s_ic = cs_raw_to_amp(r2, 2);
#endif
    }

    /* ---- 2. 编码器（20 kHz 更新，FOC 角度必须跟得上 20 kHz）---- */
    {
        int16_t now = (int16_t)TIM3->CNT;
        int16_t d   = (int16_t)(now - s_enc_last);
        s_enc_last  = now;
        s_enc_total += d;
        s_mech_angle += (float)d * ENC_ANGLE_PER_COUNT * (float)ENC_DIR_SIGN;
    }

    /* ---- 2.5 相电流一阶低通 ---- */
#if I_FILT_ENABLE
    s_ia_f += I_FILT_ALPHA * (s_ia - s_ia_f);
    s_ib_f += I_FILT_ALPHA * (s_ib - s_ib_f);
    s_ic_f += I_FILT_ALPHA * (s_ic - s_ic_f);
    s_ia = s_ia_f;
    s_ib = s_ib_f;
    s_ic = s_ic_f;
#endif

    /* ---- 3. 电角度 ---- */
    s_theta_e = foc_wrap_2pi(s_mech_angle * (float)MOTOR_POLE_PAIRS - s_elec_offset);

    /* ---- 4. Clarke / Park ---- */
    foc_clarke(s_ia, s_ib, s_ic, &ab);
    foc_sincos(s_theta_e, &s_th, &c_th);
    foc_park_sc(&ab, s_th, c_th, &dq);
    s_id = dq.d;
    s_iq = dq.q;

    /* ---- 5. 过流保护：连续超限才跳闸
     * 单次 ADC 可能采到开关毛刺（500 mA 时能采到 >2 A 的尖峰），
     * 所以要求连续 5 次超限（20 kHz 下只有 250 us） */
    /* 过流保护：连续 20 次（=1ms）超限才跳。
     * 用 5 次（250us）时，电流环在阶跃瞬态的正常超调就会误触发 FAULT，
     * 表现为一进位置模式就跳闸、电机只动几 mrad。 */
    if (fabsf(s_iq) > LIMIT_I_MAX) {
        if (s_oc_cnt < 20u) {
            s_oc_cnt++;
        }
    } else if (s_oc_cnt > 0u) {
        s_oc_cnt--;
    }
    if (s_oc_cnt >= 20u) {
        s_state  = ST_FAULT;
        s_oc_cnt = 0u;
        s_fault_msg = 1u;               /* 打印交给 1 kHz 任务 */
        en_set(0);                      /* 故障立即切断输出 */
        output_zero();
        foc_ctrl_reset_integrators(&s_ctrl);
        return;
    }

    /* ---- 6. 按状态生成 dq 电压 ---- */
    switch (s_state) {

    case ST_ALIGN:
    {
        /* 对齐：用【慢速旋转】的 q 轴矢量，而不是静止矢量。
         *
         * 静止矢量的致命问题：某相占空比会固定在很低或很高，
         * 该相低边导通时间不足 -> DRV8316 自举电容充不满 ->
         * 高边驱动衰减 -> 电流上不去 -> 力矩不够 -> 转子根本不动
         * （实测 3V 只动 6 mrad，4.5V 只动 1 mrad）。
         *
         * 旋转矢量让三相轮流获得充电机会，自举电容持续工作，
         * 转子会跟着磁场一起转，最后停在已知的电角度上。 */
        s_theta_ol += (2.0f * FOC_2PI * s_ol_freq) * DT_CURRENT;
        s_theta_ol  = foc_wrap_2pi(s_theta_ol);
        s_theta_e   = s_theta_ol;
        vdq.d = 0.0f;
        vdq.q = s_ol_v;
        break;
    }

    case ST_OPENLOOP:
        /* 开环：角度由本 ISR 自己累积（频率由 1 kHz 任务给），
         * 速度足够细，不会像 1 kHz 那样一顿一顿 */
        s_theta_ol += (2.0f * FOC_2PI * s_ol_freq) * DT_CURRENT;
        s_theta_ol  = foc_wrap_2pi(s_theta_ol);
        s_theta_e   = s_theta_ol;
        vdq.d = 0.0f;
        vdq.q = s_ol_v;
        break;

    case ST_IDENT:
        /* 对齐子步（step 0）强制电角度 0 把转子吸住；
         * 之后必须用编码器算出的真实电角度，否则转子随电压微动时
         * Park 变换会算错角度，d 轴电流跑到 q 轴，Rs 会算出负值。 */
        if (s_id_step == 0u) {
            s_theta_e = 0.0f;
        }
        vdq.d = s_ident_vd;
        vdq.q = 0.0f;
        break;

    case ST_CALIB:
        /* 校准：直接施加 d 轴电压（和 ST_IDENT 一样），不经过电流环 */
        vdq.d = s_ident_vd;
        vdq.q = 0.0f;
        break;

    case ST_TORQUE:
    case ST_VELOCITY:
    case ST_POSITION:
        /* 20 kHz 电流环：用本次刚采到的 id/iq 做反馈 */
        s_ctrl.id_meas = s_id;
        s_ctrl.iq_meas = s_iq;
        foc_ctrl_current_loop(&s_ctrl, DT_CURRENT);
        vdq.d = s_ctrl.vd;
        vdq.q = s_ctrl.vq;

        /* 自举维持抖动：让电角度高频小幅摆动，占空比持续变化，
         * 保证 DRV8316 的自举电容一直有充电机会（详见 DITHER_AMP_RAD 的说明） */
        s_dither_phase += (2.0f * FOC_2PI * DITHER_FREQ_HZ) * DT_CURRENT;
        if (s_dither_phase > FOC_2PI) {
            s_dither_phase -= FOC_2PI;
        }
        s_theta_e = foc_wrap_2pi(s_theta_e + DITHER_AMP_RAD * sinf(s_dither_phase));
        break;

    case ST_IDLE:
    case ST_FAULT:
    default:
        vdq.d = 0.0f;
        vdq.q = 0.0f;
        break;
    }

    /* ---- 6.5 电感辨识捕捉：阶跃后第 1 个周期记录电流 ---- */
    if (s_ld_arm) {
        s_ld_arm = 0u;
        s_ld_cnt = 0u;
        s_ld_i0  = s_id;
    } else if (s_ld_cnt < 2u) {
        s_ld_cnt++;
        if (s_ld_cnt == 1u) {
            s_ld_i1 = s_id;     /* 阶跃后 50 us */
        }
    }

    /* ---- 7. 反 Park + SVPWM + 更新占空比 ---- */
    /* 状态机可能改过电角度，必须在这里重算 sincos，否则矢量转错角度 */
    foc_sincos(s_theta_e, &s_th, &c_th);
    foc_inv_park_sc(&vdq, s_th, c_th, &vab);
    foc_svpwm(vab.alpha, vab.beta, MOTOR_V_RATED, duty);
    apply_duty(duty[0], duty[1], duty[2]);
}

/* 1 kHz 决策层：状态机迁移、外环结果下发、开环频率/电压调度、故障打印。
 *
 * 电流环、Clarke/Park、SVPWM、编码器采样都已经搬进 20 kHz 的
 * ADC_IRQHandler（执行层），这里只决定"下一步该干什么"：
 *   · 对齐/开环：直接在 ISR 里按 s_align_vd / s_ol_freq / s_ol_v 执行
 *   · 力矩/速度/位置：把 s_ctrl.target_id / target_iq 交给 20 kHz 电流环
 */
/* 前向声明：校准结束时要把位置存进 Flash */
static uint8_t foc_save_position(void);

/* ==================== 电角度自校准 ====================
 * 问题：每次对齐算出的 s_elec_offset 都不一样（0 / 3130 / 5112 / 6039 / 6100），
 *       偏置对了位置环误差 0.3%，偏了就直接跑飞。
 * 原因：对齐用的 d 轴磁场不足以把转子稳定吸到同一个电角度位置。
 *
 * 做法：扫描 8 个候选偏置（每 45° 电角度），
 *       每个偏置下让位置环走固定一小段，记录跟踪误差，
 *       误差最小的那个偏置就是正确值，最后存进 Flash。
 * ======================================================= */
#define CAL_STEPS        8u
#define CAL_STEP_MS      700u      /* 每个偏置的评估时间 */
#define CAL_STEP_RAD     0.30f     /* 每次走的距离 [rad] */

static void calib_step_1khz(void)
{
    /* 电角度自校准：重复对齐 7 次取中位数。
     *
     * 之前试过"扫描 8 个偏置各走一段位置"的方案，失败原因：
     * 偏置错的时候电机会跑飞几万 mrad，污染后续每一步的测量，
     * 误差单调增大（1657 -> 82666 -> 184678 ...），根本没法比较。
     *
     * 现在改成最稳的做法：对齐本身是对的（3V/1.5s，950mA），
     * 只是每次落点有随机偏差。多次采样取中位数即可把偏差压下去。
     */
    #define CAL_ROUNDS   7u
    #define CAL_ALIGN_MS 1600u

    static float samples[CAL_ROUNDS];
    static uint8_t n_sample;

    if (s_cal_ms < 0xFFFFu) {
        s_cal_ms++;
    }

    if (s_cal_step == 0u) {
        /* 开始：第一轮对齐 */
        n_sample       = 0u;
        s_cal_best_err = 1e9f;
        s_ident_vd     = ALIGN_VOLTAGE;   /* 用辨识的 d 轴电压通道施加对齐磁场 */
        s_cal_step     = 1u;
        s_cal_ms       = 0u;
        log_printf("CAL: %u align rounds...\r\n", (unsigned)CAL_ROUNDS);
        return;
    }

    if (s_cal_step == 1u) {
        /* 对齐中：等磁场把转子吸稳 */
        if (s_cal_ms >= CAL_ALIGN_MS) {
            float off = foc_wrap_2pi(s_mech_angle * (float)MOTOR_POLE_PAIRS);
            if (n_sample < CAL_ROUNDS) {
                samples[n_sample++] = off;
            }
            log_printf("  round %u: off=%d mrad\r\n",
                       (unsigned)n_sample, (int)(off * 1000.0f));

            if (n_sample >= CAL_ROUNDS) {
                s_cal_step = 2u;      /* 采满了，进入统计 */
            } else {
                s_cal_step = 3u;      /* 松一下磁场再吸一次 */
            }
            s_cal_ms = 0u;
        }
        return;
    }

    if (s_cal_step == 3u) {
        /* 撤掉磁场，让转子松开，准备下一轮 */
        s_ident_vd = 0.0f;
        if (s_cal_ms >= 250u) {
            s_ident_vd = ALIGN_VOLTAGE;
            s_cal_step = 1u;
            s_cal_ms   = 0u;
        }
        return;
    }

    if (s_cal_step == 2u) {
        /* 取中位数（简单插入排序 7 个元素） */
        float best;
        uint8_t a, b;
        for (a = 1u; a < CAL_ROUNDS; a++) {
            float key = samples[a];
            b = a;
            while (b > 0u && samples[b - 1u] > key) {
                samples[b] = samples[b - 1u];
                b--;
            }
            samples[b] = key;
        }
        best = samples[CAL_ROUNDS / 2u];

        s_ident_vd    = 0.0f;
        s_elec_offset = best;
        log_printf("CAL DONE: offset=%d mrad (median of %u)\r\n",
                   (int)(best * 1000.0f), (unsigned)CAL_ROUNDS);
        (void)foc_save_position();
        s_state    = ST_IDLE;
        s_cal_step = 0u;
        return;
    }
}

static void ident_step_1khz(void)
{
    s_id_ms++;

    switch (s_id_step) {

    case 0:     /* 对齐：把转子吸到电角度 0，并记录编码器偏置 */
        s_ident_vd = 1.0f;
        if (s_id_ms >= 1500u) {
            s_mech_at_align = s_mech_angle;
            s_elec_offset   = foc_wrap_2pi(s_mech_at_align * (float)MOTOR_POLE_PAIRS);
            s_id_step = 1;
            s_id_ms   = 0;
            s_id_acc  = 0.0f;
            s_id_n    = 0u;
        }
        break;

    case 1:     /* Rs：单点法，V=0.5V 稳定后平均 500 点
                 *
                 * 原来的两点法（0.5V + 1.0V）实测失效：
                 *   0.5V -> 154mA（3.25Ω，正确）
                 *   1.0V -> 150mA（电流不涨，算出 Rs=0）
                 * 原因是电流加大后转子被 d 轴磁场吸动，采样过程中电角度
                 * 变化，d 轴电流跑到 q 轴，d 轴读数不再随电压增长。
                 *
                 * 零点偏置在上电 cs_calibrate() 时已经标定过，
                 * 所以不需要两点法消偏置，单点即可：R = V / |Id| */
        s_ident_vd = IDENT_V_RS;
        if (s_id_ms >= 300u) {
            s_id_acc += s_id;
            s_id_n++;
            if (s_id_n >= 500u) {
                float i1 = s_id_acc / (float)s_id_n;
                s_id_i1 = i1;
                s_id_v1 = IDENT_V_RS;
                s_id_n_saved = 500u;
                if (fabsf(i1) > 0.020f) {
                    s_id_rs = fabsf(IDENT_V_RS / i1);
                } else {
                    s_id_rs = 0.0f;
                }
                s_id_i2 = 0.0f;
                s_id_step = 3;
                s_id_ms   = 0;
            }
        }
        break;

    case 2:
        /* 两点法已弃用，直接跳过 */
        s_id_step = 3;
        break;

    case 3:     /* 收尾：打印结果 */
        s_ident_vd = 0.0f;
        s_state    = ST_IDLE;
        en_set(0);

        log_printf("----------------------------------------------\r\n");
        log_printf("MOTOR PARAMETERS (d-axis DC, single-point)\r\n");
        log_printf("  V=%dmV  I=%dmA  (%d samples)\r\n",
                   (int)(s_id_v1 * 1000.0f), (int)(s_id_i1 * 1000.0f),
                   (int)s_id_n_saved);
        log_printf("  Rs = %d mOhm\r\n", (int)(s_id_rs * 1000.0f));
        log_printf("----------------------------------------------\r\n");
        s_id_step = 4;
        break;

    default:
        break;
    }
}

/* 1 kHz 决策层：状态机迁移、开环频率/电压调度、故障打印。
 *
 * 电流环、Clarke/Park、SVPWM 在 20 kHz 的 foc_20k_step() 里，
 * 这里只决定"下一步该干什么"。 */
static void foc_step_1khz(float dt)
{
    (void)dt;

    /* 过流故障打印（ISR 里不做 printf） */
    if (s_fault_msg) {
        s_fault_msg = 0u;
        s_fault_ticks = 0u;
        log_printf("FAULT: over current %d mA\r\n", (int)(s_iq * 1000.0f));
    }

    /* FAULT 自动恢复：持续 2 秒后回到 IDLE，避免永久锁死。
     * 过流保护原本一旦触发就锁存，而开环/阶跃的正常尖峰也会触发它，
     * 结果后面所有命令都被 FAULT 互锁挡掉。 */
    if (s_state == ST_FAULT) {
        if (s_fault_ticks < 2000u) {
            s_fault_ticks++;
        } else {
            s_fault_ticks = 0u;
            s_oc_cnt = 0u;
            s_state  = ST_IDLE;
            log_printf("FAULT auto-recovered\r\n");
        }
    }

    switch (s_state) {

    case ST_ALIGN:
    {
        float moved;

        s_align_cnt++;

        /* 对齐分两阶段：
         *
         * 阶段 1（前 2/3）：从 0.5Hz 斜坡升到 ALIGN_FREQ，让转子被磁场带起来
         * 阶段 2（后 1/3）：降到 ALIGN_SLOW_FREQ，让转子【跟上】磁场的相位
         *
         * 为什么必须有阶段 2：
         *   转子跟着旋转磁场时是有相位滞后的（负载角 delta）。
         *   3Hz 时滞后可达几十度电角度；如果在这个瞬间算 offset，
         *   offset 就带上这个滞后误差 -> 位置环变成正反馈 -> 跑飞十几圈
         *   （实测 offset=466 时 P0.1 跑到 189268 mrad = 30 圈）。
         *   最后 1 秒把频率降到 0.3Hz，滞后缩小 10 倍，offset 才准。
         *
         * 注意：频率必须从 OL_F_START(0.5Hz) 起，不能从 0 起 ——
         * 从 0 开始时矢量静止，自举电容立刻失效，转子根本起不来。 */
        {
            uint32_t total = ALIGN_TIME_ISR / ISR_DIV_1KHZ;      /* 总时长 (tick) */
            uint32_t rot   = (total * 2u) / 3u;                  /* 阶段 1 结束点 */
            s_ol_v = ALIGN_VOLTAGE;

            if (s_align_cnt < rot) {
                float t_sec = (float)s_align_cnt * 0.001f;
                float dur   = (float)rot * 0.001f;
                s_ol_freq = OL_F_START + (ALIGN_FREQ - OL_F_START) * (t_sec / dur);
            } else {
                s_ol_freq = ALIGN_SLOW_FREQ;
            }
        }

        if (s_align_cnt < (ALIGN_TIME_ISR / ISR_DIV_1KHZ)) {
            break;
        }

        /* 判断转子是否跟上了旋转磁场 */
        {
            float moved = fabsf(s_mech_angle - s_align_mech0);

            if (moved < 0.060f) {
                /* 没跟上：升压重试 */
                if (s_align_retry < 2u) {
                    s_align_retry++;
                    s_align_vd *= 1.6f;
                    if (s_align_vd > 6.0f) { s_align_vd = 6.0f; }
                    s_align_cnt   = 0u;
                    s_ol_freq     = 0.0f;
                    s_theta_ol    = 0.0f;
                    s_align_mech0 = s_mech_angle;
                    log_printf("ALIGN retry %u: moved only %d mrad, Vq=%d mV\r\n",
                               (unsigned)s_align_retry, (int)(moved * 1000.0f),
                               (int)(s_ol_v * 1000.0f));
                } else {
                    log_printf("ALIGN FAILED: rotor did not follow\r\n");
                    s_state = ST_IDLE;
                }
                break;
            }

            /* 成功：offset 让当前机械位置对应最终的 s_theta_ol
             *
             * ⚠️ 必须减 90 度电角度（pi/2）：
             *   对齐施加的是 q 轴电压（vd=0, vq=V），反 Park 后
             *   实际磁场方向 = theta_e + 90 度，转子 d 轴会停在那个方向。
             *   而闭环里 theta_e 的语义是【转子 d 轴角度】，
             *   所以 offset 必须把这段 90 度扣掉，否则 theta_e 恒定滞后 90 度
             *   -> 电流加在 d 轴 -> 不产生力矩或正反馈
             *   -> 位置环跑飞十几圈（实测 P0.1 跑到 -70455 mrad）。
             *   V1 用 vd 施加（磁场 = theta_e），所以不需要这个修正。 */
            s_mech_at_align = s_mech_angle;
            s_elec_offset   = foc_wrap_2pi(s_mech_at_align * (float)MOTOR_POLE_PAIRS
                                           - s_theta_ol
                                           - (FOC_2PI * 0.25f));
            s_align_retry   = 0u;
            s_ol_freq       = 0.0f;
            s_state         = ST_IDLE;
            log_printf("STATE: STOP  (align-done, offset=%d mrad, moved %d mrad)\r\n",
                       (int)(s_elec_offset * 1000.0f), (int)(moved * 1000.0f));
        }
        break;
    }


    case ST_OPENLOOP:
    {
        float fr;

        if (s_ol_cnt < (OL_RAMP_ISR / ISR_DIV_1KHZ)) {
            fr = OL_F_START + (OL_F_TARGET - OL_F_START) *
                 ((float)s_ol_cnt / (float)(OL_RAMP_ISR / ISR_DIV_1KHZ));
        } else {
            fr = OL_F_TARGET;
        }
        s_ol_cnt++;
        s_ol_freq = fr;

        /* 超时保护：开环没人看管就是堵转发热源，到点自动停 */
        if (s_ol_cnt >= OL_TIMEOUT_MS) {
            s_state   = ST_IDLE;
            s_ol_freq = 0.0f;
            s_ol_v    = 0.0f;
            en_set(0);
            foc_ctrl_reset_integrators(&s_ctrl);
            log_printf("STATE: STOP  (openloop timeout)\r\n");
            break;
        }

        /* 与 V1 一致：开环直接施加 OL_VOLTAGE，不做限流回退。
         * V1 就是这么做的，实测能转；V2 加的回退会在电流偏大时压低电压，
         * 反而让力矩不足。保护交给 20kHz 的过流检测（LIMIT_I_MAX）。 */
        s_ol_v = OL_VOLTAGE;
        break;
    }

    case ST_IDENT:
        ident_step_1khz();
        break;

    case ST_CALIB:
        calib_step_1khz();
        break;

    case ST_TORQUE:
    case ST_VELOCITY:
    case ST_POSITION:
        /* 电流环在 20 kHz 中断里跑；外环由 FocApp_Loop 按状态调用
         * foc_ctrl_outer_loops()，结果写进 s_ctrl.target_iq */
        break;

    case ST_IDLE:
    case ST_FAULT:
    default:
        break;
    }
}

static const char *s_idle_src = "?";

static void enter_idle(void)
{
    en_set(0);   /* 停机立即切断驱动器输出 */
    s_state = ST_IDLE;
    output_zero();
    foc_ctrl_reset_integrators(&s_ctrl);
    log_printf("STATE: STOP  (src=%s)\r\n", s_idle_src);
    s_idle_src = "?";
}

/* 带来源标记的版本，用于定位"进位置模式后立刻被切回 STOP"的问题 */
static void enter_idle_from(const char *src)
{
    s_idle_src = src;
    enter_idle();
}

/* 运动命令前先清掉残留的 FAULT：
 * 过流保护原来是一旦触发就永久锁存，只能手动发 S。
 * 实测开环/位置阶跃时的正常电流尖峰也会触发它，
 * 结果所有后续命令都被 FAULT 互锁拒绝，表现为"电机完全不动"。 */
static void clear_fault_if_any(void)
{
    if (s_state == ST_FAULT) {
        s_oc_cnt     = 0u;
        s_fault_msg  = 0u;
        s_state      = ST_IDLE;
        log_printf("FAULT cleared (auto)\r\n");
    }
}

static void enter_calib(void)
{
    clear_fault_if_any();
    s_ctrl.i_limit     = LIMIT_I_POS;
    s_ctrl.speed_limit = LIMIT_SPEED_RAD_S;
    s_ctrl.target_pos  = s_mech_angle;
    foc_ctrl_set_mode(&s_ctrl, FOC_MODE_POSITION);
    foc_ctrl_reset_integrators(&s_ctrl);
    s_cal_step = 0u;
    s_cal_ms   = 0u;
    s_state    = ST_CALIB;
    log_printf("STATE: CALIB (electrical angle auto-scan)\r\n");
}

static void enter_align(void)
{
    clear_fault_if_any();
    en_set(1);   /* 收到运动命令，才允许驱动器出力 */
    s_align_cnt   = 0;
    s_align_vd    = ALIGN_VOLTAGE;
    s_align_mech0 = s_mech_angle;      /* 记录起始位置，用于判断是否吸动 */
    s_align_retry = 0u;
    s_align_freq  = 0.0f;
    s_theta_ol    = 0.0f;
    s_ol_v        = ALIGN_VOLTAGE;
    s_ol_freq     = 0.0f;
    s_ol_cnt      = 0u;
    s_state       = ST_ALIGN;
    log_printf("STATE: ALIGN  Vd=%d mV for 1 s\r\n", (int)(ALIGN_VOLTAGE*1000.0f));
}

static void enter_openloop(void)
{
    clear_fault_if_any();
    en_set(1);   /* 收到运动命令，才允许驱动器出力 */
    s_ol_cnt    = 0;
    s_ol_v      = OL_VOLTAGE;
    s_theta_ol  = 0.0f;
    s_state     = ST_OPENLOOP;
    log_printf("STATE: OPENLOOP  f %u->%u Hz  Vq=%u V\r\n",
               (unsigned)OL_F_START, (unsigned)OL_F_TARGET, (unsigned)OL_VOLTAGE);
}

static void enter_torque(float iq)
{
    clear_fault_if_any();
    en_set(1);   /* 收到运动命令，才允许驱动器出力 */
    s_ctrl.i_limit = LIMIT_I_POS;
    s_ctrl.target_iq = foc_clampf(iq, -s_ctrl.i_limit, s_ctrl.i_limit);
    foc_ctrl_set_mode(&s_ctrl, FOC_MODE_TORQUE);
    s_state = ST_TORQUE;
    log_printf("STATE: TORQUE  target Iq=%d mA\r\n", (int)(s_ctrl.target_iq * 1000.0f));
}

static void enter_velocity(float vel)
{
    clear_fault_if_any();
    en_set(1);   /* 收到运动命令，才允许驱动器出力 */
    s_ctrl.i_limit = LIMIT_I_POS;
    s_ctrl.speed_limit = LIMIT_SPEED_RAD_S;
    s_ctrl.target_vel = foc_clampf(vel, -s_ctrl.speed_limit, s_ctrl.speed_limit);
    foc_ctrl_set_mode(&s_ctrl, FOC_MODE_VELOCITY);
    s_state = ST_VELOCITY;
    log_printf("STATE: SPEED  target %d.%02d rad/s\r\n",
               (int)s_ctrl.target_vel,
               (int)((s_ctrl.target_vel - (float)(int)s_ctrl.target_vel) * 100.0f));
}

/* ==================== 多圈位置掉电保存 ====================
 * MT6701 是单圈绝对值编码器，多圈靠软件累加 s_mech_angle，
 * 掉电后必须恢复，否则伺服的多圈坐标会丢。
 *
 * ⚠️ 不能用 BootParam.reserved[]：
 *    App 和 Bootloader 共用 Sector 2/3 的参数区，Bootloader 每次启动
 *    写 boot_count 时会整扇区擦除再写回，把 App 存的数据冲掉
 *    （实测：W 命令返回成功，复位后 reserved[0]/[1] 都变回 0）。
 *
 * ✅ 改用 Sector 5（0x08020000，128KB）单独存：
 *    Flash 布局是 APP_A 占 Sector 4-5（192KB），但实际固件只有约 48KB，
 *    只用到 Sector 4 的前半部分，Sector 5 完全空闲，且 Bootloader
 *    不会碰它。固件升级时 APP_A 区会被整体重写，位置随之失效——可接受。
 *
 * 记录格式（共 16 字节）：
 *    +0  magic  0x504F5331 ("POS1")
 *    +4  pos    float（弧度）
 *    +8  crc32  前 8 字节的校验
 *    +12 保留
 * ============================================================ */
#define POS_FLASH_ADDR   0x08020000UL
#define POS_SAVE_MAGIC   0x504F5331UL

static uint8_t foc_save_position(void)
{
    uint8_t  buf[16];
    uint32_t crc;
    union { float f; uint32_t u; } cv;

    cv.f = s_mech_angle;

    buf[0]  = (uint8_t)(POS_SAVE_MAGIC & 0xFF);
    buf[1]  = (uint8_t)((POS_SAVE_MAGIC >> 8) & 0xFF);
    buf[2]  = (uint8_t)((POS_SAVE_MAGIC >> 16) & 0xFF);
    buf[3]  = (uint8_t)((POS_SAVE_MAGIC >> 24) & 0xFF);
    buf[4]  = (uint8_t)(cv.u & 0xFF);
    buf[5]  = (uint8_t)((cv.u >> 8) & 0xFF);
    buf[6]  = (uint8_t)((cv.u >> 16) & 0xFF);
    buf[7]  = (uint8_t)((cv.u >> 24) & 0xFF);

    crc = flash_if_crc32((uint32_t)(uintptr_t)buf, 8U);
    buf[8]  = (uint8_t)(crc & 0xFF);
    buf[9]  = (uint8_t)((crc >> 8) & 0xFF);
    buf[10] = (uint8_t)((crc >> 16) & 0xFF);
    buf[11] = (uint8_t)((crc >> 24) & 0xFF);
    buf[12] = buf[13] = buf[14] = buf[15] = 0xFFu;

    if (flash_if_erase(POS_FLASH_ADDR, 128UL * 1024UL) != 0U) {
        return 1U;
    }
    if (flash_if_write(POS_FLASH_ADDR, buf, 16U) != 0U) {
        return 2U;
    }
    return 0U;
}

static void foc_load_position(void)
{
    const uint8_t *p = (const uint8_t *)POS_FLASH_ADDR;
    uint32_t magic, crc_rx, crc_calc;
    union { float f; uint32_t u; } cv;

    magic = (uint32_t)p[0] | ((uint32_t)p[1] << 8) |
            ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
    if (magic != POS_SAVE_MAGIC) {
        return;
    }

    cv.u = (uint32_t)p[4] | ((uint32_t)p[5] << 8) |
           ((uint32_t)p[6] << 16) | ((uint32_t)p[7] << 24);

    crc_rx = (uint32_t)p[8] | ((uint32_t)p[9] << 8) |
             ((uint32_t)p[10] << 16) | ((uint32_t)p[11] << 24);
    crc_calc = flash_if_crc32(POS_FLASH_ADDR, 8U);
    if (crc_rx != crc_calc) {
        return;
    }

    if (cv.f > -628.3f && cv.f < 628.3f) {      /* ±100 圈合理性检查 */
        s_mech_angle = cv.f;
        log_printf("POS restored: %d mrad\r\n", (int)(s_mech_angle * 1000.0f));
    }
}
static void enter_position(float pos)
{
    clear_fault_if_any();
    en_set(1);   /* 收到运动命令，才允许驱动器出力 */
    s_ctrl.i_limit = LIMIT_I_POS;
    s_ctrl.speed_limit = LIMIT_SPEED_RAD_S;
    s_dither_phase = 0.0f;
    s_ctrl.target_pos = pos;
    foc_ctrl_set_mode(&s_ctrl, FOC_MODE_POSITION);
    s_state = ST_POSITION;
    log_printf("STATE: POSITION  target %d mrad\r\n", (int)(pos * 1000.0f));
}

/* ------------------------------------------------------------------ */
/* 电机参数辨识                                                        */
/*                                                                    */
/* Rs：d 轴两点直流注入。用两点法而不是单点 V/I，是为了扣掉           */
/*     驱动器死区、CSA 零漂带来的固定电压/电流偏差。                  */
/* Ld：在 Rs 已知的前提下做电压阶跃。短时间（2 ms）内电阻压降只占      */
/*     一小部分，用 (ΔV - Rs·ΔI)·Δt/ΔI 反推。                          */
/*                                                                    */
/* 全程分步推进、每步只处理 1 ms，不在任务里阻塞，                    */
/* 否则喂狗会断、IWDG 会把板子复位。                                  */
/* ------------------------------------------------------------------ */
static void ident_begin(void)
{
    en_set(1);
    s_id_step  = 0;
    s_id_ms    = 0;
    s_id_v1    = 0.0f;
    s_id_i1    = 0.0f;
    s_id_rs    = 0.0f;
    s_id_ld    = 0.0f;
    s_ident_vd = 0.0f;
    foc_ctrl_reset_integrators(&s_ctrl);
    s_state    = ST_IDENT;
    log_printf("STATE: IDENT  identifying Rs / Ld (about 3 s, motor may get warm)\r\n");
}



static int s_rx_len;
static char s_rxbuf[32];

static void handle_command(const char *cmd)
{

    /* FAULT 互锁：零点校准失败时电流反馈无意义，拒绝所有运动命令 */
    if (s_state == ST_FAULT) {
        char cc = cmd[0];
        if (cc != 'h' && cc != 'H' && cc != 'q' && cc != 'Q' && cc != 's' && cc != 'S') {
            log_printf("ERR: FAULT - check the 12V supply to the driver board, then power cycle\r\n");
            return;
        }
    }
    char c = cmd[0];
    float v = (float)atof(&cmd[1]);

    switch (c) {
    case 'a': case 'A': enter_align();    break;
    case 'i': case 'I': ident_begin();    break;
    case 'o': case 'O': enter_openloop(); break;
    case 's': case 'S': enter_idle_from("cmd-S");  break;
    case 't': case 'T': enter_torque(v);  break;
    case 'v': case 'V': enter_velocity(v);break;
    case 'p': case 'P': enter_position(v);break;
    case 'r': case 'R':
    {
        /* R<圈>：相对当前位置移动，钳位 ±50 圈 */
        float turns = (float)atof(&cmd[1]);

        if (turns > 50.0f)  { turns = 50.0f;  }
        if (turns < -50.0f) { turns = -50.0f; }
        enter_position(s_mech_angle + turns * FOC_2PI);
        break;
    }
    case 'g': case 'G':
    {
        /* G<kp_milli>,<ki_milli>，如 G1500,100 */
        int ai = atoi(&cmd[1]);
        const char *cm = strchr(&cmd[1], ',');
        int bi = cm ? atoi(cm + 1) : 0;
        if (ai > 0) {
            s_ctrl.pi_pos.kp = (float)ai / 1000.0f;
            s_ctrl.pi_pos.ki = (float)bi / 1000.0f;
            log_printf("POS PI  kp=%d ki=%d (milli)\r\n", ai, bi);
        } else {
            log_printf("ERR: use G<kp_milli>,<ki_milli>\r\n");
        }
        break;
    }
    case 'k': case 'K':
    {
        int ai = atoi(&cmd[1]);
        const char *cm = strchr(&cmd[1], ',');
        int bi = cm ? atoi(cm + 1) : 0;
        if (ai > 0) {
            s_ctrl.pi_vel.kp = (float)ai / 1000.0f;
            s_ctrl.pi_vel.ki = (float)bi / 1000.0f;
            log_printf("VEL PI  kp=%d ki=%d (milli)\r\n", ai, bi);
        } else {
            log_printf("ERR: use K<kp_milli>,<ki_milli>\r\n");
        }
        break;
    }
    case 'f': case 'F':
    {
        /* F<ms>：遥测周期，10~2000 ms */
        int ms = atoi(&cmd[1]);
        if (ms < 10)   { ms = 10;   }
        if (ms > 2000) { ms = 2000; }
        s_telemetry_ms = (uint32_t)ms;
        log_printf("OK   telemetry %d ms\r\n", ms);
        break;
    }
    case 'x': case 'X':
        /* X：电角度自校准，自动扫描最佳偏置并保存 */
        enter_calib();
        break;

    case 'n': case 'N':
        /* N：把当前位置清零（同时清掉 Flash 里的多圈记录）并回到 IDLE。
         * 注意：P 命令是【绝对位置】，如果上电恢复了多圈位置（比如 12481），
         * 直接发 P0.1 会让电机倒退两圈，看起来像"跑飞"。测试前先发 N。 */
        s_mech_angle  = 0.0f;
        s_mech_vel    = 0.0f;
        s_elec_offset = foc_wrap_2pi(s_mech_angle * (float)MOTOR_POLE_PAIRS);
        s_ctrl.target_pos = 0.0f;
        (void)foc_save_position();
        log_printf("POS zeroed (mech=0, offset=%d mrad)\r\n",
                   (int)(s_elec_offset * 1000.0f));
        break;

    case 'd': case 'D':
    {
        /* 硬件自检：一次性打印所有关键外设的实际状态，
         * 用来快速判断"是硬件坏了还是软件没跑起来"。 */
        uint16_t raw0 = s_raw[0], raw1 = s_raw[1], raw2 = s_raw[2];
        int16_t  cnt  = (int16_t)TIM3->CNT;

        log_printf("--- HW SELF TEST ---\r\n");
        log_printf("ADC : RAW=%u,%u,%u (zero=%u) TO=%lu\r\n",
                   (unsigned)raw0, (unsigned)raw1, (unsigned)raw2,
                   (unsigned)CS_ZERO_COUNT, (unsigned long)s_adc_timeout);
        log_printf("      noise=%dmA  I=%d,%d,%dmA\r\n",
                   (int)((raw0 > CS_ZERO_COUNT ? raw0 - CS_ZERO_COUNT
                                               : CS_ZERO_COUNT - raw0) * 3.3f / 4095.0f / CS_GAIN_V_PER_A * 1000.0f),
                   (int)(s_ia * 1000.0f), (int)(s_ib * 1000.0f), (int)(s_ic * 1000.0f));
        log_printf("PWM : MOE=%u BKE=%u CCR=%u,%u,%u\r\n",
                   (unsigned)((TIM1->BDTR & TIM_BDTR_MOE) ? 1u : 0u),
                   (unsigned)((TIM1->BDTR & TIM_BDTR_BKE) ? 1u : 0u),
                   (unsigned)s_ccr[0], (unsigned)s_ccr[1], (unsigned)s_ccr[2]);
        log_printf("      GPIOA.MODER=0x%08lX AFR=0x%08lX (PA8/9/10 应为 2 / AF1)\r\n",
                   (unsigned long)GPIOA->MODER, (unsigned long)GPIOA->AFR[1]);
        log_printf("ENC : CNT=%d  mech=%d mrad  vel=%d mrad/s\r\n",
                   (int)cnt, (int)(s_mech_angle * 1000.0f),
                   (int)(s_mech_vel * 1000.0f));
        log_printf("CAN : NMT=%u TEC/REC=%lu/%lu\r\n",
                   (unsigned)canopen_nmt_state(),
                   (unsigned long)((CAN1->ESR >> 16) & 0xFFu),
                   (unsigned long)((CAN1->ESR >> 24) & 0xFFu));
        log_printf("CTRL: CS_GAIN=%.3f V/A  R=%.2f ohm  Ilim=%.2f/%.2f/%.2f A\r\n",
                   CS_GAIN_V_PER_A, MOTOR_R_PHASE,
                   LIMIT_I_RUN, LIMIT_I_POS, LIMIT_I_MAX);
        log_printf("STATE=%d  offset=%d mrad  EN=%u\r\n",
                   (int)s_state, (int)(s_elec_offset * 1000.0f),
                   (unsigned)((GPIOC->IDR & PIN_EN) ? 1u : 0u));
        log_printf("--------------------\r\n");
        break;
    }

    case 'w': case 'W':
        /* W：把当前多圈位置存进 Flash，掉电后自动恢复 */
        if (foc_save_position() == 0U) {
            log_printf("POS saved: %d mrad\r\n", (int)(s_mech_angle * 1000.0f));
        } else {
            log_printf("ERR: save failed\r\n");
        }
        break;

    case 'z': case 'Z':
        /* Z<偏置mrad>：直接设定电角度偏置，用于扫描找最佳对齐点 */
        s_elec_offset = foc_wrap_2pi((float)v * 0.001f);
        log_printf("ELEC offset = %d mrad\r\n", (int)(s_elec_offset * 1000.0f));
        break;

    case 'q': case 'Q':
        log_printf("POS kp=%d ki=%d | VEL kp=%d ki=%d (milli)\r\n",
                   (int)(s_ctrl.pi_pos.kp*1000.0f), (int)(s_ctrl.pi_pos.ki*1000.0f),
                   (int)(s_ctrl.pi_vel.kp*1000.0f), (int)(s_ctrl.pi_vel.ki*1000.0f));
        break;

    case 'h': case 'H':
        log_printf("cmd: A O S I T<A> V<rad/s> P<rad abs> R<turns rel> G K F Z<off> W X D N Q\r\n");
        break;
    default:
        log_printf("ERR: unknown cmd '%c'\r\n", c);
        break;
    }
}

/* ---- 二进制协议需要的两个钩子 ---- */

/* 读一个字节：0=成功，1=无数据 */
int FocUartReadByte(uint8_t *out)
{
    return rx_get(out) ? 0 : 1;
}

/* 二进制协议把非帧字节转交给文本命令行解析器，两种协议共用一个串口 */
void proto_text_byte(uint8_t ch)
{
    if (ch == '\r' || ch == '\n') {
        if (s_rx_len > 0) {
            s_rxbuf[s_rx_len] = '\0';
            handle_command(s_rxbuf);
            s_rx_len = 0;
        }
    } else if (s_rx_len < (int)sizeof(s_rxbuf) - 1) {
        s_rxbuf[s_rx_len++] = (char)ch;
    }
}

/* 二进制协议的命令执行（bsp_proto.c 调用） */
uint8_t proto_handle_cmd(uint8_t cmd, const uint8_t *in, uint8_t in_len,
                         uint8_t *out, uint8_t *out_len)
{
    *out_len = 0;

    switch (cmd) {
    case PROTO_CMD_PING:
        out[0] = 0x01;      /* 固件版本主 */
        out[1] = 0x02;      /* 次 */
        *out_len = 2;
        return PROTO_OK;

    case PROTO_CMD_GET_STATUS:
    {
        proto_status_t st;
        st.pos     = s_mech_angle;
        st.vel     = s_mech_vel;
        st.iq      = s_iq;
        st.id      = s_id;
        st.state   = (uint16_t)s_state;
        st.flags   = (uint16_t)((s_state == ST_FAULT ? 0x01 : 0) |
                                ((s_state != ST_IDLE && s_state != ST_FAULT) ? 0x02 : 0));
        st.isr_cnt = (uint32_t)s_isr_count;
        memcpy(out, &st, sizeof(st));
        *out_len = (uint8_t)sizeof(st);
        return PROTO_OK;
    }

    case PROTO_CMD_SET_POS:
        if (in_len < 4) { return PROTO_ERR_ARG; }
        {
            float v;
            memcpy(&v, in, 4);
            enter_position(v);
        }
        return PROTO_OK;

    case PROTO_CMD_SET_VEL:
        if (in_len < 4) { return PROTO_ERR_ARG; }
        {
            float v;
            memcpy(&v, in, 4);
            enter_velocity(v);
        }
        return PROTO_OK;

    case PROTO_CMD_SET_TORQUE:
        if (in_len < 4) { return PROTO_ERR_ARG; }
        {
            float v;
            memcpy(&v, in, 4);
            enter_torque(v);
        }
        return PROTO_OK;

    case PROTO_CMD_STOP:
        enter_idle_from("proto-stop");
        return PROTO_OK;

    case PROTO_CMD_ALIGN:
        enter_align();
        return PROTO_OK;

    case PROTO_CMD_SET_PID_POS:
        if (in_len < 8) { return PROTO_ERR_ARG; }
        {
            float kp, ki;
            memcpy(&kp, in, 4);
            memcpy(&ki, in + 4, 4);
            s_ctrl.pi_pos.kp = kp;
            s_ctrl.pi_pos.ki = ki;
        }
        return PROTO_OK;

    case PROTO_CMD_SET_PID_VEL:
        if (in_len < 8) { return PROTO_ERR_ARG; }
        {
            float kp, ki;
            memcpy(&kp, in, 4);
            memcpy(&ki, in + 4, 4);
            s_ctrl.pi_vel.kp = kp;
            s_ctrl.pi_vel.ki = ki;
        }
        return PROTO_OK;

    case PROTO_CMD_SET_PID_CUR:
        if (in_len < 16) { return PROTO_ERR_ARG; }
        {
            float kp, ki;
            memcpy(&kp, in, 4);
            memcpy(&ki, in + 4, 4);
            s_ctrl.pi_id.kp = kp;
            s_ctrl.pi_id.ki = ki;
            memcpy(&kp, in + 8, 4);
            memcpy(&ki, in + 12, 4);
            s_ctrl.pi_iq.kp = kp;
            s_ctrl.pi_iq.ki = ki;
        }
        return PROTO_OK;

    case PROTO_CMD_SET_LIMITS:
        if (in_len < 8) { return PROTO_ERR_ARG; }
        memcpy(&s_soft_min, in, 4);
        memcpy(&s_soft_max, in + 4, 4);
        return PROTO_OK;

    case PROTO_CMD_CLEAR_FAULT:
        enter_idle_from("proto-clrfault");
        canopen_clear_fault();
        return PROTO_OK;

    case PROTO_CMD_RESET_POS:
        s_mech_angle = 0.0f;
        s_elec_offset = 0.0f;
        s_ctrl.target_pos = 0.0f;
        return PROTO_OK;

    default:
        return PROTO_ERR_CMD;
    }
}

static void poll_uart(void)
{
    proto_poll();           /* 二进制帧优先，其余字节转给 proto_text_byte */
}
void FocApp_Init(void)
{
    int cal;
    uint16_t i;

    en_init();
    mark_init();
    enc_mirror_init();
    uart2_init();

    log_printf("\r\n\r\n");
    log_printf("==============================================\r\n");
    log_printf("  BLDC FOC 3-LOOP SERVO DRIVER\r\n");
    log_printf("==============================================\r\n");

    tim1_pwm_init();
    tim3_encoder_init();
    adc1_init();
    foc_ctrl_init(&s_ctrl);
    canopen_init(1);            /* CANopen 节点 1 */
    proto_init();               /* 二进制串口协议 */

    output_zero();
    HAL_TIM_PWM_Start(&s_htim1, TIM_CHANNEL_1);
    HAL_TIM_PWM_Start(&s_htim1, TIM_CHANNEL_2);
    HAL_TIM_PWM_Start(&s_htim1, TIM_CHANNEL_3);
    /* CH4 必须一起启动：它是 ADC 注入组的硬件触发源，
     * 不启动 CC4 就永远没有比较事件，ADC 等不到触发，
     * 零点校准会超时、电流环也跑不起来 */
    HAL_TIM_PWM_Start(&s_htim1, TIM_CHANNEL_4);

    /* 关闭 TIM1 的 break 功能：PB12(TIM1_BKIN) 一旦为低，
     * 硬件会自动清 MOE 把三相输出全关（现象：PWM 引脚有电平、
     * 但电机完全没有电流）。这里只清 BKE 位，保留死区设置。 */
    TIM1->BDTR &= ~TIM_BDTR_BKE;
    /* 关闭 TIM1 的 break 功能：PB12(TIM1_BKIN) 一旦为低，
     * 硬件会自动清 MOE 把三相输出全关（现象：PWM 引脚有电平、
     * 但电机完全没有电流）。这里只清 BKE 位，保留死区设置。 */
    TIM1->BDTR &= ~TIM_BDTR_BKE;
    /* 关闭 TIM1 的 break 功能：PB12(TIM1_BKIN) 一旦为低，
     * 硬件会自动清 MOE 把三相输出全关（现象：PWM 引脚有电平、
     * 但电机完全没有电流）。这里只清 BKE 位，保留死区设置。 */
    TIM1->BDTR &= ~TIM_BDTR_BKE;
    /* 关闭 TIM1 的 break 功能：PB12(TIM1_BKIN) 一旦为低，
     * 硬件会自动清 MOE 把三相输出全关（现象：PWM 引脚有电平、
     * 但电机完全没有电流）。这里只清 BKE 位，保留死区设置。 */
    TIM1->BDTR &= ~TIM_BDTR_BKE;
    /* 关闭 TIM1 的 break 功能：PB12(TIM1_BKIN) 一旦为低，
     * 硬件会自动清 MOE 把三相输出全关（现象：PWM 引脚有电平、
     * 但电机完全没有电流）。这里只清 BKE 位，保留死区设置。 */
    TIM1->BDTR &= ~TIM_BDTR_BKE;
    /* 关闭 TIM1 的 break 功能：PB12(TIM1_BKIN) 一旦为低，
     * 硬件会自动清 MOE 把三相输出全关（现象：PWM 引脚有电平、
     * 但电机完全没有电流）。这里只清 BKE 位，保留死区设置。 */
    TIM1->BDTR &= ~TIM_BDTR_BKE;
    /* 关闭 TIM1 的 break 功能：PB12(TIM1_BKIN) 一旦为低，
     * 硬件会自动清 MOE 把三相输出全关（现象：PWM 引脚有电平、
     * 但电机完全没有电流）。这里只清 BKE 位，保留死区设置。 */
    TIM1->BDTR &= ~TIM_BDTR_BKE;
    __HAL_TIM_MOE_ENABLE(&s_htim1);

    HAL_TIM_Encoder_Start(&s_htim3, TIM_CHANNEL_ALL);

    log_printf("PWM   : TIM1 20kHz center-aligned, ISR prio 4\r\n");
    log_printf("ENC   : TIM3 x4, PPR=%u\r\n", (unsigned)ENC_PPR);
    log_printf("ADC   : IN10/11/12, 20kHz\r\n");
    log_printf("----------------------------------------------\r\n");

    HAL_IWDG_Refresh(&hiwdg);
    HAL_Delay(200);

    /* 零点校准：驱动板可能比 MCU 后上电，没 12V 时必然失败
     * 重试 12 次（约 6 s），等 12V 上来后自动恢复 */
    {
        int retry;

        cal = -1;
        for (retry = 0; retry < 12; retry++) {
            cal = cs_calibrate();
            if (cal == 0) {
                break;                            /* 成功 */
            }
            if (retry == 0) {
                log_printf("!! zero cal failed - waiting for the 12V driver supply...\r\n");
            }
            /* 必须喂狗：这一轮重试最多 6 秒，而 App 的 IWDG 只有 2 秒
             * 不喂就会在"没接 12V"的情况下无限复位（表现为串口反复打印横幅） */
            HAL_IWDG_Refresh(&hiwdg);
            HAL_Delay(500);
            HAL_IWDG_Refresh(&hiwdg);
        }

        if (cal != 0) {
            log_printf("!! give up after %d tries - check the 12V supply and CS wiring\r\n", retry);
            en_set(0);
            s_state = ST_FAULT;
            return;
        }

        if (retry > 0) {
            log_printf("OK   zero cal recovered after %d retr%s\r\n",
                       retry, (retry == 1) ? "y" : "ies");
        }
        for (i = 0u; i < 3u; i++) {
            log_printf("CS%u zero = %u\r\n", (unsigned)(i + 1u), (unsigned)s_zero[i]);
        }
    }

    s_enc_last  = (int16_t)TIM3->CNT;
    s_enc_total = 0;
    s_mech_angle = 0.0f;
    s_mech_vel   = 0.0f;
    foc_load_position();        /* 恢复掉电前保存的多圈位置 */
    s_enc_angle_prev = 0.0f;
    s_theta_e    = 0.0f;
    s_state      = ST_IDLE;

    /* 校准完成后再打开 ADC 中断：20 kHz 电流环从此刻开始运行
     * （提前打开会抢走 JEOC，校准轮询拿不到结果） */
    s_adc_count = 0;
    s_ol_freq   = 0.0f;
    s_ol_v      = 0.0f;
    s_fault_msg = 0u;
    adc1_irq_enable();

    log_printf("----------------------------------------------\r\n");
    log_printf("READY. Send H for the command list.\r\n");
    log_printf("  A=align  O=openloop  S=stop\r\n");
    log_printf("  T<A>=torque  V<rad/s>=speed  P<rad>=position\r\n");
    log_printf("----------------------------------------------\r\n");

    s_last_step = 0;
    s_last_telemetry = 0;
    s_last_vel = 0;
    s_last_pos = 0;
}

void FocApp_Loop(void)
{
    uint32_t now;

    /* 串口 */
    poll_uart();

    /* 1 kHz 任务 */
    if (s_tick_1khz) {
        uint32_t n, dn;
        float dt;

        s_tick_1khz = 0u;

        /* dt 用中断计数实测，不假设固定 1 ms */
        n  = s_isr_count;
        dn = n - s_last_step;
        s_last_step = n;
        dt = (float)dn * (1.0f / CURRENT_LOOP_HZ);
        if (dt <= 0.0f || dt > 0.05f) {
            dt = DT_VELOCITY;
        }

        encoder_update(dt);

        foc_step_1khz(dt);

        /* 反馈写进控制器 */
        s_ctrl.id_meas  = s_id;
        s_ctrl.iq_meas  = s_iq;
        s_ctrl.vel_meas = s_mech_vel;
        s_ctrl.pos_meas = s_mech_angle;
        s_ctrl.theta_e  = s_theta_e;

        if (s_state == ST_VELOCITY || s_state == ST_POSITION ||
            s_state == ST_TORQUE) {
            foc_ctrl_outer_loops(&s_ctrl, dt);
        }

        /* ---- CANopen 从站 ---- */
        canopen_process();
        canopen_set_actual(s_mech_angle, s_mech_vel, s_iq);
    }

    /* 遥测 */
    now = s_isr_count / ISR_DIV_1KHZ;      /* 毫秒数，基准是载波计数 */
    if ((now - s_last_telemetry) < s_telemetry_ms) {
        return;
    }
    s_last_telemetry = now;

    {
        /* 遥测：同时给出 ADC 中断的实际频率，用来确认 20 kHz 硬件触发真的在跑。
         * 用两次采样之间的 s_adc_count 差除以时间差，比看单次值可靠。 */
        static uint32_t last_adc_cnt;
        static uint32_t last_ms;
        uint32_t adc_khz = 0u;

        if (now > last_ms) {
            adc_khz = (s_adc_count - last_adc_cnt) / (now - last_ms);
        }
        last_adc_cnt = s_adc_count;
        last_ms      = now;

        /* 一行遥测：Torque=Iq, Ang=电角度, Pos=位置, Cur=三相电流, ADC=中断频率 */
        log_printf("Torque=%4dmA Ang=%3u Pos=%7d State=%-6s Cur=%4d,%4d,%4dmA ADC=%ukHz RAW=%u,%u,%u CO=rx%lu/tx%lu/sdo%lu/pdo%lu/nmt%u TO=%lu TIQ=%dmA VQ=%dmV\r\n",
                   (int)(s_iq * 1000.0f),
                   (unsigned)(s_theta_e * 57.29578f),
                   (int)(s_mech_angle * 1000.0f),
                   state_name((unsigned)s_state),
                   (int)(s_ia * 1000.0f), (int)(s_ib * 1000.0f), (int)(s_ic * 1000.0f),
                   (unsigned)adc_khz,
                   (unsigned)s_raw[0], (unsigned)s_raw[1], (unsigned)s_raw[2],
                   (unsigned long)canopen_rx_count(),
                   (unsigned long)canopen_tx_count(),
                   (unsigned long)canopen_sdo_count(),
                   (unsigned long)canopen_pdo_count(),
                   (unsigned)canopen_nmt_state(),
                   (unsigned long)s_adc_timeout,
                   (int)(s_ctrl.target_iq * 1000.0f),
                   (int)(s_ctrl.vq * 1000.0f));
    }

    (void)s_last_vel;
    (void)s_last_pos;
}

/* ------------------------------------------------------------------ */
/* FreeRTOS 任务入口                                                  */
/*                                                                    */
/* TIM1 20 kHz 中断每 20 次发一次任务通知，本任务被唤醒后跑一次        */
/* FocApp_Loop()，用任务通知而不是 vTaskDelayUntil，                            */
/* 抖动只有几 us，而不是 1 tick（1 ms）                              */
/* ------------------------------------------------------------------ */
void FocApp_Task(void *arg)
{
    (void)arg;

    /* 登记任务句柄，ISR 从下一次 1 kHz 起开始通知 */
    s_foc_task = xTaskGetCurrentTaskHandle();

    for (;;) {
        /* 等 TIM1 中断的 1 kHz 通知（最多等 10 ms，避免中断停了就死等） */
        (void)ulTaskNotifyTake(pdTRUE, pdMS_TO_TICKS(10));
        FocApp_Loop();
    }
}
