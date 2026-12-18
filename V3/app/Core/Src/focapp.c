/* =====================================================================
 * focapp.c — FOC 伺服驱动器（V3 干净重写版）
 *
 * 参考：
 *   · 硬件资料/MiniV2资料/SimpleFOCminiV2电流采样说明.pdf
 *       - CSA 增益 0.15 V/A（固定）
 *       - 零电流输出 = VDD/2 ≈ 1.65 V
 *       - 低侧采样，三相独立 SOx
 *   · 接线说明.md
 *       PA8/9/10  -> IN1/IN2/IN3   (TIM1 CH1/2/3, 20 kHz 中心对齐)
 *       PC4       -> EN            (nSLEEP，必须保持高)
 *       PC0/1/2   <- CS1/CS2/CS3   (ADC1 IN10/11/12)
 *       PC6/PC7   <- MT6701 A/B    (TIM3 编码器模式 ×4)
 *       PA2/PA3   <-> USART2       (115200)
 *       PA11/PA12 <-> CAN1         (500 kbps)
 *   · 电机 2804：7 极对，相电阻 3.15 Ω，Kt 0.0434 N·m/A
 *
 * 分层：
 *   · 20 kHz TIM1 更新中断：编码器 + 电流采样 + Clarke/Park + 电流环
 *                          + 反Park + SVPWM + 写 CCR
 *   · 1 kHz FOC 任务：状态机 / 位置速度外环 / 命令 / 遥测 / CANopen
 * ===================================================================== */

#include "focapp.h"
#include "main.h"
#include "hw_config.h"
#include "foc_core.h"
#include "foc_ctrl.h"
#include "canopen.h"
#include "bsp_proto.h"
#include "flash_if.h"

#include "FreeRTOS.h"
#include "task.h"

#include <stdarg.h>
#include <stdio.h>
#include <math.h>
#include <stdlib.h>
#include <string.h>

/* ------------------------------------------------------------------ */
/* 配置                                                                */
/* ------------------------------------------------------------------ */

/* CS1 读数异常，用 CS2/CS3 两相重构 Ia = -(Ib+Ic) */
#define USE_TWO_SHUNT       1

#define ISR_DIV_1KHZ        20u                 /* 20 kHz / 20 = 1 kHz */

/* 对齐：旋转 -> 停住 -> 算 offset
 * 旋转段用 d 轴矢量（磁场方向 = theta_e），所以 offset 不需要 90° 修正 */
#define ALIGN_VOLTAGE       3.0f
#define ALIGN_F_START       0.5f                /* 起始电频率 [Hz] */
#define ALIGN_F_TARGET      3.0f                /* 旋转段结束频率 [Hz] */
#define ALIGN_TIME_MS       3200u               /* 总时长 [ms] */
#define ALIGN_MOVE_MIN      0.060f              /* 判定"吸动"的最小位移 [rad] */

/* 开环 */
#define OL_VOLTAGE          3.0f
#define OL_F_START          0.5f
#define OL_F_TARGET         3.0f
#define OL_RAMP_MS          1000u
#define OL_TIMEOUT_MS       3000u

/* 参数辨识 */
#define IDENT_V_ALIGN       2.0f
#define IDENT_V_RS          2.00f
#define IDENT_ALIGN_MS      1500u
#define IDENT_SETTLE_MS     300u
#define IDENT_N             500u

/* 多圈位置保存（独立 Sector 5，Bootloader 不会碰） */
#define POS_FLASH_ADDR      0x08020000UL
#define POS_SAVE_MAGIC      0x504F5331UL

/* ------------------------------------------------------------------ */
/* 状态机                                                              */
/* ------------------------------------------------------------------ */
typedef enum {
    ST_IDLE = 0,
    ST_ALIGN,
    ST_OPENLOOP,
    ST_TORQUE,
    ST_VELOCITY,
    ST_POSITION,
    ST_IDENT,
    ST_FAULT
} app_state_t;

static const char *state_name(app_state_t st)
{
    switch (st) {
    case ST_IDLE:     return "STOP";
    case ST_ALIGN:    return "ALIGN";
    case ST_OPENLOOP: return "OPEN";
    case ST_TORQUE:   return "TORQUE";
    case ST_VELOCITY: return "SPEED";
    case ST_POSITION: return "POS";
    case ST_IDENT:    return "IDENT";
    default:          return "FAULT";
    }
}

/* ------------------------------------------------------------------ */
/* 全局变量                                                            */
/* ------------------------------------------------------------------ */
static TIM_HandleTypeDef  s_htim1;
static TIM_HandleTypeDef  s_htim3;
static UART_HandleTypeDef s_huart2;
static foc_ctrl_t         s_ctrl;

static volatile app_state_t s_state;

/* 中断域 */
static volatile uint32_t s_isr_count;
static volatile uint32_t s_adc_timeout;
static volatile uint8_t  s_tick_1khz;
static volatile uint16_t s_raw[3];
static volatile float    s_ia, s_ib, s_ic;
static volatile float    s_id, s_iq;
static volatile uint16_t s_ccr[3];
static volatile float    s_theta_e, s_theta_ol;

/* 编码器 */
static int16_t  s_enc_last;
static float    s_mech_angle;
static float    s_mech_vel;
static float    s_enc_angle_prev;

/* 校准 / 对齐 */
static uint16_t s_zero[3];
static float    s_elec_offset;
static float    s_mech_at_align;

/* 状态用参数 */
static volatile float    s_ol_v;
static volatile float    s_ol_freq;
static volatile uint32_t s_align_cnt;
static float             s_align_mech0;
static float             s_align_vd;
static uint8_t           s_align_retry;
static volatile uint32_t s_ol_cnt;

/* 参数辨识 */
static volatile float    s_ident_vd;
static uint8_t           s_id_step;
static uint32_t          s_id_ms;
static float             s_id_acc;
static float             s_id_rs;
static uint32_t          s_id_n;

/* 保护 */
static volatile uint8_t  s_oc_cnt;
static volatile uint8_t  s_fault_msg;
static uint32_t          s_fault_ticks;

/* 软限位 */
static float s_soft_min = -1000.0f;
static float s_soft_max =  1000.0f;

/* 定时 / 遥测 */
static uint32_t s_last_step;
static uint32_t s_last_telemetry;
static uint32_t s_telemetry_ms = 250u;

