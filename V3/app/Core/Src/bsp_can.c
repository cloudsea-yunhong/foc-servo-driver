/* bsp_can.c CAN1 驱动 500 kbps、过滤器、RTOS 队列接收、bus-off 恢复 */
#include "bsp_can.h"
#include "project_config.h"
#include "bsp_uart.h"
#include "FreeRTOS.h"
#include "queue.h"
#include "task.h"

extern CAN_HandleTypeDef hcan1;

#define CAN_RX_RING_SIZE        32U

static QueueHandle_t s_rx_queue;
static volatile uint32_t s_busoff_count;
static volatile uint32_t s_drop_count;
static volatile uint8_t s_busoff_flag;

volatile uint32_t g_can_isr_count;
volatile uint32_t g_can_q_ok;
volatile uint32_t g_can_q_drop;
volatile uint32_t g_can_dequeued;

void bsp_can_init(void)
{
    CAN_FilterTypeDef filter = {0};

    /* 关键：Bootloader 先跑过并初始化了 CAN，跳转过来时外设里还留着
     * 它的错误计数（TEC/REC）和错误被动状态HAL_CAN_Init 不会清这些，
     * 必须先对 CAN1 做一次外设级复位，否则 App 侧收不到任何帧 */
    __HAL_RCC_CAN1_FORCE_RESET();
    __HAL_RCC_CAN1_RELEASE_RESET();

    hcan1.Instance                  = CAN1;
    hcan1.Init.Prescaler            = 6U;
    hcan1.Init.TimeSeg1             = CAN_BS1_11TQ;
    hcan1.Init.TimeSeg2             = CAN_BS2_2TQ;
    hcan1.Init.SyncJumpWidth        = CAN_SJW_1TQ;
    hcan1.Init.TimeTriggeredMode    = DISABLE;
    /* 必须启用自动 bus-off 恢复：实测总线一旦因为终端电阻缺失/接触不良
     * 进入 bus-off（TEC/REC 到 255），DISABLE 时芯片永远卡死，只能断电复位。
     * ENABLE 后硬件会在 128×11 个隐性位后自动重新同步。 */
    hcan1.Init.AutoBusOff           = ENABLE;
    hcan1.Init.AutoWakeUp           = DISABLE;
    hcan1.Init.AutoRetransmission   = ENABLE;
    hcan1.Init.ReceiveFifoLocked    = DISABLE;
    hcan1.Init.TransmitFifoPriority = DISABLE;
    hcan1.Init.Mode                 = CAN_MODE_NORMAL;
    if (HAL_CAN_Init(&hcan1) != HAL_OK) {
        bsp_uart_printf("[CAN] 初始化失败\r\n");
        Error_Handler();
    }

    filter.FilterBank           = 0;
    filter.FilterMode           = CAN_FILTERMODE_IDMASK;
    filter.FilterScale          = CAN_FILTERSCALE_32BIT;
    /* 硬件滤波器先收全部，ID 过滤放在软件里做
     * 原因：按 STDID<<5 配 32 位掩码模式实测收不到 0x7E0（HAL 对该模式的
     * 位域解释与预期不一致），而 mask=0 能稳定收到。UDS 本来就要校验
     * 报文内容，这里再用 frame.id 判断一次即可，行为确定且不依赖滤波器细节 */
    filter.FilterIdHigh         = 0x0000U;
    filter.FilterIdLow          = 0x0000U;
    filter.FilterMaskIdHigh     = 0x0000U;
    filter.FilterMaskIdLow      = 0x0000U;
    filter.FilterFIFOAssignment = CAN_RX_FIFO0;
    filter.FilterActivation     = ENABLE;
    filter.SlaveStartFilterBank = 14U;
    if (HAL_CAN_ConfigFilter(&hcan1, &filter) != HAL_OK) {
        Error_Handler();
    }

    if (HAL_CAN_Start(&hcan1) != HAL_OK) {
        Error_Handler();
    }

    s_rx_queue = xQueueCreate(CAN_RX_RING_SIZE, sizeof(can_frame_t));
    configASSERT(s_rx_queue != NULL);

    if (HAL_CAN_ActivateNotification(&hcan1, CAN_IT_RX_FIFO0_MSG_PENDING
                                          | CAN_IT_BUSOFF
                                          | CAN_IT_ERROR_PASSIVE) != HAL_OK) {
        Error_Handler();
    }

    s_busoff_count = 0U;
    s_drop_count = 0U;
    s_busoff_flag = 0U;
    bsp_uart_printf("[CAN] 500 kbps，接收 ID 0x%03lX\r\n", (unsigned long)UDS_REQ_ID);
}

uint8_t bsp_can_send(uint32_t id, const uint8_t *data, uint8_t dlc)
{
    CAN_TxHeaderTypeDef tx = {0};
    uint32_t mailbox;
    uint32_t start = HAL_GetTick();

    if (dlc > 8U) {
        return 1U;
    }

    tx.StdId              = id;
    tx.ExtId              = 0U;
    tx.IDE                = CAN_ID_STD;
    tx.RTR                = CAN_RTR_DATA;
    tx.DLC                = dlc;
    tx.TransmitGlobalTime = DISABLE;

    while (HAL_CAN_GetTxMailboxesFreeLevel(&hcan1) == 0U) {
        if ((HAL_GetTick() - start) > 50U) {
            return 2U;
        }
        vTaskDelay(1U);
    }
    if (HAL_CAN_AddTxMessage(&hcan1, &tx, (uint8_t *)data, &mailbox) != HAL_OK) {
        return 3U;
    }
    return 0U;
}

