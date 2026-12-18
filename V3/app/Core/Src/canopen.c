/* canopen.c CANopen CiA301 从站 + CiA402 伺服行规
 *
 * 设计要点：
 *   · 对象字典用"描述表 + 指针"的方式，读写直接落到变量
 *   · SDO 支持加速传输（<=4 字节）和分段传输（>4 字节）
 *   · PDO1 做实时数据：RPDO1 收目标值，TPDO1 发实际值
 *   · CiA402 状态机按 0x6040 控制字的位组合迁移
 */
#include "canopen.h"
#include "bsp_can.h"
#include "main.h"
#include <string.h>
#include <math.h>

/* ==================================================================== */
/* 1. 对象字典                                                          */
/* ==================================================================== */

/* 数据类型 */
#define OD_T_U8     1
#define OD_T_I8     2
#define OD_T_U16    3
#define OD_T_I16    4
#define OD_T_U32    5
#define OD_T_I32    6

/* 访问权限 */
#define OD_RO       0
#define OD_RW       1
#define OD_WO       2

typedef struct {
    uint16_t index;
    uint8_t  sub;
    uint8_t  type;
    uint8_t  access;
    void    *ptr;
} od_entry_t;

/* ---- 应用变量 ---- */
static uint16_t s_controlword;          /* 0x6040 */
static uint16_t s_statusword;           /* 0x6041 */
static int8_t   s_mode;                 /* 0x6060 */
static int8_t   s_mode_display;         /* 0x6061 */
static int32_t  s_pos_actual;           /* 0x6064 */
static int32_t  s_vel_actual;           /* 0x606C */
static int16_t  s_torque_actual;        /* 0x6077 */
static int16_t  s_target_torque;        /* 0x6071 */
static int32_t  s_target_pos;           /* 0x607A */
static int32_t  s_target_vel;           /* 0x60FF */
static uint32_t s_profile_vel;          /* 0x6081 */
static uint32_t s_profile_acc;          /* 0x6083 */
static uint32_t s_profile_dec;          /* 0x6084 */
static uint32_t s_gear_motor;           /* 0x6091:1 */
static uint32_t s_gear_shaft;           /* 0x6091:2 */
static uint16_t s_error_code;           /* 0x603F */
static uint8_t  s_error_reg;            /* 0x1001 */
static uint32_t s_sync_cobid;           /* 0x1005 */
static uint32_t s_comm_cycle;           /* 0x1006 */
static uint16_t s_heartbeat_ms;         /* 0x1017 */

/* 换算：rad <-> 编码器计数（i32）
 * 1 圈 = 2π rad = 16384 计数（用 14 位做位置分辨率） */
#define POS_PER_RAD     2607.0f        /* 16384 / (2π) */
#define VEL_PER_RAD_S   2607.0f
#define TORQUE_PER_A    1000.0f        /* 1A -> 1000 */

static const od_entry_t s_od[] = {
    { 0x1000, 0, OD_T_U32, OD_RO, (void *)0 },   /* 特殊：返回常量 */
    { 0x1001, 0, OD_T_U8,  OD_RO, &s_error_reg },
    { 0x1005, 0, OD_T_U32, OD_RW, &s_sync_cobid },
    { 0x1006, 0, OD_T_U32, OD_RW, &s_comm_cycle },
    { 0x1017, 0, OD_T_U16, OD_RW, &s_heartbeat_ms },
    { 0x1018, 1, OD_T_U32, OD_RO, (void *)0 },   /* Vendor ID */
    { 0x1018, 2, OD_T_U32, OD_RO, (void *)0 },   /* Product code */
    { 0x1018, 3, OD_T_U32, OD_RO, (void *)0 },   /* Revision */
    { 0x1018, 4, OD_T_U32, OD_RO, (void *)0 },   /* Serial */
    { 0x603F, 0, OD_T_U16, OD_RO, &s_error_code },
    { 0x6040, 0, OD_T_U16, OD_RW, &s_controlword },
    { 0x6041, 0, OD_T_U16, OD_RO, &s_statusword },
    { 0x6060, 0, OD_T_I8,  OD_RW, &s_mode },
    { 0x6061, 0, OD_T_I8,  OD_RO, &s_mode_display },
    { 0x6064, 0, OD_T_I32, OD_RO, &s_pos_actual },
    { 0x606C, 0, OD_T_I32, OD_RO, &s_vel_actual },
    { 0x6071, 0, OD_T_I16, OD_RW, &s_target_torque },
    { 0x6077, 0, OD_T_I16, OD_RO, &s_torque_actual },
    { 0x607A, 0, OD_T_I32, OD_RW, &s_target_pos },
    { 0x6081, 0, OD_T_U32, OD_RW, &s_profile_vel },
    { 0x6083, 0, OD_T_U32, OD_RW, &s_profile_acc },
    { 0x6084, 0, OD_T_U32, OD_RW, &s_profile_dec },
    { 0x6091, 1, OD_T_U32, OD_RW, &s_gear_motor },
    { 0x6091, 2, OD_T_U32, OD_RW, &s_gear_shaft },
    { 0x6098, 0, OD_T_I8,  OD_RW, (void *)0 },   /* 回零方法（占位） */
    { 0x60FF, 0, OD_T_I32, OD_RW, &s_target_vel },
    { 0x6502, 0, OD_T_U32, OD_RO, (void *)0 },   /* 支持的模式常量 */
};