static TaskHandle_t s_foc_task;

/* UART 环形缓冲 */
#define RX_RING_SIZE    64u
#define TX_RING_SIZE    512u
static volatile uint8_t  s_rx_ring[RX_RING_SIZE];
static volatile uint16_t s_rx_head, s_rx_tail;
static volatile uint8_t  s_tx_ring[TX_RING_SIZE];
static volatile uint16_t s_tx_head, s_tx_tail;

/* ------------------------------------------------------------------ */
/* 串口                                                                */
/* ------------------------------------------------------------------ */

void USART2_IRQHandler(void)
{
    /* 发送：排空环形缓冲 */
    if (USART2->SR & USART_SR_TXE) {
        if (s_tx_tail != s_tx_head) {
            USART2->DR = s_tx_ring[s_tx_tail];
            s_tx_tail = (uint16_t)((s_tx_tail + 1u) % TX_RING_SIZE);
        } else {
            USART2->CR1 &= ~USART_CR1_TXEIE;
        }
    }

    /* 接收 */
    if (USART2->SR & USART_SR_RXNE) {
        uint8_t b = (uint8_t)(USART2->DR & 0x00FFu);
        uint16_t nx = (uint16_t)((s_rx_head + 1u) % RX_RING_SIZE);
        if (nx != s_rx_tail) {
            s_rx_ring[s_rx_head] = b;
            s_rx_head = nx;
        }
    }

    if (USART2->SR & (USART_SR_ORE | USART_SR_FE | USART_SR_NE)) {
        (void)USART2->DR;
    }
}

/* 取一个字节：0=成功 1=无数据 */
int FocUartReadByte(uint8_t *out)
{
    if (s_rx_head == s_rx_tail) {
        return 1;
    }
    *out = s_rx_ring[s_rx_tail];
    s_rx_tail = (uint16_t)((s_rx_tail + 1u) % RX_RING_SIZE);
    return 0;
}

/* 由 bsp_uart.c 调用：把字节放入发送环形缓冲 */
void FocLogWrite(const char *s, int n)
{
    int k;

    if (n <= 0) {
        return;
    }
    for (k = 0; k < n; k++) {
        uint16_t nx = (uint16_t)((s_tx_head + 1u) % TX_RING_SIZE);
        if (nx == s_tx_tail) {
            break;
        }
        s_tx_ring[s_tx_head] = (uint8_t)s[k];
        s_tx_head = nx;
    }
    USART2->CR1 |= USART_CR1_TXEIE;
}

static char s_txbuf[230];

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

/* ------------------------------------------------------------------ */
/* 硬件初始化                                                          */
/* ------------------------------------------------------------------ */

static void en_init(void)
{
    GPIO_InitTypeDef gpio = {0};

    __HAL_RCC_GPIOC_CLK_ENABLE();
    gpio.Pin   = PIN_EN;
    gpio.Mode  = GPIO_MODE_OUTPUT_PP;
    gpio.Pull  = GPIO_NOPULL;
    gpio.Speed = GPIO_SPEED_FREQ_LOW;
    HAL_GPIO_Init(GPIO_EN_PORT, &gpio);

    /* EN 接 DRV8316 的 nSLEEP：必须保持高。
     * 拉低会关掉芯片内部 AVDD，CSA 输出归零（raw 从 ~2059 掉到 ~200）。 */
    HAL_GPIO_WritePin(GPIO_EN_PORT, PIN_EN, GPIO_PIN_SET);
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

    __HAL_UART_ENABLE_IT(&s_huart2, UART_IT_RXNE);
    HAL_NVIC_SetPriority(USART2_IRQn, 6, 0);
    HAL_NVIC_EnableIRQ(USART2_IRQn);
}

static void tim1_pwm_init(void)
{
    GPIO_InitTypeDef          gpio = {0};
    TIM_OC_InitTypeDef        oc   = {0};
    TIM_MasterConfigTypeDef   msc  = {0};

    __HAL_RCC_TIM1_CLK_ENABLE();
    __HAL_RCC_GPIOA_CLK_ENABLE();

    gpio.Pin       = PIN_PWM_U | PIN_PWM_V | PIN_PWM_W;
    gpio.Mode      = GPIO_MODE_AF_PP;
    gpio.Pull      = GPIO_NOPULL;
    gpio.Speed     = GPIO_SPEED_FREQ_VERY_HIGH;
    gpio.Alternate = PWM_AF;
    HAL_GPIO_Init(GPIO_PWM_PORT, &gpio);

    /* 高博士 PD6010B 驱动板：下管也由 MCU 出 PWM（IR2110 无死区）
     * PB13/14/15 = TIM1_CH1N/2N/3N，接驱动板 UL/VL/WL */
    __HAL_RCC_GPIOB_CLK_ENABLE();
    gpio.Pin       = PIN_PWM_UN | PIN_PWM_VN | PIN_PWM_WN;
    gpio.Mode      = GPIO_MODE_AF_PP;
    gpio.Pull      = GPIO_NOPULL;
    gpio.Speed     = GPIO_SPEED_FREQ_VERY_HIGH;
    gpio.Alternate = PWM_AF;
    HAL_GPIO_Init(GPIO_PWM_N_PORT, &gpio);

    s_htim1.Instance               = TIM1;
    s_htim1.Init.Prescaler         = 0;
    s_htim1.Init.CounterMode       = TIM_COUNTERMODE_CENTERALIGNED1;
    s_htim1.Init.Period            = PWM_ARR;
    s_htim1.Init.ClockDivision     = TIM_CLOCKDIVISION_DIV1;
    s_htim1.Init.RepetitionCounter = 1;   /* 中心对齐每周期两次更新，RCR=1 -> 20 kHz */
    s_htim1.Init.AutoReloadPreload = TIM_AUTORELOAD_PRELOAD_ENABLE;
    HAL_TIM_PWM_Init(&s_htim1);

    oc.OCMode       = TIM_OCMODE_PWM1;
    oc.Pulse        = PWM_CENTER;
    oc.OCPolarity   = TIM_OCPOLARITY_HIGH;
    oc.OCFastMode   = TIM_OCFAST_DISABLE;
    oc.OCIdleState  = TIM_OCIDLESTATE_RESET;
    oc.OCNIdleState = TIM_OCNIDLESTATE_RESET;
    HAL_TIM_PWM_ConfigChannel(&s_htim1, &oc, TIM_CHANNEL_1);
    HAL_TIM_PWM_ConfigChannel(&s_htim1, &oc, TIM_CHANNEL_2);
    HAL_TIM_PWM_ConfigChannel(&s_htim1, &oc, TIM_CHANNEL_3);

    /* 死区时间：IR2110 没有死区发生器，必须由 TIM1 BDTR.DTG 生成。
     * t_DTS = 1/168 MHz ≈ 5.95 ns；DTG=0x94 => (64+20)*2*t_DTS ≈ 1.0 us */
    TIM1->BDTR = (TIM1->BDTR & ~(uint32_t)TIM_BDTR_DTG) | 0x94u;

    msc.MasterOutputTrigger = TIM_TRGO_UPDATE;
    msc.MasterSlaveMode     = TIM_MASTERSLAVEMODE_DISABLE;
    HAL_TIMEx_MasterConfigSynchronization(&s_htim1, &msc);

    __HAL_TIM_CLEAR_FLAG(&s_htim1, TIM_FLAG_UPDATE);
    /* 更新中断在零点校准完成后再打开（见 FocApp_Init）：
     * 否则 20kHz ISR 会和零点校准同时抢同一个 ADC 规则组，
     * 采到的零点全部是垃圾（实测 Cur = -22059 mA）。 */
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
    ADC1->CR2 = 0;

    /* 采样时间：用 84 周期。
     * DRV8316 的 CSA 输出阻抗较高，采样时间太短会随上一通道残余电荷漂移。
     * 84 周期 = (84+12)/21 MHz ≈ 4.57 us/通道，3 通道 ≈ 13.7 us，
     * 20 kHz 周期 50 us，够用。 */
    ADC1->SMPR1 = (4u << 0) | (4u << 3) | (4u << 6);   /* 84 周期: IN10/11/12 */
    ADC1->SMPR2 = 0;

    /* 规则组：单通道，每次软件触发读一个通道 */
    ADC1->SQR1 = 0;
    ADC1->SQR2 = 0;
    ADC1->SQR3 = ADC_CH_U;

    ADC1->CR2 |= ADC_CR2_ADON;

    HAL_Delay(2);

    /* 做一次软件校准（可选，这里直接等稳定） */
    ADC1->CR2 |= ADC_CR2_SWSTART;
    for (volatile uint32_t w = 0; (ADC1->SR & ADC_SR_EOC) == 0u && w < 100000u; w++) {
        ;
    }
    (void)ADC1->DR;
}