uint8_t bsp_can_recv(can_frame_t *frame, uint32_t timeout_ms)
{
    TickType_t ticks;

    if (s_rx_queue == NULL) {
        return 1U;
    }
    ticks = (timeout_ms == 0U) ? 0U : pdMS_TO_TICKS(timeout_ms);
    if (xQueueReceive(s_rx_queue, frame, ticks) == pdPASS) {
        g_can_dequeued++;
        return 0U;
    }
    return 1U;
}

uint32_t bsp_can_busoff_count(void)
{
    return s_busoff_count;
}

void HAL_CAN_RxFifo0MsgPendingCallback(CAN_HandleTypeDef *hcan)
{
    CAN_RxHeaderTypeDef rx;
    can_frame_t frame;
    uint8_t data[8];
    BaseType_t woken = pdFALSE;

    if (hcan->Instance != CAN1 || s_rx_queue == NULL) {
        return;
    }
    if (HAL_CAN_GetRxMessage(hcan, CAN_RX_FIFO0, &rx, data) != HAL_OK) {
        return;
    }
    if (rx.IDE != CAN_ID_STD || rx.RTR != CAN_RTR_DATA) {
        return;
    }
    /* 注意：不能在这里按 ID 过滤。
     * 原实现只放行 UDS_REQ_ID(0x7E0)，结果 CANopen 的 0x601/0x080/0x000
     * 全被丢掉，表现为「心跳能发、但一帧都收不到」(rx=0)。
     * 硬件滤波器本来就是全通，这里全部入队，由上层（CANopen/UDS）按 ID 分流。 */

    frame.id  = rx.StdId;
    frame.dlc = (uint8_t)rx.DLC;
    for (uint8_t i = 0U; i < 8U; i++) {
        frame.data[i] = data[i];
    }
    g_can_isr_count++;
    if (xQueueSendFromISR(s_rx_queue, &frame, &woken) != pdPASS) {
        s_drop_count++;
        g_can_q_drop++;
    } else {
        g_can_q_ok++;
    }
    portYIELD_FROM_ISR(woken);
}

void HAL_CAN_ErrorCallback(CAN_HandleTypeDef *hcan)
{
    if (hcan->Instance != CAN1) {
        return;
    }
    if ((hcan->ErrorCode & HAL_CAN_ERROR_BOF) != 0U) {
        s_busoff_count++;
        s_busoff_flag = 1U;
    }
}

/* bus-off 恢复放主循环 手册推荐重新初始化 这里用 Start/Stop 省事
   别一检测到就狂重启 加 100 ms 间隔 */
void bsp_can_poll_recovery(void)
{
    static uint32_t last_ms = 0U;
    uint32_t now;

    if (s_busoff_flag == 0U) {
        return;
    }
    now = HAL_GetTick();
    if ((now - last_ms) < 100U) {
        return;
    }
    last_ms = now;
    s_busoff_flag = 0U;

    (void)HAL_CAN_Stop(&hcan1);
    (void)HAL_CAN_Start(&hcan1);
    (void)HAL_CAN_ActivateNotification(&hcan1, CAN_IT_RX_FIFO0_MSG_PENDING
                                            | CAN_IT_BUSOFF
                                            | CAN_IT_ERROR_PASSIVE);
    bsp_uart_printf("[CAN] 总线关闭已恢复 (%lu)\r\n",
                    (unsigned long)s_busoff_count);
}


/* ==================================================================== */
/* 主动轮询收帧                                                         */
/*                                                                      */
/* 为什么需要：实测 CAN1 的 IER 落到 0x00000000（接收中断使能位全 0），   */
/* 中断回调永远不触发，RX 队列一直空，表现为「能发心跳、但一帧都收不到」。*/
/* 与其依赖中断使能，不如在 1 kHz 任务里主动读 FIFO0 —— 行为确定，      */
/* 而且和中断路径共用同一个队列，两条路都通时也不会重复入队（读走即空）。*/
/* ==================================================================== */
void bsp_can_poll_rx(void)
{
    CAN_RxHeaderTypeDef rx;
    can_frame_t frame;
    uint8_t data[8];

    if (s_rx_queue == NULL) {
        return;
    }

    /* FMP 是 FIFO0 里待处理的报文数 */
    while (HAL_CAN_GetRxFifoFillLevel(&hcan1, CAN_RX_FIFO0) > 0U) {
        if (HAL_CAN_GetRxMessage(&hcan1, CAN_RX_FIFO0, &rx, data) != HAL_OK) {
            break;
        }
        if (rx.IDE != CAN_ID_STD || rx.RTR != CAN_RTR_DATA) {
            continue;
        }
        frame.id  = rx.StdId;
        frame.dlc = (uint8_t)rx.DLC;
        for (uint8_t i = 0U; i < 8U; i++) {
            frame.data[i] = data[i];
        }
        g_can_isr_count++;
        if (xQueueSend(s_rx_queue, &frame, 0) != pdPASS) {
            s_drop_count++;
        }
    }
}