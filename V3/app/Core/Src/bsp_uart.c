/* bsp_uart.c 调试串口输出
 *
 * 合并后不复用 CAN App 原来自带的 USART1（PA9/PA10），
 * 因为那两个脚在 FOC 工程里是 TIM1_CH2/CH3 的 PWM 输出
 * 这里把格式化结果转发到 FOC 的 USART2 发送环形缓冲（非阻塞）
 */
#include "bsp_uart.h"
#include <stdio.h>
#include <string.h>

/* focapp.c 提供：把 n 个字节塞进 USART2 的 TX 环形缓冲 */
extern void FocLogWrite(const char *s, int n);

void bsp_uart_init(void)
{
    /* 串口由 FocApp_Init() 里的 uart2_init() 完成 */
}

void bsp_uart_printf(const char *fmt, ...)
{
    char buf[160];
    va_list ap;
    int len;

    va_start(ap, fmt);
    len = vsnprintf(buf, sizeof(buf), fmt, ap);
    va_end(ap);

    if (len <= 0) {
        return;
    }
    if (len > (int)sizeof(buf) - 1) {
        len = (int)sizeof(buf) - 1;
    }
    FocLogWrite(buf, len);
}

/* ---- 二进制协议用的字节级接口（由 focapp.c 提供） ---- */
extern int  FocUartReadByte(uint8_t *out);

void bsp_uart_write(const uint8_t *data, uint16_t len)
{
    if (data == NULL || len == 0u) {
        return;
    }
    FocLogWrite((const char *)data, (int)len);
}

int bsp_uart_read_byte(uint8_t *out)
{
    return FocUartReadByte(out);      /* 0=成功，1=无数据 */
}