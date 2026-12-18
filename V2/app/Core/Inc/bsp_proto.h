/* bsp_proto.h 上位机二进制串口协议（给项目二的调试主站用）
 *
 * 帧格式（小端）：
 *   +------+------+-----+-----+---------+--------+
 *   | 0xAA | 0x55 | CMD | LEN | PAYLOAD | CRC16  |
 *   +------+------+-----+-----+---------+--------+
 *    1B     1B     1B    1B     LEN B      2B
 *
 * CRC16：CCITT-FALSE，多项式 0x1021，初值 0xFFFF
 * 只覆盖 CMD / LEN / PAYLOAD
 *
 * 应答帧：CMD | 0x80，PAYLOAD[0] 为状态码（0=成功）
 */
#ifndef __BSP_PROTO_H
#define __BSP_PROTO_H

#include <stdint.h>

/* ---- 命令码 ---- */
#define PROTO_CMD_PING          0x01
#define PROTO_CMD_GET_STATUS    0x02
#define PROTO_CMD_GET_PARAMS    0x03
#define PROTO_CMD_SET_POS       0x10
#define PROTO_CMD_SET_VEL       0x11
#define PROTO_CMD_SET_TORQUE    0x12
#define PROTO_CMD_STOP          0x13
#define PROTO_CMD_ALIGN         0x14
#define PROTO_CMD_SET_PID_POS   0x20
#define PROTO_CMD_SET_PID_VEL   0x21
#define PROTO_CMD_SET_PID_CUR   0x22
#define PROTO_CMD_SET_LIMITS    0x30
#define PROTO_CMD_CLEAR_FAULT   0x31
#define PROTO_CMD_SAVE_PARAMS   0x40
#define PROTO_CMD_RESET_POS     0x41

/* ---- 状态码 ---- */
#define PROTO_OK                0x00
#define PROTO_ERR_CRC           0x01
#define PROTO_ERR_CMD           0x02
#define PROTO_ERR_ARG           0x03
#define PROTO_ERR_STATE         0x04

/* ---- 状态应答的 payload 结构（GET_STATUS）---- */
typedef struct {
    float    pos;      /* 位置 [rad] */
    float    vel;      /* 速度 [rad/s] */
    float    iq;       /* q 轴电流 [A] */
    float    id;       /* d 轴电流 [A] */
    uint16_t state;    /* 状态机 */
    uint16_t flags;    /* bit0=fault bit1=enabled */
    uint32_t isr_cnt;  /* 20kHz 中断计数（上位机可算实际频率） */
} proto_status_t;

void proto_init(void);
void proto_poll(void);                 /* 1 kHz 调用：解析串口字节流 */
uint32_t proto_rx_frames(void);
uint32_t proto_tx_frames(void);
uint32_t proto_crc_errors(void);

#endif /* __BSP_PROTO_H */
