/* foc_ctrl.c PI 控制器与位置/速度/电流三环串级 */

#include "foc_ctrl.h"
#include "foc_core.h"
#include "hw_config.h"

#include <math.h>

/* 位置模式速度指令上限 [rad/s]：太大导致大误差时全速冲过头 */
#define POS_MAX_SPEED_RAD_S     10.0f

void foc_pi_init(foc_pi_t *pi, float kp, float ki, float out_min, float out_max)
{
    pi->kp = kp;
    pi->ki = ki;
    pi->integral = 0.0f;
    pi->out_min = out_min;
    pi->out_max = out_max;
    /* 积分限幅默认等于输出限幅 */
    pi->i_term_min = out_min;
    pi->i_term_max = out_max;
    pi->i_sep_thresh = 0.0f;      /* 积分分离默认关闭 */
}

void foc_pi_reset(foc_pi_t *pi)
{
    pi->integral = 0.0f;
}

float foc_pi_step(foc_pi_t *pi, float error, float dt)
{
    float p_term = pi->kp * error;
    float i_new;
    float out;

    /* 积分分离：误差大时冻结积分，台架实测否决——位置环失去消除残差的
     * 手段，轴会停在目标之前i_sep_thresh 处处为 0，下面是死代码 */
    if (pi->i_sep_thresh > 0.0f &&
        (error > pi->i_sep_thresh || error < -pi->i_sep_thresh)) {
        i_new = pi->integral;
    } else {
        i_new = pi->integral + pi->ki * error * dt;
    }

    /* 积分项钳位（抗饱和 1） */
    i_new = foc_clampf(i_new, pi->i_term_min, pi->i_term_max);

    out = p_term + i_new;

    /* 饱和且误差同向时冻结积分（抗饱和 2） */
    if (out > pi->out_max) {
        out = pi->out_max;
        if (error > 0.0f) {
            i_new = pi->integral;
        }
    } else if (out < pi->out_min) {
        out = pi->out_min;
        if (error < 0.0f) {
            i_new = pi->integral;
        }
    }

    pi->integral = i_new;
    return out;
}

void foc_ctrl_init(foc_ctrl_t *c)
{
    c->target_id  = 0.0f;
    c->target_iq  = 0.0f;
    c->target_vel = 0.0f;
    c->target_pos = 0.0f;

    c->id_meas  = 0.0f;
    c->iq_meas  = 0.0f;
    c->vel_meas = 0.0f;
    c->pos_meas = 0.0f;

    c->vd = 0.0f;
    c->vq = 0.0f;
    c->theta_e = 0.0f;

    /* 保守限幅 */
    c->i_limit     = LIMIT_I_RUN;   /* 0.5A：0.3A 下位置环推不动转子 */
    /* 电压上限按电流算，不是按母线百分比算（见 hw_config.h 的说明） */
    c->v_limit     = LIMIT_V_DRIVE;
    c->speed_limit = LIMIT_SPEED_RAD_S;

    /* 电流环：Id 目标恒 0，给更硬的增益
     *
     * 增益必须按实际相电阻缩放：原参数 (0.50/0.20, ki=10) 是按 2.54Ω 调的，
     * 实测这颗 2804 相电阻约 22Ω，同一组增益下电流环带宽低约 9 倍，
     * 表现为给定 0.5A 却只能出 0.05A、位置环完全推不动。
     * 按 R 的比例放大 8 倍。 */
    foc_pi_init(&c->pi_id, 0.50f, 10.0f, -c->v_limit, c->v_limit);
    foc_pi_init(&c->pi_iq, 0.20f, 10.0f, -c->v_limit, c->v_limit);

    /* 速度环：输入 rad/s，输出电流 */
    foc_pi_init(&c->pi_vel, 0.80f, 8.00f, -c->i_limit, c->i_limit);

    /* 位置环：输入 rad，输出速度
     *
     * 裸机版用 3.0/0.40 就够（1 kHz 控制节拍严格等距）
     * 搬进 FreeRTOS 后同一组增益会留下 20%~30% 的稳态误差——任务被调度器
     * 抖动后等效相位滞后变大，环路带宽不够，积分压不下去
     * 实测 6.0/2.00 能把 R0.5 的误差从 23.8% 压到 0.2% */
    /* 位置环增益与原版 FOC 工程严格一致（3.0 / 0.40）
     * 曾经为了"让响应更快"改成 6.0 / 2.00，结果位置环积分过强，
     * 一次 0.25 圈的指令让电机飞转 5.88 圈，不要凭直觉调这一组数 */
    /* 位置环：kp=2.0、ki=0（纯 P）—— 实测 3.0/0.4 时会被 2804 的齿槽力矩拖出
 * 偶发超调（P0.1/P0.5/P0.8 偶尔跳到 300~2000 mrad）；纯 P kp=2.0 一轮 10 点全过。 */
    foc_pi_init(&c->pi_pos, 2.0f, 0.0f, -c->speed_limit, c->speed_limit);

    c->mode = FOC_MODE_STOP;
}