/* 单通道软件触发读 ADC */
static uint16_t adc_read_ch(uint32_t ch)
{
    volatile uint32_t w;

    ADC1->SR = ~ADC_SR_EOC;
    ADC1->SQR3 = ch;
    ADC1->CR2 |= ADC_CR2_SWSTART;

    for (w = 0; w < 200u; w++) {
        if (ADC1->SR & ADC_SR_EOC) {
            return (uint16_t)(ADC1->DR & 0x0FFFu);
        }
    }
    s_adc_timeout++;
    return 0xFFFFu;
}

/* 等 TIM1 计数进入低边导通窗口（下降段 CNT <= 5/6 ARR） */
static void wait_low_side(void)
{
    uint32_t guard = 0;

    while ((TIM1->CNT > (PWM_ARR * 5u / 6u)) && (guard++ < 3000u)) {
        ;
    }
}

static float cs_raw_to_amp(uint16_t raw, int ch)
{
    int32_t d = (int32_t)raw - (int32_t)s_zero[ch];
    return ((float)d * ADC_VREF_V / ADC_MAX_COUNT) / CS_GAIN_V_PER_A;
}

/* 上电零点校准：电机未通电时读 CSA 中点 */
static int cs_calibrate(void)
{
    uint16_t i, k;
    uint32_t sum[3] = {0, 0, 0};
    uint16_t raw[3];

    for (i = 0; i < CS_CAL_SAMPLES; i++) {
        wait_low_side();
        raw[0] = adc_read_ch(ADC_CH_U);
        raw[1] = adc_read_ch(ADC_CH_V);
        raw[2] = adc_read_ch(ADC_CH_W);
        if (raw[0] == 0xFFFFu || raw[1] == 0xFFFFu || raw[2] == 0xFFFFu) {
            return 1;
        }
        for (k = 0; k < 3u; k++) {
            sum[k] += raw[k];
        }
    }

    for (k = 0; k < 3u; k++) {
        s_zero[k] = (uint16_t)(sum[k] / CS_CAL_SAMPLES);
        /* 零点应在 VDD/2 附近（1.5~1.8V） */
        if (s_zero[k] < 1500u || s_zero[k] > 2600u) {
            return 2;
        }
    }
    return 0;
}

/* ------------------------------------------------------------------ */
/* 输出相关                                                            */
/* ------------------------------------------------------------------ */

static inline void push_duty(void)
{
    __HAL_TIM_SET_COMPARE(&s_htim1, TIM_CHANNEL_1, s_ccr[0]);
    __HAL_TIM_SET_COMPARE(&s_htim1, TIM_CHANNEL_2, s_ccr[1]);
    __HAL_TIM_SET_COMPARE(&s_htim1, TIM_CHANNEL_3, s_ccr[2]);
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
}

static void output_zero(void)
{
    apply_duty(0.5f, 0.5f, 0.5f);
}

/* ------------------------------------------------------------------ */
/* 20 kHz 电流环中断                                                   */
/* ------------------------------------------------------------------ */