#define OD_COUNT (sizeof(s_od) / sizeof(s_od[0]))

/* 常量型的对象（不在表里存变量，直接用 switch 返回） */
static uint32_t od_const_read(uint16_t index, uint8_t sub)
{
    switch (index) {
    case 0x1000: return 0x00020192UL;          /* 伺服驱动器 */
    case 0x1018:
        if (sub == 1) return 0x00000001UL;     /* Vendor */
        if (sub == 2) return 0x00000001UL;     /* Product */
        if (sub == 3) return 0x00010000UL;     /* Revision 1.0 */
        if (sub == 4) return 0x00000001UL;     /* Serial */
        return 0;
    case 0x6502: return 0x000000E0UL;          /* CSP + CSV + CST */
    default:     return 0;
    }
}

static const od_entry_t *od_find(uint16_t index, uint8_t sub)
{
    for (uint32_t i = 0; i < OD_COUNT; i++) {
        if (s_od[i].index == index && s_od[i].sub == sub) {
            return &s_od[i];
        }
    }
    return NULL;
}

static uint32_t od_read_value(const od_entry_t *e)
{
    if (e->ptr == NULL) {
        return od_const_read(e->index, e->sub);
    }
    switch (e->type) {
    case OD_T_U8:  return *(uint8_t  *)e->ptr;
    case OD_T_I8:  return (uint32_t)(int32_t)*(int8_t *)e->ptr;
    case OD_T_U16: return *(uint16_t *)e->ptr;
    case OD_T_I16: return (uint32_t)(int32_t)*(int16_t *)e->ptr;
    case OD_T_U32: return *(uint32_t *)e->ptr;
    case OD_T_I32: return (uint32_t)*(int32_t *)e->ptr;
    default:       return 0;
    }
}

static void od_write_value(const od_entry_t *e, uint32_t v)
{
    if (e->ptr == NULL) {
        return;
    }
    switch (e->type) {
    case OD_T_U8:  *(uint8_t  *)e->ptr = (uint8_t)v;  break;
    case OD_T_I8:  *(int8_t   *)e->ptr = (int8_t)v;   break;
    case OD_T_U16: *(uint16_t *)e->ptr = (uint16_t)v; break;
    case OD_T_I16: *(int16_t  *)e->ptr = (int16_t)v;  break;
    case OD_T_U32: *(uint32_t *)e->ptr = v;           break;
    case OD_T_I32: *(int32_t  *)e->ptr = (int32_t)v;  break;
    default: break;
    }
}

static uint8_t od_size(const od_entry_t *e)
{
    switch (e->type) {
    case OD_T_U8:
    case OD_T_I8:  return 1;
    case OD_T_U16:
    case OD_T_I16: return 2;
    default:       return 4;
    }
}

/* ==================================================================== */
/* 2. 运行状态                                                          */
/* ==================================================================== */

static uint8_t  s_node_id;
static nmt_state_t s_nmt;
static cia402_state_t s_cia402;
static uint32_t s_rx_count, s_tx_count, s_sdo_count, s_pdo_count;
static uint32_t s_sync_cnt;
static uint32_t s_hb_timer;
static uint32_t s_emcy_pending;

/* SDO 分段接收 */
typedef struct {
    uint8_t  active;
    uint16_t index;
    uint8_t  sub;
    uint8_t  buf[128];
    uint8_t  len;
    uint8_t  total_expected;
} sdo_seg_t;
static sdo_seg_t s_sdo_rx;

