/* main.c App 入口 向量表、心跳、启动确认、诊断与交权 */
/* USER CODE BEGIN Header */
/**
  ******************************************************************************
  * @file    main.c
  * @brief   Main program body
  ******************************************************************************
  * @attention
  *
  * Copyright (c) 2026 STMicroelectronics.
  * All rights reserved.
  *
  * This software is licensed under terms that can be found in the LICENSE file
  * in the root directory of this software component.
  * If no LICENSE file comes with this software, it is provided AS-IS.
  *
  ******************************************************************************
  */
/* USER CODE END Header */

/* Includes ------------------------------------------------------------------*/
#include "main.h"
#include "project_config.h"
#include "bsp_uart.h"
#include "bsp_can.h"
#include "app_uds.h"
#include "app_boot.h"
#include "params.h"
#include "app_tasks.h"
#include "focapp.h"

/* USER CODE BEGIN Includes */

/* USER CODE END Includes */

/* Private includes ----------------------------------------------------------*/
/* USER CODE BEGIN Includes */

/* USER CODE END Includes */

/* Private variables ---------------------------------------------------------*/
/* USER CODE BEGIN PV */

/* 注意：不再有 huart1，调试串口改用 FOC 的 USART2（PA2/PA3），
 * 因为 PA9/PA10 在 FOC 工程里是 TIM1_CH2/CH3 的 PWM 输出 */
CAN_HandleTypeDef  hcan1;
IWDG_HandleTypeDef hiwdg;

/* USER CODE END PV */

/* Private function prototypes -----------------------------------------------*/
/* USER CODE BEGIN PFP */

static void MX_GPIO_Init(void);
static void app_iwdg_init(void);

/* USER CODE END PFP */

/* USER CODE BEGIN 0 */

/* USER CODE END 0 */

int main(void)
{
    /* Bootloader 跳转前关了全局中断，这里要第一时间打开 */
    __enable_irq();
    /* USER CODE BEGIN 1 */

    /* USER CODE END 1 */

    /* MCU Configuration--------------------------------------------------------*/

    /* Reset of all peripherals, Initializes the Flash interface and the Systick. */
    /* 必须在任何外设初始化前设好 VTOR */
    SCB->VTOR = APP_START_ADDR;
    __DSB();
    __ISB();

    HAL_Init();


    /* USER CODE BEGIN Init */

    /* USER CODE END Init */

    /* Configure the system clock */
    SystemClock_Config();


    /* USER CODE BEGIN SysInit */

    /* USER CODE END SysInit */

    /* Initialize all configured peripherals */
    MX_GPIO_Init();

    app_iwdg_init();

    params_init();


    /* USER CODE BEGIN 2 */

    /* FOC 外设初始化：USART2 / TIM1 PWM / TIM3 编码器 / ADC1 / 零点校准
     * 必须在 bsp_uart_printf 之前，否则串口还没配好 */
    FocApp_Init();


    /* USER CODE END 2 */

    /* Infinite loop */
    /* USER CODE BEGIN WHILE */

    bsp_uart_printf("\r\n=== 应用程序 V1.2.3 @ 0x%08lX ===\r\n",
                    (unsigned long)APP_START_ADDR);
    bsp_uart_printf("[应用] 向量表 = 0x%08lX\r\n", (unsigned long)SCB->VTOR);

    bsp_can_init();

    /* app_uds_init();  —— 已由 CANopen 取代，避免和它抢 CAN 帧 */

    /* 创建 FOC/UDS/应用/看门狗四个任务并启动调度器；不会返回 */
    app_tasks_start();


    /* USER CODE END WHILE */

    /* USER CODE BEGIN 3 */
    while (1) {
    }
    /* USER CODE END 3 */
}

static void app_iwdg_init(void)
{
    hiwdg.Instance       = IWDG;
    hiwdg.Init.Prescaler = IWDG_PRESCALER_64;
    hiwdg.Init.Reload    = 1000U;
    (void)HAL_IWDG_Init(&hiwdg);
}

uint8_t app_confirm_boot(void)
{
    BootParam p;

    if (params_get(&p) != 0U) {
        return 1U;
    }
    if ((p.boot_count == 0U) && (p.slot_valid[p.active_slot] == SLOT_CONFIRMED)) {
        return 0U;
    }
    p.boot_count = 0U;
    p.slot_valid[p.active_slot] = SLOT_CONFIRMED;
    /* 别动 app_size 和 app_crc32 那是 Bootloader 用来校验的 */
    return params_set(&p);
}

