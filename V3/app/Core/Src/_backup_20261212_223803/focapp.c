/* focapp.c 外设初始化、20 kHz ISR、1 kHz 控制步、状态机、串口命令
 *
 * 时序：全部控制周期来自 TIM1 更新中断，不用 HAL_GetTick（时基不可靠）
 * 电流：DRV8316 为低侧采样，必须在低边 MOSFET 导通窗口内采 */

#include "focapp.h"
#include "main.h"
#include "hw_config.h"
#include "foc_core.h"
#include "foc_ctrl.h"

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

#define ISR_DIV_1KHZ        20u         /* 20 kHz ÷ 20 = 1 kHz */

#define ALIGN_VOLTAGE       1.0f        /* 对齐时施加的电压 [V] */
#define ALIGN_TIME_ISR      (20000u)    /* 20 kHz 下计 1 秒 */

#define OL_RAMP_ISR         (20000u)    /* 频率斜坡持续 1 秒 */
#define OL_F_START          0.5f        /* 起始电频率 [Hz] */
#define OL_F_TARGET         3.0f        /* 目标电频率 [Hz]，约 26 rpm */
/* 开环施加的 q 轴电压
 *
 * 这个值必须按"额定电流 × 相电阻"来定，不能凭"能转起来"来定：
 * 相电阻约 2.54 Ω，额定电流 0.5 A → 安全电压只有 1.27 V
 * 原来设 5.0 V，等效 2 A（4 倍额定、10 W），空载跑十几秒就能闻到焦味
 * 取 1.2 V ≈ 0.47 A，既在额定内又能让转子起转 */
#define OL_VOLTAGE          1.2f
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
    ST_FAULT
} app_state_t;

static volatile app_state_t s_state;

/* ---- 中断域 ---- */
static volatile uint32_t s_isr_count;        /* TIM1 中断累计次数 */
static volatile uint32_t s_align_cnt;
static volatile uint32_t s_ol_cnt;
static float            s_ol_v;
static volatile uint8_t s_oc_cnt;   /* 连续过流计数 */      /* 开环实际施加的电压（限流回退后） */

static volatile float    s_theta_e;          /* 电角度 [rad] */
static volatile float    s_theta_ol;         /* 开环角度 [rad] */
static volatile float    s_align_vd;         /* 对齐时强加的电压 */

static volatile uint16_t s_raw[3];
static volatile float    s_ia, s_ib, s_ic;   /* 实测相电流 */
static volatile float    s_id, s_iq;         /* Park 变换后 */

static volatile uint16_t s_ccr[3];

/* ---- 编码器 ---- */
static int16_t  s_enc_last;
static int32_t  s_enc_total;                 /* 带符号，可跨多圈 */
static float    s_mech_angle;                /* 机械角 [rad]，连续累加 */
static float    s_mech_vel;                  /* 机械角速度 [rad/s] */

/* ---- 校准 / 对齐 ---- */
static uint16_t s_zero[3];
static float    s_elec_offset;               /* 编码器到电角度零点的偏置 */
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
    HAL_GPIO_WritePin(GPIO_EN_PORT, PIN_EN, GPIO_PIN_SET);
}