void TIM1_UP_TIM10_IRQHandler(void)
{
    foc_ab_t ab, vab;
    foc_dq_t dq, vdq;
    float sth, cth;
    float duty[3];
    int16_t enc_now, enc_d;

    if (__HAL_TIM_GET_FLAG(&s_htim1, TIM_FLAG_UPDATE) == RESET) {
        return;
    }
    __HAL_TIM_CLEAR_FLAG(&s_htim1, TIM_FLAG_UPDATE);

    s_isr_count++;

    /* ---- 1. 编码器（20 kHz 累加，FOC 角度才跟得上） ---- */
    enc_now = (int16_t)TIM3->CNT;
    enc_d   = (int16_t)(enc_now - s_enc_last);
    s_enc_last = enc_now;
    s_mech_angle += (float)enc_d * ENC_ANGLE_PER_COUNT * (float)ENC_DIR_SIGN;

    /* ---- 2. 把上一拍算好的占空比在更新点写出 ---- */
    push_duty();

    /* ---- 3. 等低边导通窗口，采三相电流 ---- */
    wait_low_side();
    {
        uint16_t r0 = adc_read_ch(ADC_CH_U);
        uint16_t r1 = adc_read_ch(ADC_CH_V);
        uint16_t r2 = adc_read_ch(ADC_CH_W);
        if (r0 != 0xFFFFu && r1 != 0xFFFFu && r2 != 0xFFFFu) {
            s_raw[0] = r0;
            s_raw[1] = r1;
            s_raw[2] = r2;
        }
    }

#if USE_TWO_SHUNT
    /* CS1 不可用：用 CS2/CS3 重构 Ia */
    s_ib = cs_raw_to_amp(s_raw[1], 1);
    s_ic = cs_raw_to_amp(s_raw[2], 2);
    s_ia = -(s_ib + s_ic);
#else
    s_ia = cs_raw_to_amp(s_raw[0], 0);
    s_ib = cs_raw_to_amp(s_raw[1], 1);
    s_ic = cs_raw_to_amp(s_raw[2], 2);
#endif

    /* ---- 4. 电角度（转子 d 轴） ---- */
    s_theta_e = foc_wrap_2pi(s_mech_angle * (float)MOTOR_POLE_PAIRS - s_elec_offset);

    /* ---- 5. Clarke / Park ---- */
    foc_clarke(s_ia, s_ib, s_ic, &ab);
    foc_sincos(s_theta_e, &sth, &cth);
    foc_park_sc(&ab, sth, cth, &dq);
    s_id = dq.d;
    s_iq = dq.q;

    /* ---- 6. 过流保护（连续 20 次 = 1 ms 超限才跳） ---- */
    if (fabsf(s_iq) > LIMIT_I_MAX) {
        if (s_oc_cnt < 20u) {
            s_oc_cnt++;
        }
    } else if (s_oc_cnt > 0u) {
        s_oc_cnt--;
    }
    if (s_oc_cnt >= 20u) {
        s_state = ST_FAULT;
        s_oc_cnt = 0u;
        s_fault_msg = 1u;
        output_zero();
        foc_ctrl_reset_integrators(&s_ctrl);
        return;
    }

    /* ---- 7. 按状态生成 dq 电压 ---- */
    vdq.d = 0.0f;
    vdq.q = 0.0f;

    switch (s_state) {
    case ST_ALIGN:
        /* 对齐：d 轴旋转矢量（磁场方向 = theta_e）
         * 旋转段让转子被磁场带起来，最后一段把频率降到 0 停住，
         * 让转子稳定在磁场方向上，这样算出的 offset 才准。 */
        s_theta_ol += (2.0f * FOC_2PI * s_ol_freq) * DT_CURRENT;
        s_theta_ol = foc_wrap_2pi(s_theta_ol);
        s_theta_e = s_theta_ol;
        vdq.d = s_align_vd;
        vdq.q = 0.0f;
        break;

    case ST_OPENLOOP:
        s_theta_ol += (2.0f * FOC_2PI * s_ol_freq) * DT_CURRENT;
        s_theta_ol = foc_wrap_2pi(s_theta_ol);
        s_theta_e = s_theta_ol;
        vdq.d = 0.0f;
        vdq.q = s_ol_v;
        break;

    case ST_TORQUE:
    case ST_VELOCITY:
    case ST_POSITION:
        s_ctrl.id_meas = s_id;
        s_ctrl.iq_meas = s_iq;
        foc_ctrl_current_loop(&s_ctrl, DT_CURRENT);
        vdq.d = s_ctrl.vd;
        vdq.q = s_ctrl.vq;
        break;

    case ST_IDENT:
        if (s_id_step == 0u) {
            s_theta_e = 0.0f;              /* 对齐子步：电角度强制 0 */
        }
        vdq.d = s_ident_vd;
        vdq.q = 0.0f;
        break;

    case ST_IDLE:
    case ST_FAULT:
    default:
        break;
    }

    /* ---- 8. 反 Park + SVPWM + 写占空比 ---- */
    foc_sincos(s_theta_e, &sth, &cth);
    foc_inv_park_sc(&vdq, sth, cth, &vab);
    foc_svpwm(vab.alpha, vab.beta, MOTOR_V_RATED, duty);

    apply_duty(duty[0], duty[1], duty[2]);

    /* ---- 9. 1 kHz tick ---- */
    if ((s_isr_count % ISR_DIV_1KHZ) == 0u) {
        s_tick_1khz = 1u;
        if (s_foc_task != NULL) {
            BaseType_t hpw = pdFALSE;
            vTaskNotifyGiveFromISR(s_foc_task, &hpw);
            portYIELD_FROM_ISR(hpw);
        }
    }
}

/* ------------------------------------------------------------------ */
/* 1 kHz 任务层                                                        */
/* ------------------------------------------------------------------ */

static void encoder_update(float dt)
{
    float dth = s_mech_angle - s_enc_angle_prev;
    s_enc_angle_prev = s_mech_angle;
    if (dt > 0.0f) {
        float v = dth / dt;
        s_mech_vel += 0.12f * (v - s_mech_vel);
    }
}

/* 运动前清掉残留 FAULT */
static void clear_fault_if_any(void)
{
    if (s_state == ST_FAULT) {
        s_oc_cnt = 0u;
        s_fault_msg = 0u;
        s_state = ST_IDLE;
        log_printf("FAULT cleared\r\n");
    }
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
    clear_fault_if_any();
    s_align_cnt   = 0;
    s_align_vd    = ALIGN_VOLTAGE;
    s_align_mech0 = s_mech_angle;
    s_align_retry = 0u;
    s_theta_ol    = 0.0f;
    s_ol_freq     = 0.0f;
    s_state       = ST_ALIGN;
    log_printf("STATE: ALIGN  Vd=%d mV  %u ms\r\n",
               (int)(ALIGN_VOLTAGE * 1000.0f), (unsigned)ALIGN_TIME_MS);
}

