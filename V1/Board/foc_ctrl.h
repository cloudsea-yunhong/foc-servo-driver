/* foc_ctrl.h 级联控制：电流环（20 kHz）-> 速度环 -> 位置环
 *
 * 控制结构（由内到外）：
 *
 *      位置 PI（1 kHz）  ->  速度目标
 *      速度 PI（1 kHz）  ->  Iq 目标
 *      电流 PI（20 kHz） ->  Vd / Vq
 *      反 Park + SVPWM   ->  三路占空比
 *
 * 三级限幅分别保护电机、驱动器和负载：
 *      位置误差 -> 速度限幅
 *      速度输出 -> 电流限幅
 *      电流输出 -> 电压限幅
 */

#ifndef __FOC_CTRL_H
#define __FOC_CTRL_H

#include <stdint.h>

/* ------------------------------------------------------------------ */
/* 通用 PI(D) 控制器，带抗积分饱和                                     */
/* ------------------------------------------------------------------ */
typedef struct {
    float kp;
    float ki;
    float integral;         /* 累加的积分项                      */
    float out_min;          /* 输出限幅                          */
    float out_max;
    float i_term_min;       /* 积分项限幅（抗饱和）              */
    float i_term_max;
    float i_sep_thresh;     /* 积分分离：|误差| 大于该值时冻结积分
                             * （0 = 关闭）                      */
} foc_pi_t;

void  foc_pi_init(foc_pi_t *pi, float kp, float ki, float out_min, float out_max);
void  foc_pi_reset(foc_pi_t *pi);
float foc_pi_step(foc_pi_t *pi, float error, float dt);

/* ------------------------------------------------------------------ */
/* 控制模式                                                            */
/* ------------------------------------------------------------------ */
typedef enum {
    FOC_MODE_STOP      = 0,     /* PWM 关闭，力矩请求为 0        */
    FOC_MODE_TORQUE    = 1,     /* 直接给 Iq 指令 [A]            */
    FOC_MODE_VELOCITY  = 2,     /* 速度环 [rad/s]                */
    FOC_MODE_POSITION  = 3      /* 位置环 [rad]                  */
} foc_mode_t;

/* ------------------------------------------------------------------ */
/* 控制器参数集                                                        */
/* ------------------------------------------------------------------ */
typedef struct {
    /* --- 目标值 --- */
    float target_id;            /* 通常为 0                          */
    float target_iq;            /* 来自力矩模式或速度 PI             */
    float target_vel;           /* 来自位置 PI 或速度模式            */
    float target_pos;           /* 来自用户                          */

    /* --- 反馈值 --- */
    float id_meas;
    float iq_meas;
    float vel_meas;
    float pos_meas;

    /* --- 控制器 --- */
    foc_pi_t pi_id;
    foc_pi_t pi_iq;
    foc_pi_t pi_vel;
    foc_pi_t pi_pos;

    /* --- 输出 --- */
    float vd;
    float vq;
    float theta_e;              /* Park 变换用的电角度               */

    /* --- 限幅 --- */
    float i_limit;              /* [A]     */
    float v_limit;              /* [V]     */
    float speed_limit;          /* [rad/s] */

    /* --- 状态 --- */
    foc_mode_t mode;
} foc_ctrl_t;

/* ------------------------------------------------------------------ */
/* 接口                                                                */
/* ------------------------------------------------------------------ */

/** 用保守默认值（调试限幅）初始化 */
void foc_ctrl_init(foc_ctrl_t *c);

/** 复位所有积分项——每次切模式都要调用 */
void foc_ctrl_reset_integrators(foc_ctrl_t *c);

/** 切模式并清积分 */
void foc_ctrl_set_mode(foc_ctrl_t *c, foc_mode_t mode);

/** 跑电流环（在 20 kHz PWM 中断里调用）
 *  输入：c->id_meas、c->iq_meas、c->theta_e、c->v_limit
 *  输出：c->vd、c->vq */
void foc_ctrl_current_loop(foc_ctrl_t *c, float dt);

/** 跑速度环 / 位置环（在 1 kHz tick 里调用）
 *  按 c->mode 决定 Iq 目标值 */
void foc_ctrl_outer_loops(foc_ctrl_t *c, float dt);

/** 便捷接口：读回力矩估算值 [N·m] */
float foc_ctrl_torque_estimate(const foc_ctrl_t *c);

#endif /* __FOC_CTRL_H */