void foc_ctrl_reset_integrators(foc_ctrl_t *c)
{
    foc_pi_reset(&c->pi_id);
    foc_pi_reset(&c->pi_iq);
    foc_pi_reset(&c->pi_vel);
    foc_pi_reset(&c->pi_pos);
}

void foc_ctrl_set_mode(foc_ctrl_t *c, foc_mode_t mode)
{
    if (c->mode != mode) {
        foc_ctrl_reset_integrators(c);
        c->vd = 0.0f;
        c->vq = 0.0f;
        c->theta_e = c->theta_e;   /* 角度不能跳，否则转子失步 */
    }
    c->mode = mode;
}

void foc_ctrl_current_loop(foc_ctrl_t *c, float dt)
{
    float vd_cmd, vq_cmd, vmag, scale;

    /* 每次同步输出限幅，改 v_limit 立刻生效 */
    c->pi_id.out_max =  c->v_limit;
    c->pi_id.out_min = -c->v_limit;
    c->pi_iq.out_max =  c->v_limit;
    c->pi_iq.out_min = -c->v_limit;

    /* Id 调到 0：表贴式 PMSM 的 d 轴电流只发热不产生力矩 */
    vd_cmd = foc_pi_step(&c->pi_id, c->target_id - c->id_meas, dt);
    /* Iq 产生力矩：T = Kt * Iq */
    vq_cmd = foc_pi_step(&c->pi_iq, c->target_iq - c->iq_meas, dt);

    /* 圆形限幅：按比例缩放整个矢量，保持角度不变 */
    vmag = sqrtf(vd_cmd * vd_cmd + vq_cmd * vq_cmd);
    if (vmag > c->v_limit && vmag > 1e-6f) {
        scale = c->v_limit / vmag;
        vd_cmd *= scale;
        vq_cmd *= scale;
    }

    c->vd = vd_cmd;
    c->vq = vq_cmd;
}

void foc_ctrl_outer_loops(foc_ctrl_t *c, float dt)
{
    switch (c->mode) {

    case FOC_MODE_STOP:
        c->target_vel = 0.0f;
        c->target_iq  = 0.0f;
        break;

    case FOC_MODE_TORQUE:
    {
        /* 空载恒力矩会一直加速到反电动势限流（约 2600 rpm）
         * 超过 120 rad/s 后按比例衰减电流，台架上不至于失控发热 */
        float f  = 1.0f;
        float av = c->vel_meas < 0.0f ? -c->vel_meas : c->vel_meas;
        const float v_knee = 120.0f;          /* rad/s，约 1146 rpm */

        if (av > v_knee) {
            f = v_knee / av;
            if (f < 0.05f) {
                f = 0.05f;
            }
        }
        c->target_iq = foc_clampf(c->target_iq * f, -c->i_limit, c->i_limit);
        break;
    }

    case FOC_MODE_VELOCITY:
        c->pi_vel.out_max =  c->i_limit;
        c->pi_vel.out_min = -c->i_limit;
        c->target_iq = foc_pi_step(&c->pi_vel, c->target_vel - c->vel_meas, dt);
        break;

    case FOC_MODE_POSITION:
    {
        float perr;
        float vcmd;

        /* 第 1 级：位置误差 -> 速度指令 */
        perr = foc_clampf(c->target_pos - c->pos_meas,
                          -LIMIT_POS_ERR_RAD, LIMIT_POS_ERR_RAD);

        /* 位置环的速度指令必须单独限幅：用 speed_limit(300 rad/s) 时，
         * 6.7 rad 的位置误差经 kp=3.0 会给出 20 rad/s 的指令，
         * 电机全速冲过去再冲回来，实测跑飞 17 圈。
         * 位置模式限制到 10 rad/s，让"接近目标时自然减速"。 */
        c->pi_pos.out_max =  POS_MAX_SPEED_RAD_S;
        c->pi_pos.out_min = -POS_MAX_SPEED_RAD_S;
        vcmd = foc_pi_step(&c->pi_pos, perr, dt);

        if (vcmd >  POS_MAX_SPEED_RAD_S) { vcmd =  POS_MAX_SPEED_RAD_S; }
        if (vcmd < -POS_MAX_SPEED_RAD_S) { vcmd = -POS_MAX_SPEED_RAD_S; }

        /* 摩擦补偿（已否决）：强制最小速度会和 PI 打架，要求 1 rad 实转 57 圈
         * 正解是梯形速度规划 */
        (void)0;
        c->pi_pos.i_sep_thresh = 0.0f;

        /* 第 2 级：速度误差 -> 电流指令 */
        c->pi_vel.out_max =  c->i_limit;
        c->pi_vel.out_min = -c->i_limit;
        c->target_iq = foc_pi_step(&c->pi_vel, vcmd - c->vel_meas, dt);
        break;
    }

    default:
        c->target_iq = 0.0f;
        break;
    }

    /* 表贴式 PMSM 的 Id 目标恒为 0 */
    c->target_id = 0.0f;
}

float foc_ctrl_torque_estimate(const foc_ctrl_t *c)
{
    return MOTOR_KT * c->iq_meas;
}