static void enter_openloop(void)
{
    clear_fault_if_any();
    s_ol_cnt     = 0u;
    s_ol_v       = OL_VOLTAGE;
    s_ol_freq    = OL_F_START;
    s_theta_ol   = 0.0f;
    s_state      = ST_OPENLOOP;
    log_printf("STATE: OPENLOOP  %d->%d Hz  Vq=%d mV\r\n",
               (int)OL_F_START, (int)OL_F_TARGET, (int)(OL_VOLTAGE * 1000.0f));
}

static void enter_torque(float iq)
{
    clear_fault_if_any();
    s_ctrl.i_limit   = LIMIT_I_POS;
    s_ctrl.target_iq = foc_clampf(iq, -s_ctrl.i_limit, s_ctrl.i_limit);
    foc_ctrl_set_mode(&s_ctrl, FOC_MODE_TORQUE);
    s_state = ST_TORQUE;
    log_printf("STATE: TORQUE  Iq=%d mA\r\n", (int)(s_ctrl.target_iq * 1000.0f));
}

static void enter_velocity(float vel)
{
    clear_fault_if_any();
    s_ctrl.i_limit     = LIMIT_I_POS;
    s_ctrl.speed_limit = LIMIT_SPEED_RAD_S;
    s_ctrl.target_vel  = foc_clampf(vel, -s_ctrl.speed_limit, s_ctrl.speed_limit);
    foc_ctrl_set_mode(&s_ctrl, FOC_MODE_VELOCITY);
    s_state = ST_VELOCITY;
    log_printf("STATE: SPEED  target %d.%02d rad/s\r\n",
               (int)s_ctrl.target_vel,
               (int)((s_ctrl.target_vel - (float)(int)s_ctrl.target_vel) * 100.0f));
}

static void enter_position(float pos)
{
    clear_fault_if_any();
    s_ctrl.i_limit     = LIMIT_I_POS;
    s_ctrl.speed_limit = LIMIT_SPEED_RAD_S;
    s_ctrl.target_pos  = foc_clampf(pos, s_soft_min, s_soft_max);
    foc_ctrl_set_mode(&s_ctrl, FOC_MODE_POSITION);
    s_state = ST_POSITION;
    log_printf("STATE: POS  target %d mrad\r\n", (int)(s_ctrl.target_pos * 1000.0f));
}

static void ident_begin(void)
{
    clear_fault_if_any();
    s_id_step = 0u;
    s_id_ms   = 0u;
    s_id_acc  = 0.0f;
    s_id_n    = 0u;
    s_id_rs   = 0.0f;
    s_ident_vd = IDENT_V_ALIGN;
    s_state   = ST_IDENT;
    log_printf("STATE: IDENT (d-axis DC, V=%d mV)\r\n", (int)(IDENT_V_RS * 1000.0f));
}

/* 对齐流程（1 kHz） */
static void align_step_1khz(void)
{
    uint32_t total = ALIGN_TIME_MS;
    uint32_t rot_end = (total * 2u) / 3u;       /* 前 2/3 旋转，后 1/3 停住 */

    s_align_cnt++;

    if (s_align_cnt < rot_end) {
        float t = (float)s_align_cnt / (float)rot_end;
        s_ol_freq = ALIGN_F_START + (ALIGN_F_TARGET - ALIGN_F_START) * t;
    } else {
        s_ol_freq = 0.0f;                        /* 停住，让转子稳定到磁场方向 */
    }

    if (s_align_cnt < total) {
        return;
    }

    {
        float moved = fabsf(s_mech_angle - s_align_mech0);

        if (moved < ALIGN_MOVE_MIN) {
            if (s_align_retry < 2u) {
                s_align_retry++;
                s_align_vd *= 1.5f;
                if (s_align_vd > 6.0f) {
                    s_align_vd = 6.0f;
                }
                s_align_cnt   = 0u;
                s_theta_ol    = 0.0f;
                s_align_mech0 = s_mech_angle;
                log_printf("ALIGN retry %u: moved %d mrad, Vd=%d mV\r\n",
                           (unsigned)s_align_retry, (int)(moved * 1000.0f),
                           (int)(s_align_vd * 1000.0f));
            } else {
                log_printf("ALIGN FAILED: rotor did not follow\r\n");
                s_state = ST_IDLE;
            }
            return;
        }

        /* 成功：磁场停在 theta_ol，转子 d 轴也在 theta_ol
         *      theta_e = mech * 7 - offset  ->  offset = mech*7 - theta_ol */
        s_mech_at_align = s_mech_angle;
        s_elec_offset   = foc_wrap_2pi(s_mech_at_align * (float)MOTOR_POLE_PAIRS
                                       - s_theta_ol);
        s_state = ST_IDLE;
        log_printf("align-done, offset=%d mrad, moved %d mrad\r\n",
                   (int)(s_elec_offset * 1000.0f), (int)(moved * 1000.0f));
    }
}

/* 状态机（1 kHz） */
static void foc_step_1khz(float dt)
{
    (void)dt;

    switch (s_state) {

    case ST_ALIGN:
        align_step_1khz();
        break;

    case ST_OPENLOOP:
        s_ol_cnt++;
        if (s_ol_cnt < OL_RAMP_MS) {
            float t = (float)s_ol_cnt / (float)OL_RAMP_MS;
            s_ol_freq = OL_F_START + (OL_F_TARGET - OL_F_START) * t;
        } else {
            s_ol_freq = OL_F_TARGET;
        }
        if (s_ol_cnt >= OL_TIMEOUT_MS) {
            s_state = ST_IDLE;
            log_printf("STATE: STOP (openloop timeout)\r\n");
        }
        break;

    case ST_IDENT:
        s_id_ms++;
        switch (s_id_step) {
        case 0:     /* 对齐：把转子吸到电角度 0 */
            s_ident_vd = IDENT_V_ALIGN;
            if (s_id_ms >= IDENT_ALIGN_MS) {
                s_mech_at_align = s_mech_angle;
                s_elec_offset   = foc_wrap_2pi(s_mech_at_align * (float)MOTOR_POLE_PAIRS);
                s_id_step = 1u;
                s_id_ms   = 0u;
                s_id_acc  = 0.0f;
                s_id_n    = 0u;
            }
            break;

        case 1:     /* Rs：单点法，V=0.5 V 稳定后平均 500 点 */
            s_ident_vd = IDENT_V_RS;
            if (s_id_ms >= IDENT_SETTLE_MS) {
                s_id_acc += s_id;
                s_id_n++;
                if (s_id_n >= IDENT_N) {
                    float i = s_id_acc / (float)s_id_n;
                    if (fabsf(i) > 0.02f) {
                        s_id_rs = fabsf(IDENT_V_RS / i);
                    } else {
                        s_id_rs = 0.0f;
                    }
                    log_printf("MOTOR PARAM: V=%d mV  I=%d mA  Rs=%d mOhm\r\n",
                               (int)(IDENT_V_RS * 1000.0f), (int)(i * 1000.0f),
                               (int)(s_id_rs * 1000.0f));
                    s_id_step = 3u;
                }
            }
            break;

        case 3:
            s_ident_vd = 0.0f;
            s_state = ST_IDLE;
            break;

        default:
            break;
        }
        break;

    case ST_TORQUE:
    case ST_VELOCITY:
    case ST_POSITION:
        s_ctrl.vel_meas = s_mech_vel;
        s_ctrl.pos_meas = s_mech_angle;
        s_ctrl.theta_e  = s_theta_e;
        if (s_ctrl.mode != FOC_MODE_STOP) {
            foc_ctrl_outer_loops(&s_ctrl, dt);
        }
        break;

    case ST_FAULT:
        s_fault_ticks++;
        if (s_fault_ticks > 2000u) {
            s_fault_ticks = 0u;
            s_state = ST_IDLE;
        }
        break;

    case ST_IDLE:
    default:
        break;
    }
}

