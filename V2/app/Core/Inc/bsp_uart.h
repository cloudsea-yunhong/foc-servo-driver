/* bsp_uart.h 调试串口 阻塞发送够用 */
#ifndef __BSP_UART_H
#define __BSP_UART_H

#include <stdarg.h>
#include "main.h"

void bsp_uart_init(void);
void bsp_uart_printf(const char *fmt, ...);
void bsp_uart_write(const uint8_t *data, uint16_t len);
int  bsp_uart_read_byte(uint8_t *out);   /* 0=成功 1=无数据 */

#endif /* __BSP_UART_H */
