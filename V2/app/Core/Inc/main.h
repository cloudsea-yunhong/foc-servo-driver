/* main.h App 公共声明 */
#ifndef __MAIN_H
#define __MAIN_H

#ifdef __cplusplus
extern "C" {
#endif

#include "stm32f4xx_hal.h"

#ifdef APP_B_BUILD
#define APP_START_ADDR          0x08040000UL
#else
#define APP_START_ADDR          0x08010000UL
#endif
#define DBG_BAUDRATE            115200U

/* 调试串口改用 FOC 的 USART2（PA2/PA3）
 * 原因：USART1 的 PA9/PA10 在 FOC 里是 TIM1_CH2/CH3 PWM，不能占用 */
extern CAN_HandleTypeDef  hcan1;
extern IWDG_HandleTypeDef hiwdg;

void Error_Handler(void);
void SystemClock_Config(void);
uint8_t app_confirm_boot(void);

#ifdef __cplusplus
}
#endif

#endif