/* ------------------------------------------------------------------ */
/* 多圈位置保存                                                        */
/* ------------------------------------------------------------------ */

static uint8_t foc_save_position(void)
{
    uint8_t  buf[16];
    uint32_t crc;
    union { float f; uint32_t u; } cv;

    cv.f = s_mech_angle;

    buf[0] = (uint8_t)(POS_SAVE_MAGIC & 0xFF);
    buf[1] = (uint8_t)((POS_SAVE_MAGIC >> 8) & 0xFF);
    buf[2] = (uint8_t)((POS_SAVE_MAGIC >> 16) & 0xFF);
    buf[3] = (uint8_t)((POS_SAVE_MAGIC >> 24) & 0xFF);
    buf[4] = (uint8_t)(cv.u & 0xFF);
    buf[5] = (uint8_t)((cv.u >> 8) & 0xFF);
    buf[6] = (uint8_t)((cv.u >> 16) & 0xFF);
    buf[7] = (uint8_t)((cv.u >> 24) & 0xFF);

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

    if (cv.f > -628.3f && cv.f < 628.3f) {
        s_mech_angle = cv.f;
        log_printf("POS restored: %d mrad\r\n", (int)(s_mech_angle * 1000.0f));
    }
}

/* ------------------------------------------------------------------ */
/* 命令解析                                                            */
/* ------------------------------------------------------------------ */

static int s_rx_len;
static char s_rxbuf[32];

