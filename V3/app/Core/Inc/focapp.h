/* focapp.h FOC 伺服驱动器对外接口 */
#ifndef __FOCAPP_H
#define __FOCAPP_H

#ifdef __cplusplus
extern "C" {
#endif

/** 外设初始化（TIM1 PWM / TIM3 编码器 / ADC1 / 串口 / 零点校准）
 *  必须在调度器启动之前调用 */
void FocApp_Init(void);

/** 主循环单步（一次迭代）：处理串口、跑 1 kHz 控制步、输出遥测
 *  原来在裸机 while(1) 里调用，现在由 FOC 任务每 1 ms 调一次 */
void FocApp_Loop(void);

/** FreeRTOS 任务入口：等 TIM1 中断通知后调用 FocApp_Loop()
 *  由 app_tasks.c 用 xTaskCreate 创建，优先级最高 */
void FocApp_Task(void *arg);

/** 把 n 个字节塞进 USART2 的 TX 环形缓冲（供 bsp_uart_printf 转发） */
void FocLogWrite(const char *s, int n);

#ifdef __cplusplus
}
#endif

#endif /* __FOCAPP_H */
