/* app_tasks.c - App 侧 FreeRTOS 任务 */
#include "FreeRTOS.h"
#include "task.h"

#include "main.h"
#include "app_tasks.h"
#include "app_uds.h"
#include "bsp_uart.h"
#include "project_config.h"
#include "focapp.h"

/* FOC 任务优先级最高（5），因为它是硬实时：1 kHz 控制步不能等
 * configMAX_PRIORITIES = 7，所以 0..6 合法 */
#define APP_TASK_STACK_FOC   512U
#define APP_TASK_STACK_UDS   1024U
#define APP_TASK_STACK_APP   512U
#define APP_TASK_STACK_WDG   256U

#define APP_TASK_PRIO_FOC    5U
#define APP_TASK_PRIO_UDS    4U
#define APP_TASK_PRIO_APP    3U
#define APP_TASK_PRIO_WDG    2U

static volatile uint32_t s_uds_beat;
static volatile uint32_t s_app_beat;

volatile uint8_t g_rtos_running;
volatile uint32_t g_uds_loops;
volatile uint32_t g_uds_rx_ok;

static void app_uds_task(void *arg)
{
    (void)arg;
    for (;;) {
        g_uds_loops++;
        app_uds_poll();
        s_uds_beat++;
        /* 防止连续收帧时高优先级任务饿死应用/看门狗任务 */
        vTaskDelay(1U);
    }
}

static void app_main_task(void *arg)
{
    uint32_t start = HAL_GetTick();
    uint32_t last_led = 0U;
    uint32_t last_confirm = 0U;
    uint8_t confirmed = 0U;

    (void)arg;

    for (;;) {
#ifndef APP_SKIP_CONFIRM
        if ((confirmed == 0U) &&
            ((HAL_GetTick() - start) > BOOT_CONFIRM_DELAY_MS) &&
            ((HAL_GetTick() - last_confirm) > 2000U)) {
            last_confirm = HAL_GetTick();
            if (app_confirm_boot() == 0U) {
                confirmed = 1U;
                bsp_uart_printf("[应用] 启动确认成功\r\n");
            }
        }
#endif
        if ((HAL_GetTick() - last_led) >= 500U) {
            last_led = HAL_GetTick();
            HAL_GPIO_TogglePin(GPIOA, GPIO_PIN_1);
        }

        s_app_beat++;
        vTaskDelay(pdMS_TO_TICKS(20U));
    }
}

static void app_wdg_task(void *arg)
{
    uint32_t last_uds = 0U;
    uint32_t last_app = 0U;

    (void)arg;

    for (;;) {
        vTaskDelay(pdMS_TO_TICKS(500U));

        /* 喂狗条件：只要求仍在运行的任务有推进。
         *
         * 原来的条件是「uds 和 app 两个任务都有推进」，
         * 但集成 CANopen 时 UDS 任务已被删除，s_uds_beat 永远不涨
         * -> 条件恒假 -> 看门狗永远喂不上
         * -> 板子每 ~2 秒被 IWDG 复位一次
         * （现象：位置定时跳回 0、开环刚转就停、FLT 规律闪）。
         * 现在只检查 app 任务的推进，UDS 一项去掉。 */
        (void)last_uds;
        if (s_app_beat != last_app) {
            HAL_IWDG_Refresh(&hiwdg);
        }
        last_app = s_app_beat;
    }
}

void vApplicationStackOverflowHook(TaskHandle_t xTask, char *pcTaskName)
{
    (void)xTask;
    (void)pcTaskName;
    taskDISABLE_INTERRUPTS();
    for (;;) {
    }
}

void app_tasks_start(void)
{
    BaseType_t ret;

    /* FOC：最高优先级，由 TIM1 中断的任务通知驱动，1 kHz 控制步 */
    ret = xTaskCreate(FocApp_Task, "foc", APP_TASK_STACK_FOC, NULL,
                      APP_TASK_PRIO_FOC, NULL);
    configASSERT(ret == pdPASS);

    /* UDS 任务已停用：它通过 isotp.c 的 bsp_can_recv() 抢走 CAN 队列里的
     * 全部帧，导致 CANopen 从站一帧都收不到（表现为 rx=0，而硬件已 ACK）。
     * CANopen 由 FocApp_Task 的 1 kHz 分支统一处理。 */
    (void)0;
    configASSERT(ret == pdPASS);

    ret = xTaskCreate(app_main_task, "app", APP_TASK_STACK_APP, NULL,
                      APP_TASK_PRIO_APP, NULL);
    configASSERT(ret == pdPASS);

    ret = xTaskCreate(app_wdg_task, "wdg", APP_TASK_STACK_WDG, NULL,
                      APP_TASK_PRIO_WDG, NULL);
    configASSERT(ret == pdPASS);

    g_rtos_running = 1U;
    vTaskStartScheduler();

    /* 正常不会到这里：堆不够/调度器启动失败 */
    for (;;) {
        HAL_IWDG_Refresh(&hiwdg);
    }
}