static void handle_command(const char *cmd)
{
    char c = cmd[0];
    float v = (float)atof(&cmd[1]);

    switch (c) {
    case 'h': case 'H':
        log_printf("-------- FOC SERVO COMMANDS --------\r\n");
        log_printf("  A       align\r\n");
        log_printf("  O       open loop (ramp 0.5->3 Hz)\r\n");
        log_printf("  S       stop\r\n");
        log_printf("  I       identify Rs (d-axis DC)\r\n");
        log_printf("  T<A>    torque mode, target Iq [A]\r\n");
        log_printf("  V<r/s>  speed mode, target [rad/s]\r\n");
        log_printf("  P<rad>  position mode, absolute target [rad]\r\n");
        log_printf("  R<turn> relative move [turns]\r\n");
        log_printf("  G<kp>,<ki>  set position PI (milli)\r\n");
        log_printf("  K<kp>,<ki>  set speed PI (milli)\r\n");
        log_printf("  F<ms>   telemetry period (10..2000)\r\n");
        log_printf("  Z<off>  set electrical offset [mrad]\r\n");
        log_printf("  W       save multi-turn position\r\n");
        log_printf("  N       zero position\r\n");
        log_printf("  D       hardware self test\r\n");
        log_printf("------------------------------------\r\n");
        break;

    case 'a': case 'A':
        enter_align();
        break;

    case 'o': case 'O':
        enter_openloop();
        break;

    case 's': case 'S':
        enter_idle();
        break;

    case 'i': case 'I':
        ident_begin();
        break;

    case 't': case 'T':
        enter_torque(v);
        break;

    case 'v': case 'V':
        enter_velocity(v);
        break;

    case 'p': case 'P':
        enter_position(v);
        break;

    case 'r': case 'R':
    {
        float turns = v;
        if (turns > 50.0f)  { turns = 50.0f;  }
        if (turns < -50.0f) { turns = -50.0f; }
        enter_position(s_mech_angle + turns * FOC_2PI);
        break;
    }

    case 'g': case 'G':
    {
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
        int ms = atoi(&cmd[1]);
        if (ms < 10)   { ms = 10;   }
        if (ms > 2000) { ms = 2000; }
        s_telemetry_ms = (uint32_t)ms;
        log_printf("OK   telemetry %d ms\r\n", ms);
        break;
    }

    case 'z': case 'Z':
        s_elec_offset = foc_wrap_2pi(v / 1000.0f);
        log_printf("OFFSET = %d mrad\r\n", (int)(s_elec_offset * 1000.0f));
        break;

    case 'w': case 'W':
        if (foc_save_position() == 0U) {
            log_printf("POS saved: %d mrad\r\n", (int)(s_mech_angle * 1000.0f));
        } else {
            log_printf("ERR: save failed\r\n");
        }
        break;

    case 'n': case 'N':
        /* 位置清零时必须同步平移 offset，否则会把对齐算出的电角度偏置抹掉
         * （theta_e = mech*7 - offset；mech 清零后 offset 也要减掉 mech*7）
         * 否则位置/速度环全部失效，电机不动。 */
        s_elec_offset = foc_wrap_2pi(s_elec_offset
                                     - s_mech_angle * (float)MOTOR_POLE_PAIRS);
        s_mech_angle  = 0.0f;
        s_mech_vel    = 0.0f;
        s_ctrl.target_pos = 0.0f;
        (void)foc_save_position();
        log_printf("POS zeroed\r\n");
        break;

    case 'd': case 'D':
    {
        int16_t cnt = (int16_t)TIM3->CNT;

        log_printf("--- HW SELF TEST ---\r\n");
        log_printf("ADC : RAW=%u,%u,%u (zero=%u) TO=%lu\r\n",
                   (unsigned)s_raw[0], (unsigned)s_raw[1], (unsigned)s_raw[2],
                   (unsigned)CS_ZERO_COUNT, (unsigned long)s_adc_timeout);
        log_printf("      zero1=%u zero2=%u zero3=%u\r\n",
                   (unsigned)s_zero[0], (unsigned)s_zero[1], (unsigned)s_zero[2]);
        log_printf("PWM : MOE=%u BKE=%u CCR=%u,%u,%u\r\n",
                   (unsigned)((TIM1->BDTR & TIM_BDTR_MOE) ? 1u : 0u),
                   (unsigned)((TIM1->BDTR & TIM_BDTR_BKE) ? 1u : 0u),
                   (unsigned)s_ccr[0], (unsigned)s_ccr[1], (unsigned)s_ccr[2]);
        log_printf("GPIO: MODER=0x%08lX AFR=0x%08lX\r\n",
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

    case 'q': case 'Q':
        log_printf("POS kp=%d ki=%d  VEL kp=%d ki=%d  ID kp=%d ki=%d  IQ kp=%d ki=%d (milli)\r\n",
                   (int)(s_ctrl.pi_pos.kp * 1000.0f), (int)(s_ctrl.pi_pos.ki * 1000.0f),
                   (int)(s_ctrl.pi_vel.kp * 1000.0f), (int)(s_ctrl.pi_vel.ki * 1000.0f),
                   (int)(s_ctrl.pi_id.kp * 1000.0f), (int)(s_ctrl.pi_id.ki * 1000.0f),
                   (int)(s_ctrl.pi_iq.kp * 1000.0f), (int)(s_ctrl.pi_iq.ki * 1000.0f));
        break;

    default:
        log_printf("ERR: unknown command '%c' (H for help)\r\n", c);
        break;
    }
}

/* 由 bsp_proto 调用：非二进制帧的字节 -> 文本命令行 */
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

/* 二进制协议命令处理 */
uint8_t proto_handle_cmd(uint8_t cmd, const uint8_t *in, uint8_t in_len,
                         uint8_t *out, uint8_t *out_len)
{
    *out_len = 0;

    switch (cmd) {
    case PROTO_CMD_PING:
        out[0] = 0x03;      /* 固件版本主 */
        out[1] = 0x00;      /* 次 */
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
        { float v; memcpy(&v, in, 4); enter_position(v); }
        return PROTO_OK;

    case PROTO_CMD_SET_VEL:
        if (in_len < 4) { return PROTO_ERR_ARG; }
        { float v; memcpy(&v, in, 4); enter_velocity(v); }
        return PROTO_OK;

    case PROTO_CMD_SET_TORQUE:
        if (in_len < 4) { return PROTO_ERR_ARG; }
        { float v; memcpy(&v, in, 4); enter_torque(v); }
        return PROTO_OK;

    case PROTO_CMD_STOP:
        enter_idle();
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
        enter_idle();
        canopen_clear_fault();
        return PROTO_OK;

    case PROTO_CMD_RESET_POS:
        s_mech_angle = 0.0f;
        s_elec_offset = 0.0f;
        s_ctrl.target_pos = 0.0f;
        return PROTO_OK;

    case PROTO_CMD_SAVE_PARAMS:
        return (foc_save_position() == 0U) ? PROTO_OK : PROTO_ERR_STATE;

    default:
        return PROTO_ERR_CMD;
    }
}

/* ------------------------------------------------------------------ */
/* 串口字节处理                                                        */
/* ------------------------------------------------------------------ */

/* CANopen -> FOC 联动
 * CiA402 进入 Operation Enabled 后，把 0x607A/0x60FF/0x6071 的目标值
 * 按 0x6060 的模式（CSP=8 / CSV=9 / CST=10）送给 FOC 状态机。
 * 之前 V2/V3 只调 canopen_process()/canopen_set_actual()，目标值从未被消费，
 * 所以 CANopen 只能看不能控。 */
static uint8_t s_can_driving;

static void canopen_link(void)
{
    if (canopen_cia402_state() != CIA402_OP_ENABLED) {
        if (s_can_driving) {
            s_can_driving = 0u;
            enter_idle();
        }
        return;
    }

    s_can_driving = 1u;

    switch (canopen_get_mode()) {
    case CIA402_MODE_CSP:
        if (s_state != ST_POSITION) {
            enter_position(canopen_get_target_pos());
        } else {
            s_ctrl.target_pos = foc_clampf(canopen_get_target_pos(),
                                           s_soft_min, s_soft_max);
        }
        break;

    case CIA402_MODE_CSV:
        if (s_state != ST_VELOCITY) {
            enter_velocity(canopen_get_target_vel());
        } else {
            s_ctrl.target_vel = canopen_get_target_vel();
        }
        break;

    case CIA402_MODE_CST:
        if (s_state != ST_TORQUE) {
            enter_torque(canopen_get_target_torque());
        } else {
            s_ctrl.target_iq = foc_clampf(canopen_get_target_torque(),
                                          -s_ctrl.i_limit, s_ctrl.i_limit);
        }
        break;

    default:
        break;
    }
}

static void poll_uart(void)
{
    proto_poll();
}

/* ------------------------------------------------------------------ */
/* 遥测                                                                */
/* ------------------------------------------------------------------ */

static void telemetry(void)
{
    uint32_t now = s_isr_count / ISR_DIV_1KHZ;
    float ang_deg = s_theta_e * 180.0f / FOC_PI;
    static uint32_t last_cnt;
    static uint32_t last_ms;
    uint32_t rate_khz = 0u;

    if ((now - s_last_telemetry) < s_telemetry_ms) {
        return;
    }
    s_last_telemetry = now;

    /* ADC 频率 = 两次采样之间的中断计数差 / 时间差 */
    if (now > last_ms) {
        rate_khz = (s_isr_count - last_cnt) / (now - last_ms);
    }
    last_cnt = s_isr_count;
    last_ms  = now;

    log_printf("Torque=%4dmA Ang=%3d Pos=%7d State=%s Cur=%4d,%4d,%4d mA "
               "ADC=%lukHz RAW=%u,%u,%u CO=rx%lu/tx%lu/sdo%lu/pdo%lu/nmt%u TO=%lu "
               "TIQ=%dmA VQ=%dmV\r\n",
               (int)(s_iq * 1000.0f), (int)ang_deg,
               (int)(s_mech_angle * 1000.0f), state_name(s_state),
               (int)(s_ia * 1000.0f), (int)(s_ib * 1000.0f), (int)(s_ic * 1000.0f),
               (unsigned long)rate_khz,
               (unsigned)s_raw[0], (unsigned)s_raw[1], (unsigned)s_raw[2],
               (unsigned long)canopen_rx_count(), (unsigned long)canopen_tx_count(),
               (unsigned long)canopen_sdo_count(), (unsigned long)canopen_pdo_count(),
               (unsigned)canopen_nmt_state(),
               (unsigned long)s_adc_timeout,
               (int)(s_ctrl.target_iq * 1000.0f),
               (int)(s_ctrl.vq * 1000.0f));
}

/* ------------------------------------------------------------------ */
/* 对外接口                                                            */
/* ------------------------------------------------------------------ */

void FocApp_Init(void)
{
    int cal;
    int retry;

    en_init();
    uart2_init();

    log_printf("\r\n\r\n");
    log_printf("==============================================\r\n");
    log_printf("  BLDC FOC 3-LOOP SERVO DRIVER  (V3)\r\n");
    log_printf("==============================================\r\n");

    tim1_pwm_init();
    tim3_encoder_init();
    adc1_init();
    foc_ctrl_init(&s_ctrl);
    canopen_init(1);
    proto_init();

    output_zero();
    HAL_TIM_PWM_Start(&s_htim1, TIM_CHANNEL_1);
    HAL_TIM_PWM_Start(&s_htim1, TIM_CHANNEL_2);
    HAL_TIM_PWM_Start(&s_htim1, TIM_CHANNEL_3);
    /* 互补下管 PWM（PD6010B 需要 6 路） */
    HAL_TIMEx_PWMN_Start(&s_htim1, TIM_CHANNEL_1);
    HAL_TIMEx_PWMN_Start(&s_htim1, TIM_CHANNEL_2);
    HAL_TIMEx_PWMN_Start(&s_htim1, TIM_CHANNEL_3);

    /* PB12 是 TIM1_BKIN，悬空时可能被拉低触发硬件刹车清掉 MOE。
     * 把 break 功能关掉（BKE=0），否则会出现"PWM 引脚正常、但电机没有电流"。 */
    TIM1->BDTR &= ~TIM_BDTR_BKE;

    __HAL_TIM_MOE_ENABLE(&s_htim1);

    HAL_TIM_Encoder_Start(&s_htim3, TIM_CHANNEL_ALL);

    log_printf("PWM : TIM1 20 kHz center-aligned\r\n");
    log_printf("ENC : TIM3 x4, PPR=%u\r\n", (unsigned)ENC_PPR);
    log_printf("ADC : IN10/11/12, 20 kHz\r\n");
    log_printf("----------------------------------------------\r\n");

    /* 零点校准（12V 可能比 MCU 后上电，重试 12 次） */
    cal = -1;
    for (retry = 0; retry < 12; retry++) {
        cal = cs_calibrate();
        if (cal == 0) {
            break;
        }
        if (retry == 0) {
            log_printf("!! zero cal failed - waiting for the 12V supply...\r\n");
        }
        HAL_IWDG_Refresh(&hiwdg);
        HAL_Delay(500);
        HAL_IWDG_Refresh(&hiwdg);
    }

    if (cal != 0) {
        log_printf("!! zero cal give up - check 12V supply and CS wiring\r\n");
        s_state = ST_FAULT;
        return;
    }

    log_printf("CS1 zero = %u  CS2 = %u  CS3 = %u\r\n",
               (unsigned)s_zero[0], (unsigned)s_zero[1], (unsigned)s_zero[2]);

    s_enc_last  = (int16_t)TIM3->CNT;
    s_mech_angle = 0.0f;
    s_mech_vel   = 0.0f;
    s_telemetry_ms = 250u;
    s_enc_angle_prev = 0.0f;
    s_theta_e    = 0.0f;
    s_theta_ol   = 0.0f;
    s_state      = ST_IDLE;

    foc_load_position();
    s_enc_angle_prev = s_mech_angle;

    log_printf("----------------------------------------------\r\n");
    log_printf("READY. Send H for the command list.\r\n");
    log_printf("----------------------------------------------\r\n");

    s_last_step = 0u;
    s_last_telemetry = 0u;

    /* 校准完成：清掉残留标志，打开 TIM1 更新中断，20 kHz 电流环开始跑 */
    __HAL_TIM_CLEAR_FLAG(&s_htim1, TIM_FLAG_UPDATE);
    __HAL_TIM_ENABLE_IT(&s_htim1, TIM_IT_UPDATE);
}

/* 故障打印（定义在后面） */
void FocApp_FaultPrint(void);

/* 任务入口：等 20 kHz 中断通知，收到后执行 1 kHz 任务 */
void FocApp_Task(void *arg)
{
    (void)arg;

    s_foc_task = xTaskGetCurrentTaskHandle();

    for (;;) {
        ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
        FocApp_Loop();
    }
}

/* 1 kHz 控制步 + 串口 + 遥测（在主任务里每 1ms 调用一次） */
void FocApp_Loop(void)
{
    uint32_t now;
    float dt;

    poll_uart();

    FocApp_FaultPrint();

    if (s_tick_1khz) {
        s_tick_1khz = 0u;

        now = s_isr_count;
        dt = (float)(now - s_last_step) * (1.0f / 20000.0f);
        s_last_step = now;
        if (dt <= 0.0f || dt > 0.05f) {
            dt = 0.001f;
        }

        encoder_update(dt);
        foc_step_1khz(dt);

        s_ctrl.vel_meas = s_mech_vel;
        s_ctrl.pos_meas = s_mech_angle;

        canopen_process();
        canopen_set_actual(s_mech_angle, s_mech_vel, s_iq);
        canopen_link();
    }

    telemetry();
}

/* 打印故障消息（在 1 kHz 任务里调用，避免 ISR 里 printf） */
void FocApp_FaultPrint(void)
{
    if (s_fault_msg != 0u) {
        s_fault_msg = 0u;
        log_printf("FAULT: over current\r\n");
    }
}