/* SDO 分段发送 */
typedef struct {
    uint8_t  active;
    uint8_t  toggle;
    uint8_t  buf[128];
    uint8_t  len;
    uint8_t  pos;
} sdo_tx_t;
static sdo_tx_t s_sdo_tx;

/* ==================================================================== */
/* 3. 发送辅助                                                          */
/* ==================================================================== */

static void co_send(uint32_t id, const uint8_t *d, uint8_t dlc)
{
    if (bsp_can_send(id, d, dlc) == 0u) {
        s_tx_count++;
    }
}

static void send_emcy(uint16_t code, uint8_t reg, const uint8_t err[5])
{
    uint8_t d[8];
    d[0] = (uint8_t)(code & 0xFF);
    d[1] = (uint8_t)(code >> 8);
    d[2] = reg;
    for (int i = 0; i < 5; i++) {
        d[3 + i] = err ? err[i] : 0;
    }
    co_send(CO_ID_EMCY_BASE + s_node_id, d, 8);
    s_emcy_pending = 1;
}

static void send_heartbeat(void)
{
    uint8_t d[1];
    d[0] = (uint8_t)s_nmt;
    co_send(CO_ID_HEARTBEAT_BASE + s_node_id, d, 1);
}

/* ==================================================================== */
/* 4. SDO 服务端                                                        */
/* ==================================================================== */

static void sdo_abort(uint16_t index, uint8_t sub, uint32_t code)
{
    uint8_t d[8];
    d[0] = 0x80;
    d[1] = (uint8_t)(index & 0xFF);
    d[2] = (uint8_t)(index >> 8);
    d[3] = sub;
    d[4] = (uint8_t)(code & 0xFF);
    d[5] = (uint8_t)((code >> 8) & 0xFF);
    d[6] = (uint8_t)((code >> 16) & 0xFF);
    d[7] = (uint8_t)((code >> 24) & 0xFF);
    co_send(CO_ID_TSDO_BASE + s_node_id, d, 8);
    s_sdo_count++;
}

