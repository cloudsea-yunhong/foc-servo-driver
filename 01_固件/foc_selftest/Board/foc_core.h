/* foc_core.h FOC 数学核心：Clarke / Park / 反Park / SVPWM
 * 角度用弧度，电流用安培，电压用伏特。不依赖任何硬件，可以在 PC 上单元测试。 */

#ifndef __FOC_CORE_H
#define __FOC_CORE_H

#include <stdint.h>

#define FOC_PI          3.14159265358979f
#define FOC_2PI         6.28318530717959f
#define FOC_SQRT3       1.73205080756888f
#define FOC_1_SQRT3     0.57735026918963f
#define FOC_SQRT3_2     0.86602540378444f   /* √3/2 */

/* ------------------------------------------------------------------ */
/* 坐标系                                                              */
/* ------------------------------------------------------------------ */
typedef struct {
    float alpha;
    float beta;
} foc_ab_t;

typedef struct {
    float d;
    float q;
} foc_dq_t;

/* ------------------------------------------------------------------ */
/* 坐标变换                                                            */
/* ------------------------------------------------------------------ */

/** Clarke 变换（幅值不变形式）
 *   Ialpha = Ia
 *   Ibeta  = (Ia + 2*Ib) / √3
 *  ic 只为对称和诊断而保留（ia+ib+ic 应为 0）。 */
void foc_clarke(float ia, float ib, float ic, foc_ab_t *out);

/** Park 变换：静止坐标系 -> 转子坐标系
 *   Id =  Ialpha*cos(theta) + Ibeta*sin(theta)
 *   Iq = -Ialpha*sin(theta) + Ibeta*cos(theta) */
void foc_park(const foc_ab_t *in, float theta, foc_dq_t *out);

/** 反 Park 变换：转子坐标系 -> 静止坐标系
 *   Valpha = Vd*cos(theta) - Vq*sin(theta)
 *   Vbeta  = Vd*sin(theta) + Vq*cos(theta) */
void foc_inv_park(const foc_dq_t *in, float theta, foc_ab_t *out);

/* ------------------------------------------------------------------ */
/* 调制                                                                */
/* ------------------------------------------------------------------ */

/** SVPWM，用 min/max 中点注入实现。
 *
 *  和课本扇区法的关系
 *  ------------------
 *  课本 SVPWM 把圆分成 6 个扇区，取相邻两个有效矢量，按
 *     T1 = (√3*Ts/Vdc) * |Vref| * sin(60° - theta)
 *     T2 = (√3*Ts/Vdc) * |Vref| * sin(theta)
 *  算出作用时间，再对称分配零矢量。
 *
 *  代数上，这个流程得到的占空比与下面三步完全相同：
 *     1) 把 Vref 反 Clarke 变回三相电压
 *     2) 减去三相电压里 (最大值, 最小值) 的中点
 *     3) 缩放到 0..1
 *
 *  所以本实现就是 SVPWM——只是不需要扇区判断、开方和三角函数表，
 *  这也是多数量产驱动器实际采用的做法。优点：
 *     - 不用判扇区，扇区边界处没有除零风险
 *     - 线性区到 Vdc/√3，比正弦调制高约 15%
 *
 *  @param alpha  Valpha [V]
 *  @param beta   Vbeta  [V]
 *  @param vdc    母线电压 [V]
 *  @param duty   输出占空比 0.0..1.0，对应 U/V/W 三相 */
void foc_svpwm(float alpha, float beta, float vdc, float duty[3]);

/** 数学自检：不接任何硬件，验证变换和调制是否正确。
 *  全通过返回 0，否则返回失败项数。 */
int foc_core_selftest(void);

/* ------------------------------------------------------------------ */
/* 小工具                                                              */
/* ------------------------------------------------------------------ */

/** 把角度归一化到 [0, 2π) */
static inline float foc_wrap_2pi(float a)
{
    while (a >= FOC_2PI) a -= FOC_2PI;
    while (a < 0.0f)     a += FOC_2PI;
    return a;
}

/** 把浮点数钳位到 [lo, hi] */
static inline float foc_clampf(float v, float lo, float hi)
{
    if (v < lo) return lo;
    if (v > hi) return hi;
    return v;
}


/* ------------------------------------------------------------------ */
/* 快速 sin/cos（查表 + 线性插值）                                     */
/*                                                                     */
/* 在这颗芯片上，20 kHz 中断里调 sinf()/cosf() 太慢——实测会把 CPU 占死。*/
/* 下面这些约 20 个周期。                                              */
/* ------------------------------------------------------------------ */

/** 角度（弧度）的 sin/cos，查表实现 */
void foc_sincos(float theta, float *s, float *c);

/** Park，sin/cos 由调用者预先算好（省一次三角函数） */
void foc_park_sc(const foc_ab_t *in, float s, float c, foc_dq_t *out);

/** 反 Park，sin/cos 由调用者预先算好 */
void foc_inv_park_sc(const foc_dq_t *in, float s, float c, foc_ab_t *out);

#endif /* __FOC_CORE_H */