/* PB0 采样标记、PB1/PB12 编码器镜像，给逻辑分析仪看 */
static void enc_mirror_init(void)
{
    GPIO_InitTypeDef gpio = {0};

    gpio.Pin   = PIN_ENC_A_MIRROR | PIN_ENC_B_MIRROR;
    gpio.Mode  = GPIO_MODE_OUTPUT_PP;
    gpio.Pull  = GPIO_NOPULL;
    gpio.Speed = GPIO_SPEED_FREQ_VERY_HIGH;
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

/* ADC1：单通道软件触发，本板实测只有这个配置能读到真实值；
 * 更好的是 TIM1 硬件触发 + DMA，尚未完成 */

static void adc1_init(void)
{
    GPIO_InitTypeDef gpio = {0};

    __HAL_RCC_ADC1_CLK_ENABLE();
    __HAL_RCC_GPIOC_CLK_ENABLE();

    gpio.Pin  = PIN_CS_U | PIN_CS_V | PIN_CS_W;
    gpio.Mode = GPIO_MODE_ANALOG;
    gpio.Pull = GPIO_NOPULL;
    HAL_GPIO_Init(GPIO_CS_PORT, &gpio);

    ADC->CCR = (ADC->CCR & ~ADC_CCR_ADCPRE) | ADC_CCR_ADCPRE_0;

    ADC1->CR1 = 0;
    ADC1->CR2 = 0;
    ADC1->SMPR1 = (1u << 0) | (1u << 3) | (1u << 6);   /* 15 周期 = 1.3us */
    ADC1->SMPR2 = 0;
    ADC1->SQR1 = 0;
    ADC1->SQR2 = 0;
    ADC1->SQR3 = 10;

    ADC1->CR2 |= ADC_CR2_ADON;
    for (volatile uint32_t k = 0; k < 30000u; k++) { __NOP(); }
    ADC1->CR2 |= (1u << 3);
    for (volatile uint32_t w = 0; (ADC1->CR2 & (1u << 3)) && w < 2000000u; w++) { ; }
    ADC1->CR2 |= (1u << 2);
    for (volatile uint32_t w = 0; (ADC1->CR2 & (1u << 2)) && w < 2000000u; w++) { ; }
}

static uint16_t adc_read_ch(uint32_t ch)
{
    volatile uint32_t w;

    ADC1->SQR3 = ch;
    ADC1->CR2 |= ADC_CR2_SWSTART;

    for (w = 0; w < 300000u; w++) {
        if (ADC1->SR & ADC_SR_EOC) {
            return (uint16_t)(ADC1->DR & 0x0FFFu);
        }
    }
    return 0xFFFFu;
}

/* 等 TIM1 计数器进入低边导通窗口（中心对齐模式下 CNT 接近峰值时输出为低）
 *
 * 窗口位置沿用原工程的 ARR*5/8：实测此处开关噪声最小
 * 曾试过改到 CNT≈0（理论上的零矢量区），STOP 态噪声从 ±26 mA 涨到 ±300 mA，
 * 因为那里正好是 PWM 边沿，开关尖峰最大，理论窗口不等于低噪声窗口 */
static void wait_low_side_window(void)
{
    uint32_t guard = 0;

    /* 先退到窗口之前 */
    while (TIM1->CNT > (PWM_ARR / 4u) && guard++ < 20000u) {
        ;
    }
    guard = 0;
    /* 再等爬进窗口（与原版一致：5/8 ARR，此时三相低边都导通） */
    while (TIM1->CNT < (PWM_ARR * 5u / 8u) && guard++ < 20000u) {
        ;
    }
}

static int adc1_read_injected(uint16_t out[3])
{
    /* 关键：整个「等窗口 + 采样」必须是一个不可分割的时序段
     * 这段原本跑在裸机主循环里不会被打断；搬进 FreeRTOS 后，
     * 20 kHz 的 TIM1 中断随时抢进来，CNT 会直接跨过低边导通窗口，
     * 于是 ADC 采到错误时刻的电压，电流反馈失准，闭环就转不动
     * 这里用 PRIMASK 关中断保护这最多几十 us 的窗口，采完立刻恢复 */
    uint32_t primask = __get_PRIMASK();
    __disable_irq();

    wait_low_side_window();

    /* PB0 标出整个采样区间 */
    GPIOB->BSRR = GPIO_BSRR_BS_0;

    out[0] = adc_read_ch(10);
    out[1] = adc_read_ch(11);
    out[2] = adc_read_ch(12);

    GPIOB->BSRR = GPIO_BSRR_BR_0;

    __set_PRIMASK(primask);

    if (out[0] == 0xFFFFu || out[1] == 0xFFFFu || out[2] == 0xFFFFu) {
        return -1;
    }
    return 0;
}
static int cs_calibrate(void)
{
    uint32_t acc[3] = {0, 0, 0};
    uint32_t i, k;
    int bad = 0;
    uint16_t raw[3];

    for (i = 0; i < CS_CAL_SAMPLES; i++) {
        if (adc1_read_injected(raw) != 0) {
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
    int16_t now = (int16_t)TIM3->CNT;
    int16_t d   = (int16_t)(now - s_enc_last);
    float   dth;

    s_enc_last = now;
    s_enc_total += d;

    dth = (float)d * ENC_ANGLE_PER_COUNT * (float)ENC_DIR_SIGN;
    s_mech_angle += dth;

    /* 速度加一阶低通，dt 是精确的 1 ms */
    {
        float v = dth / dt;
        s_mech_vel += 0.12f * (v - s_mech_vel);
    }
}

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

    __HAL_TIM_SET_COMPARE(&s_htim1, TIM_CHANNEL_1, a);
    __HAL_TIM_SET_COMPARE(&s_htim1, TIM_CHANNEL_2, b);
    __HAL_TIM_SET_COMPARE(&s_htim1, TIM_CHANNEL_3, c);
}

static void output_zero(void)
{
    apply_duty(0.5f, 0.5f, 0.5f);
}

/* 20 kHz 更新中断：不调 HAL、不打印、不阻塞，2us 内返回 */
void TIM1_UP_TIM10_IRQHandler(void)
{
    /* 编码器电平镜像到 PB1/PB12 */
    {
        uint32_t idr = GPIOC->IDR;
        uint32_t bs  = 0u;

        bs |= (idr & GPIO_PIN_6) ? GPIO_BSRR_BS_1 : GPIO_BSRR_BR_1;
        bs |= (idr & GPIO_PIN_7) ? GPIO_BSRR_BS_12 : GPIO_BSRR_BR_12;
        GPIOB->BSRR = bs;
    }
    if (__HAL_TIM_GET_FLAG(&s_htim1, TIM_FLAG_UPDATE) == RESET) {
        return;
    }
    __HAL_TIM_CLEAR_FLAG(&s_htim1, TIM_FLAG_UPDATE);
    s_isr_count++;

    /* 只推占空比：在中断里采 ADC 实测不可靠，且会超出 50us 预算 */
    __HAL_TIM_SET_COMPARE(&s_htim1, TIM_CHANNEL_1, s_ccr[0]);
    __HAL_TIM_SET_COMPARE(&s_htim1, TIM_CHANNEL_2, s_ccr[1]);
    __HAL_TIM_SET_COMPARE(&s_htim1, TIM_CHANNEL_3, s_ccr[2]);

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

static void foc_step_1khz(float dt)
{
    uint16_t raw[3];
    foc_ab_t ab, vab;
    foc_dq_t dq, vdq;
    float    s_th, c_th;
    float    duty[3];

    if (adc1_read_injected(raw) == 0) {
        s_raw[0] = raw[0]; s_raw[1] = raw[1]; s_raw[2] = raw[2];

#if USE_TWO_SHUNT
        /* 两相重构：CS1 不可信，Ib+Ic 反推 Ia */
        s_ib = cs_raw_to_amp(raw[1], 1);
        s_ic = cs_raw_to_amp(raw[2], 2);
        s_ia = -(s_ib + s_ic);   /* 基尔霍夫：Ia + Ib + Ic = 0 */
#else
        s_ia = cs_raw_to_amp(raw[0], 0);
        s_ib = cs_raw_to_amp(raw[1], 1);
        s_ic = cs_raw_to_amp(raw[2], 2);
#endif
    }

    s_theta_e = foc_wrap_2pi(s_mech_angle * (float)MOTOR_POLE_PAIRS - s_elec_offset);

    foc_clarke(s_ia, s_ib, s_ic, &ab);
    foc_sincos(s_theta_e, &s_th, &c_th);
    foc_park_sc(&ab, s_th, c_th, &dq);
    s_id = dq.d;
    s_iq = dq.q;

    /* 全局过流保护：最后的安全网
     *
     * 必须"连续超限"才跳闸：iq 是单次 ADC 采样算出来的，
     * 开关噪声偶尔会给出一个远超实际的尖峰（实测峰值 500 mA 时
     * 能采到 >2 A 的毛刺），直接拿单次值判断会频繁误触发 FAULT */
    if (fabsf(s_iq) > LIMIT_I_MAX) {
        if (s_oc_cnt < 5U) {
            s_oc_cnt++;
        }
    } else if (s_oc_cnt > 0U) {
        s_oc_cnt--;
    }
    if (s_oc_cnt >= 5U) {
        s_state = ST_FAULT;
        s_oc_cnt = 0U;
        output_zero();
        foc_ctrl_reset_integrators(&s_ctrl);
        log_printf("FAULT: over current %d mA\r\n", (int)(s_iq * 1000.0f));
        return;
    }

    switch (s_state) {

    case ST_ALIGN:
        s_theta_e = 0.0f;
        vdq.d = s_align_vd;
        vdq.q = 0.0f;
        s_align_cnt++;
        if (s_align_cnt >= (ALIGN_TIME_ISR / ISR_DIV_1KHZ)) {
            s_mech_at_align = s_mech_angle;
            s_elec_offset   = foc_wrap_2pi(s_mech_at_align * (float)MOTOR_POLE_PAIRS);
            s_state = ST_IDLE;
        }
        break;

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

        s_theta_ol += (2.0f * FOC_2PI * fr) * dt;
        s_theta_ol = foc_wrap_2pi(s_theta_ol);
        s_theta_e = s_theta_ol;

        /* 超时保护：开环没人看管就是堵转发热源，到点自动停 */
        if (s_ol_cnt >= OL_TIMEOUT_MS) {   /* s_ol_cnt 每 1 ms 加 1，直接比毫秒数 */
            /* 注意：这里必须把 vdq 也清零switch 走完之后还会做一次
             * 逆 Park + SVPWM + apply_duty，只调 output_zero() 会被覆盖 */
            log_printf("STATE: STOP  (openloop timeout)\r\n");
            s_state = ST_IDLE;
            foc_ctrl_reset_integrators(&s_ctrl);
            vdq.d = 0.0f;
            vdq.q = 0.0f;
            output_zero();
            break;
        }

        /* 限流回退：开环没有电流环，只能凭实测 iq 反推电压
         * 超过额定就往下退，退够之后再慢慢升回去 */
        if (fabsf(s_iq) > LIMIT_I_RUN) {
            s_ol_v -= OL_BACKOFF_STEP;
            if (s_ol_v < OL_V_MIN) { s_ol_v = OL_V_MIN; }
        } else if (s_ol_v < OL_VOLTAGE) {
            s_ol_v += (OL_BACKOFF_STEP * 0.25f);
            if (s_ol_v > OL_VOLTAGE) { s_ol_v = OL_VOLTAGE; }
        }

        vdq.d = 0.0f;
        vdq.q = s_ol_v;
        break;
    }

    case ST_TORQUE:
    case ST_VELOCITY:
    case ST_POSITION:
        foc_ctrl_current_loop(&s_ctrl, dt);
        vdq.d = s_ctrl.vd;
        vdq.q = s_ctrl.vq;
        break;

    case ST_IDLE:
    case ST_FAULT:
    default:
        vdq.d = 0.0f;
        vdq.q = 0.0f;
        break;
    }


    /* 上面的状态机可能改过电角度，必须在这里重算 sincos，否则矢量转错角度 */
    foc_sincos(s_theta_e, &s_th, &c_th);

    foc_inv_park_sc(&vdq, s_th, c_th, &vab);
    foc_svpwm(vab.alpha, vab.beta, MOTOR_V_RATED, duty);
    apply_duty(duty[0], duty[1], duty[2]);
}

static void enter_idle(void)
{
    s_state = ST_IDLE;
    output_zero();
    foc_ctrl_reset_integrators(&s_ctrl);
    log_printf("STATE: STOP\r\n");
}

static void enter_align(void)
{
    s_align_cnt  = 0;
    s_align_vd   = ALIGN_VOLTAGE;
    s_state      = ST_ALIGN;
    log_printf("STATE: ALIGN  Vd=%d mV for 1 s\r\n", (int)(ALIGN_VOLTAGE*1000.0f));
}

static void enter_openloop(void)
{
    s_ol_cnt    = 0;
    s_ol_v      = OL_VOLTAGE;
    s_theta_ol  = 0.0f;
    s_state     = ST_OPENLOOP;
    log_printf("STATE: OPENLOOP  f %u->%u Hz  Vq=%u V\r\n",
               (unsigned)OL_F_START, (unsigned)OL_F_TARGET, (unsigned)OL_VOLTAGE);
}

static void enter_torque(float iq)
{
    s_ctrl.i_limit = LIMIT_I_RUN;
    s_ctrl.target_iq = foc_clampf(iq, -s_ctrl.i_limit, s_ctrl.i_limit);
    foc_ctrl_set_mode(&s_ctrl, FOC_MODE_TORQUE);
    s_state = ST_TORQUE;
    log_printf("STATE: TORQUE  target Iq=%d mA\r\n", (int)(s_ctrl.target_iq * 1000.0f));
}

static void enter_velocity(float vel)
{
    s_ctrl.i_limit = LIMIT_I_RUN;
    s_ctrl.speed_limit = LIMIT_SPEED_RAD_S;
    s_ctrl.target_vel = foc_clampf(vel, -s_ctrl.speed_limit, s_ctrl.speed_limit);
    foc_ctrl_set_mode(&s_ctrl, FOC_MODE_VELOCITY);
    s_state = ST_VELOCITY;
    log_printf("STATE: SPEED  target %d.%02d rad/s\r\n",
               (int)s_ctrl.target_vel,
               (int)((s_ctrl.target_vel - (float)(int)s_ctrl.target_vel) * 100.0f));
}

static void enter_position(float pos)
{
    s_ctrl.i_limit = LIMIT_I_RUN;
    s_ctrl.speed_limit = LIMIT_SPEED_RAD_S;
    s_ctrl.target_pos = pos;
    foc_ctrl_set_mode(&s_ctrl, FOC_MODE_POSITION);
    s_state = ST_POSITION;
    log_printf("STATE: POSITION  target %d mrad\r\n", (int)(pos * 1000.0f));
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
    case 'o': case 'O': enter_openloop(); break;
    case 's': case 'S': enter_idle();     break;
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
    case 'q': case 'Q':
        log_printf("POS kp=%d ki=%d | VEL kp=%d ki=%d (milli)\r\n",
                   (int)(s_ctrl.pi_pos.kp*1000.0f), (int)(s_ctrl.pi_pos.ki*1000.0f),
                   (int)(s_ctrl.pi_vel.kp*1000.0f), (int)(s_ctrl.pi_vel.ki*1000.0f));
        break;

    case 'h': case 'H':
        log_printf("cmd: A O S T<A> V<rad/s> P<rad abs> R<turns rel> G K F Q\r\n");
        break;
    default:
        log_printf("ERR: unknown cmd '%c'\r\n", c);
        break;
    }
}

static void poll_uart(void)
{
    uint8_t ch;

    while (rx_get(&ch)) {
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

    output_zero();
    HAL_TIM_PWM_Start(&s_htim1, TIM_CHANNEL_1);
    HAL_TIM_PWM_Start(&s_htim1, TIM_CHANNEL_2);
    HAL_TIM_PWM_Start(&s_htim1, TIM_CHANNEL_3);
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
    s_theta_e    = 0.0f;
    s_state      = ST_IDLE;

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
    }

    /* 遥测 */
    now = s_isr_count / ISR_DIV_1KHZ;      /* 毫秒数，基准是载波计数 */
    if ((now - s_last_telemetry) < s_telemetry_ms) {
        return;
    }
    s_last_telemetry = now;

    {
        /* 一行遥测：Torque=Iq, Ang=电角度, Pos=位置, Cur=三相电流 */
        log_printf("Torque=%4dmA Ang=%3u Pos=%7d State=%-6s Cur=%4d,%4d,%4dmA\r\n",
                   (int)(s_iq * 1000.0f),
                   (unsigned)(s_theta_e * 57.29578f),
                   (int)(s_mech_angle * 1000.0f),
                   state_name((unsigned)s_state),
                   (int)(s_ia * 1000.0f), (int)(s_ib * 1000.0f), (int)(s_ic * 1000.0f));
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