/* 处理 SDO 请求（主站 -> 从站，0x600+id） */
static void sdo_server(const uint8_t *d)
{
    uint8_t  cs   = d[0];
    uint16_t idx  = (uint16_t)(d[1] | (d[2] << 8));
    uint8_t  sub  = d[3];
    const od_entry_t *e = od_find(idx, sub);
    uint8_t  resp[8];

    s_rx_count++;

    /* ---- 上传请求（读） ---- */
    if (cs == 0x40) {
        if (e == NULL || e->access == OD_WO) {
            sdo_abort(idx, sub, 0x06020000UL);   /* 对象不存在 */
            return;
        }
        uint32_t v = od_read_value(e);
        uint8_t  n = od_size(e);

        s_sdo_count++;
        if (n <= 4) {
            resp[0] = (uint8_t)(0x43 | ((4u - n) << 2));  /* 加速上传 */
            resp[1] = (uint8_t)(idx & 0xFF);
            resp[2] = (uint8_t)(idx >> 8);
            resp[3] = sub;
            resp[4] = (uint8_t)(v & 0xFF);
            resp[5] = (uint8_t)((v >> 8) & 0xFF);
            resp[6] = (uint8_t)((v >> 16) & 0xFF);
            resp[7] = (uint8_t)((v >> 24) & 0xFF);
            co_send(CO_ID_TSDO_BASE + s_node_id, resp, 8);
        } else {
            /* 分段上传：首帧 */
            resp[0] = 0x41;
            resp[1] = (uint8_t)(idx & 0xFF);
            resp[2] = (uint8_t)(idx >> 8);
            resp[3] = sub;
            resp[4] = (uint8_t)n;
            resp[5] = 0;
            resp[6] = 0;
            resp[7] = 0;
            co_send(CO_ID_TSDO_BASE + s_node_id, resp, 8);
        }
        return;
    }

    /* ---- 下载请求（写） ---- */
    uint8_t n = (uint8_t)((cs >> 2) & 0x03);   /* 0=4字节 1=3 2=2 3=1 */
    uint8_t bytes = (uint8_t)(4u - n);
    /* e 位是 bit1：1=加速传输(expedited)，0=分段。
     * 原来写反了（e=1 当成 0），导致所有 0x2F/0x2B/0x23 写请求
     * 都走到分段分支，回 0x05040001 abort，CiA402 控制字根本写不进去。 */
    uint8_t exp = (cs & 0x02) ? 1u : 0u;

    if (exp) {
        if (e == NULL || e->access == OD_RO) {
            sdo_abort(idx, sub, (e == NULL) ? 0x06020000UL : 0x06010002UL);
            return;
        }
        uint32_t v = 0;
        for (uint8_t i = 0; i < bytes; i++) {
            v |= (uint32_t)d[4 + i] << (8 * i);
        }
        od_write_value(e, v);
        s_sdo_count++;
        resp[0] = 0x60;
        resp[1] = (uint8_t)(idx & 0xFF);
        resp[2] = (uint8_t)(idx >> 8);
        resp[3] = sub;
        resp[4] = 0; resp[5] = 0; resp[6] = 0; resp[7] = 0;
        co_send(CO_ID_TSDO_BASE + s_node_id, resp, 8);
        return;
    }

    /* 分段下载首帧（cs=0x21：e=0 s=1） */
    if ((cs & 0xEF) == 0x21) {
        if (e == NULL || e->access == OD_RO) {
            sdo_abort(idx, sub, (e == NULL) ? 0x06020000UL : 0x06010002UL);
            return;
        }
        s_sdo_rx.active = 1;
        s_sdo_rx.index  = idx;
        s_sdo_rx.sub    = sub;
        s_sdo_rx.len    = 0;
        s_sdo_rx.total_expected = 0;
        memset(s_sdo_rx.buf, 0, sizeof(s_sdo_rx.buf));
        s_sdo_count++;
        resp[0] = 0x60;
        resp[1] = (uint8_t)(idx & 0xFF);
        resp[2] = (uint8_t)(idx >> 8);
        resp[3] = sub;
        resp[4] = 0; resp[5] = 0; resp[6] = 0; resp[7] = 0;
        co_send(CO_ID_TSDO_BASE + s_node_id, resp, 8);
        return;
    }

    /* 分段下载后续帧（cs=0x00） */
    if (cs == 0x00 && s_sdo_rx.active) {
        uint8_t toggle = (uint8_t)((cs >> 4) & 1u);
        (void)toggle;
        uint8_t last = (uint8_t)((d[0] & 0x01) ? 1 : 0);
        uint8_t cnt  = (uint8_t)(7u - ((d[0] >> 1) & 0x07u));
        for (uint8_t i = 0; i < cnt; i++) {
            if (s_sdo_rx.len < sizeof(s_sdo_rx.buf)) {
                s_sdo_rx.buf[s_sdo_rx.len++] = d[1 + i];
            }
        }
        if (last) {
            /* 写入对象：按目标类型的长度取 */
            const od_entry_t *te = od_find(s_sdo_rx.index, s_sdo_rx.sub);
            if (te) {
                uint32_t v = 0;
                uint8_t  n2 = od_size(te);
                for (uint8_t i = 0; i < n2 && i < s_sdo_rx.len; i++) {
                    v |= (uint32_t)s_sdo_rx.buf[i] << (8 * i);
                }
                od_write_value(te, v);
            }
            s_sdo_rx.active = 0;
        }
        s_sdo_count++;
        resp[0] = 0x60;
        resp[1] = (uint8_t)(s_sdo_rx.index & 0xFF);
        resp[2] = (uint8_t)(s_sdo_rx.index >> 8);
        resp[3] = s_sdo_rx.sub;
        resp[4] = 0; resp[5] = 0; resp[6] = 0; resp[7] = 0;
        co_send(CO_ID_TSDO_BASE + s_node_id, resp, 8);
        return;
    }

    sdo_abort(idx, sub, 0x05040001UL);   /* 命令字非法 */
}

/* ==================================================================== */
/* 5. CiA402 状态机                                                     */
/* ==================================================================== */

