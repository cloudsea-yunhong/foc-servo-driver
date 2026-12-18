/* canopen.h CANopen CiA301 从站 + CiA402 伺服行规
 *
 * 实现范围：
 *   CiA301：NMT 四状态机、SDO（加速+分段）、PDO（RPDO/TPDO 映射）、
 *           SYNC、EMCY、心跳
 *   CiA402：六状态机、控制字/状态字、CSP / CSV / CST 三种模式
 *
 * 集成方式：
 *   1 kHz 任务里调用 canopen_process()
 *   FOC 侧用 canopen_get_target_*() 取指令、canopen_set_actual_*() 回填反馈
 */
#ifndef __CANOPEN_H
#define __CANOPEN_H

#include <stdint.h>

/* ---- NMT 状态 ---- */
typedef enum {
    NMT_INIT = 0,
    NMT_PREOP,
    NMT_OP,
    NMT_STOPPED
} nmt_state_t;

/* ---- CiA402 状态（0x6041 状态字的低 7 位） ---- */
typedef enum {
    CIA402_NOT_READY      = 0x00,
    CIA402_SWITCH_DISABLED= 0x40,
    CIA402_READY_SWITCH   = 0x21,
    CIA402_SWITCHED_ON    = 0x23,
    CIA402_OP_ENABLED     = 0x27,
    CIA402_QUICK_STOP     = 0x07,
    CIA402_FAULT          = 0x08
} cia402_state_t;

/* ---- CiA402 工作模式 ---- */
#define CIA402_MODE_CSP       8
#define CIA402_MODE_CSV       9
#define CIA402_MODE_CST      10

/* ---- 默认节点参数 ---- */
#define CO_NODE_ID_DEFAULT    1
#define CO_BAUDRATE_DEFAULT   500000UL

#define CO_ID_NMT             0x000
#define CO_ID_SYNC            0x080
#define CO_ID_EMCY_BASE       0x080
#define CO_ID_TSDO_BASE       0x580   /* + node_id：从站 -> 主站 */
#define CO_ID_RSDO_BASE       0x600   /* + node_id：主站 -> 从站 */
#define CO_ID_HEARTBEAT_BASE  0x700
#define CO_ID_TPDO1_BASE      0x180
#define CO_ID_RPDO1_BASE      0x200
#define CO_ID_TPDO2_BASE      0x280
#define CO_ID_RPDO2_BASE      0x300

/* ---- 对外接口 ---- */
void canopen_init(uint8_t node_id);
void canopen_process(void);          /* 1 kHz 调用 */
void canopen_set_fault(uint16_t code);
void canopen_clear_fault(void);

/* FOC 侧取指令 */
float canopen_get_target_pos(void);  /* 目标位置 [rad] */
float canopen_get_target_vel(void);  /* 目标速度 [rad/s] */
float canopen_get_target_torque(void);/* 目标电流 [A] */
uint8_t canopen_get_mode(void);      /* 当前工作模式 */

/* FOC 侧回填反馈 */
void canopen_set_actual(float pos, float vel, float iq);

/* 诊断 */
nmt_state_t canopen_nmt_state(void);
cia402_state_t canopen_cia402_state(void);
uint32_t canopen_rx_count(void);
uint32_t canopen_tx_count(void);
uint32_t canopen_sdo_count(void);
uint32_t canopen_pdo_count(void);

#endif /* __CANOPEN_H */