void SystemClock_Config(void)
{
    RCC_OscInitTypeDef osc = {0};
    RCC_ClkInitTypeDef clk = {0};

    __HAL_RCC_PWR_CLK_ENABLE();
    __HAL_PWR_VOLTAGESCALING_CONFIG(PWR_REGULATOR_VOLTAGE_SCALE1);

    osc.OscillatorType = RCC_OSCILLATORTYPE_HSE;
    osc.HSEState       = RCC_HSE_ON;
    osc.PLL.PLLState   = RCC_PLL_ON;
    osc.PLL.PLLSource  = RCC_PLLSOURCE_HSE;
    osc.PLL.PLLM       = 8;
    osc.PLL.PLLN       = 336;
    osc.PLL.PLLP       = RCC_PLLP_DIV2;
    osc.PLL.PLLQ       = 7;
    if (HAL_RCC_OscConfig(&osc) != HAL_OK) {
        Error_Handler();
    }

    clk.ClockType      = RCC_CLOCKTYPE_HCLK | RCC_CLOCKTYPE_SYSCLK
                       | RCC_CLOCKTYPE_PCLK1 | RCC_CLOCKTYPE_PCLK2;
    clk.SYSCLKSource   = RCC_SYSCLKSOURCE_PLLCLK;
    clk.AHBCLKDivider  = RCC_SYSCLK_DIV1;
    clk.APB1CLKDivider = RCC_HCLK_DIV4;
    clk.APB2CLKDivider = RCC_HCLK_DIV2;
    if (HAL_RCC_ClockConfig(&clk, FLASH_LATENCY_5) != HAL_OK) {
        Error_Handler();
    }
}

static void MX_GPIO_Init(void)
{
    GPIO_InitTypeDef gpio = {0};

    /* USER CODE BEGIN MX_GPIO_Init_1 */

    /* USER CODE END MX_GPIO_Init_1 */

    /* GPIO Ports Clock Enable */
    __HAL_RCC_GPIOA_CLK_ENABLE();
    __HAL_RCC_GPIOB_CLK_ENABLE();
    __HAL_RCC_GPIOC_CLK_ENABLE();

    /* LED_RUN 在 PA1：PA1-510R-LED-3V3，低电平点亮 */
    HAL_GPIO_WritePin(GPIOA, GPIO_PIN_1, GPIO_PIN_SET);
    gpio.Pin   = GPIO_PIN_1;
    gpio.Mode  = GPIO_MODE_OUTPUT_PP;
    gpio.Pull  = GPIO_NOPULL;
    gpio.Speed = GPIO_SPEED_FREQ_LOW;
    HAL_GPIO_Init(GPIOA, &gpio);
    /* USER CODE BEGIN MX_GPIO_Init_2 */

    /* USER CODE END MX_GPIO_Init_2 */
}

/* 注意：不再提供 HAL_UART_MspInit
 * USART2 的 GPIO 由 focapp.c 的 uart2_init() 直接配置，
 * 因为 FOC 用的是自己的串口实现（环形缓冲 + TXE 中断） */

void HAL_CAN_MspInit(CAN_HandleTypeDef *hcan)
{
    GPIO_InitTypeDef gpio = {0};
    /* USER CODE BEGIN CAN1_MspInit 0 */

    /* USER CODE END CAN1_MspInit 0 */
    if (hcan->Instance != CAN1) {
        return;
    }
    /* Peripheral clock enable */
    __HAL_RCC_CAN1_CLK_ENABLE();
    __HAL_RCC_GPIOA_CLK_ENABLE();

    /* CAN1 GPIO Configuration: PA11 = CAN1_RX, PA12 = CAN1_TX (AF9) */
    gpio.Pin       = GPIO_PIN_11 | GPIO_PIN_12;
    gpio.Mode      = GPIO_MODE_AF_PP;
    gpio.Pull      = GPIO_NOPULL;
    gpio.Speed     = GPIO_SPEED_FREQ_VERY_HIGH;
    gpio.Alternate = GPIO_AF9_CAN1;
    HAL_GPIO_Init(GPIOA, &gpio);

    /* 优先级 6：必须 >= configLIBRARY_MAX_SYSCALL_INTERRUPT_PRIORITY(5)，
     * 且要低于 FOC 的 TIM1(5)，避免 CAN 打断 20 kHz 控制环 */
    HAL_NVIC_SetPriority(CAN1_RX0_IRQn, 6U, 0U);
    HAL_NVIC_EnableIRQ(CAN1_RX0_IRQn);
    HAL_NVIC_SetPriority(CAN1_SCE_IRQn, 6U, 0U);
    HAL_NVIC_EnableIRQ(CAN1_SCE_IRQn);
    /* USER CODE BEGIN CAN1_MspInit 1 */

    /* USER CODE END CAN1_MspInit 1 */
}

void Error_Handler(void)
{
    /* USER CODE BEGIN Error_Handler_Debug */

    __disable_irq();
    for (volatile uint32_t i = 0U; i < 2000000U; i++) {
        __NOP();
    }
    NVIC_SystemReset();
    /* USER CODE END Error_Handler_Debug */
}