static void cia402_update(void)
{
    uint16_t cw = s_controlword;
    (void)cw;

    /* 状态迁移按 CiA402 定义的命令位组合 */
    switch (s_cia402) {
    case CIA402_NOT_READY:
        if (s_error_code == 0u) {
            s_cia402 = CIA402_SWITCH_DISABLED;
        }
        break;

    case CIA402_SWITCH_DISABLED:
        if ((cw & 0x0006) == 0x0006) {          /* Shutdown: 0x06 */
            s_cia402 = CIA402_READY_SWITCH;
        }
        break;

    case CIA402_READY_SWITCH:
        if ((cw & 0x0007) == 0x0007) {          /* Switch on: 0x07 */
            s_cia402 = CIA402_SWITCHED_ON;
        } else if ((cw & 0x0002) == 0x0000) {   /* Disable voltage */
            s_cia402 = CIA402_SWITCH_DISABLED;
        }
        break;

    case CIA402_SWITCHED_ON:
        if ((cw & 0x000F) == 0x000F) {          /* Enable operation: 0x0F */
            s_cia402 = CIA402_OP_ENABLED;
        } else if ((cw & 0x0007) == 0x0006) {   /* Shutdown */
            s_cia402 = CIA402_READY_SWITCH;
        }
        break;

    case CIA402_OP_ENABLED:
        if ((cw & 0x0007) == 0x0006) {          /* Shutdown */
            s_cia402 = CIA402_READY_SWITCH;
        } else if ((cw & 0x000F) == 0x0007) {   /* Disable operation（bit3=0） */
            s_cia402 = CIA402_SWITCHED_ON;
        } else if ((cw & 0x000B) == 0x0002) {   /* Quick stop: 0x02 */
            s_cia402 = CIA402_QUICK_STOP;
        }
        break;

    case CIA402_QUICK_STOP:
        if ((cw & 0x0002) == 0x0000) {
            s_cia402 = CIA402_SWITCH_DISABLED;
        }
        break;

    case CIA402_FAULT:
        if ((cw & 0x0080) != 0u) {              /* Fault reset: bit7 */
            s_error_code = 0;
            s_cia402 = CIA402_SWITCH_DISABLED;
        }
        break;

    default:
        s_cia402 = CIA402_SWITCH_DISABLED;
        break;
    }

    /* 故障注入 */
    if (s_error_code != 0u && s_cia402 != CIA402_FAULT) {
        s_cia402 = CIA402_FAULT;
    }

    /* 组装状态字 */
    uint16_t sw = (uint16_t)s_cia402;
    if (s_cia402 == CIA402_OP_ENABLED) {
        sw |= 0x0400;                            /* Target reached */
    }
    s_statusword = sw;

    /* 模式显示 */
    if (s_cia402 == CIA402_OP_ENABLED) {
        s_mode_display = s_mode;
    }
}

/* ==================================================================== */
/* 6. PDO                                                              */
/* ==================================================================== */

static void pdo_send_tpdo1(void)
{
    /* TPDO1：状态字 + 实际位置 + 实际速度 + 实际力矩 */
    uint8_t d[8];
    d[0] = (uint8_t)(s_statusword & 0xFF);
    d[1] = (uint8_t)(s_statusword >> 8);
    d[2] = (uint8_t)(s_pos_actual & 0xFF);
    d[3] = (uint8_t)((s_pos_actual >> 8) & 0xFF);
    d[4] = (uint8_t)(s_vel_actual & 0xFF);
    d[5] = (uint8_t)((s_vel_actual >> 8) & 0xFF);
    d[6] = (uint8_t)(s_torque_actual & 0xFF);
    d[7] = (uint8_t)((s_torque_actual >> 8) & 0xFF);
    co_send(CO_ID_TPDO1_BASE + s_node_id, d, 8);
    s_pdo_count++;
}

static void pdo_recv_rpdo1(const uint8_t *d)
{
    /* RPDO1：控制字 + 目标位置/速度/力矩（按模式解释） */
    s_controlword = (uint16_t)(d[0] | (d[1] << 8));
    int32_t v = (int32_t)((uint32_t)d[2] | ((uint32_t)d[3] << 8) |
                          ((uint32_t)d[4] << 16) | ((uint32_t)d[5] << 24));

    if (s_mode == CIA402_MODE_CSP) {
        s_target_pos = v;
    } else if (s_mode == CIA402_MODE_CSV) {
        s_target_vel = v;
    } else if (s_mode == CIA402_MODE_CST) {
        s_target_torque = (int16_t)v;
    }
    s_pdo_count++;
}

/* ==================================================================== */
/* 7. 对外接口                                                          */
/* ==================================================================== */

void canopen_init(uint8_t node_id)
{
    s_node_id = (node_id == 0u || node_id > 127u) ? CO_NODE_ID_DEFAULT : node_id;

    s_nmt     = NMT_INIT;
    s_cia402  = CIA402_NOT_READY;
    s_mode    = CIA402_MODE_CSP;
    s_mode_display = 0;

    s_controlword = 0;
    s_statusword  = 0;
    s_target_pos  = 0;
    s_target_vel  = 0;
    s_target_torque = 0;
    s_pos_actual  = 0;
    s_vel_actual  = 0;
    s_torque_actual = 0;

    s_sync_cobid = CO_ID_SYNC;
    s_comm_cycle = 1000;          /* us */
    s_heartbeat_ms = 1000;
    s_gear_motor = 1;
    s_gear_shaft = 1;
    s_profile_vel = 10;           /* rad/s */
    s_profile_acc = 100;
    s_profile_dec = 100;
    s_error_code  = 0;
    s_error_reg   = 0;

    s_rx_count = s_tx_count = s_sdo_count = s_pdo_count = 0;
    s_sync_cnt = 0;
    s_hb_timer = 0;
    s_emcy_pending = 0;

    memset(&s_sdo_rx, 0, sizeof(s_sdo_rx));
    memset(&s_sdo_tx, 0, sizeof(s_sdo_tx));

    s_nmt = NMT_PREOP;
}

void canopen_process(void)
{
    can_frame_t f;

    /* 先主动轮询 FIFO0：实测 CAN1 的接收中断使能位会被清掉，
     * 只靠中断会一帧都收不到。轮询和中断共用同一个队列，不会重复。 */
    bsp_can_poll_rx();

    /* 收帧（非阻塞） */
    while (bsp_can_recv(&f, 0) == 0u) {
        uint32_t id = f.id & 0x7FFu;

        /* ---- NMT ---- */
        if (id == CO_ID_NMT) {
            if (f.dlc >= 2 && f.data[1] == s_node_id) {
                switch (f.data[0]) {
                case 0x01: s_nmt = NMT_OP;      break;
                case 0x02: s_nmt = NMT_STOPPED; break;
                case 0x80: s_nmt = NMT_PREOP;   break;
                case 0x81: s_nmt = NMT_INIT;
                           s_cia402 = CIA402_NOT_READY; break;
                default: break;
                }
            }
            continue;
        }

        /* ---- SYNC ---- */
        if (id == (s_sync_cobid & 0x7FFu) && s_nmt == NMT_OP) {
            s_sync_cnt++;
            cia402_update();
            pdo_send_tpdo1();
            continue;
        }

        /* ---- RPDO1 ---- */
        if (id == (uint32_t)(CO_ID_RPDO1_BASE + s_node_id) && f.dlc >= 6) {
            if (s_nmt == NMT_OP) {
                pdo_recv_rpdo1(f.data);
            }
            continue;
        }

        /* ---- SDO 请求 ---- */
        if (id == (uint32_t)(CO_ID_RSDO_BASE + s_node_id)) {
            if (s_nmt != NMT_STOPPED) {
                sdo_server(f.data);
            }
            continue;
        }
    }

    /* 心跳 */
    s_hb_timer++;
    if (s_heartbeat_ms > 0u && s_hb_timer >= s_heartbeat_ms) {
        s_hb_timer = 0;
        send_heartbeat();
    }

    /* CiA402 状态机在 OP 状态下推进 */
    if (s_nmt == NMT_OP) {
        cia402_update();
    }
}

void canopen_set_fault(uint16_t code)
{
    s_error_code = code;
    s_error_reg  = 0x01;               /* 通用错误 */
    s_cia402     = CIA402_FAULT;
    uint8_t err[5] = { 0, 0, 0, 0, 0 };
    send_emcy(code, s_error_reg, err);
}

void canopen_clear_fault(void)
{
    s_error_code = 0;
    s_error_reg  = 0;
    if (s_cia402 == CIA402_FAULT) {
        s_cia402 = CIA402_SWITCH_DISABLED;
    }
}

float canopen_get_target_pos(void)
{
    return (float)s_target_pos / POS_PER_RAD;
}

float canopen_get_target_vel(void)
{
    return (float)s_target_vel / VEL_PER_RAD_S;
}

float canopen_get_target_torque(void)
{
    return (float)s_target_torque / TORQUE_PER_A;
}

uint8_t canopen_get_mode(void)
{
    return (uint8_t)s_mode;
}

void canopen_set_actual(float pos, float vel, float iq)
{
    s_pos_actual    = (int32_t)(pos * POS_PER_RAD);
    s_vel_actual    = (int32_t)(vel * VEL_PER_RAD_S);
    s_torque_actual = (int16_t)(iq * TORQUE_PER_A);
}

nmt_state_t    canopen_nmt_state(void)    { return s_nmt; }
cia402_state_t canopen_cia402_state(void) { return s_cia402; }
uint32_t canopen_rx_count(void)  { return s_rx_count; }
uint32_t canopen_tx_count(void)  { return s_tx_count; }
uint32_t canopen_sdo_count(void) { return s_sdo_count; }
uint32_t canopen_pdo_count(void) { return s_pdo_count; }
