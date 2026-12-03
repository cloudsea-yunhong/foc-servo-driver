# -*- coding: utf-8 -*-
"""
生成《FOC 项目代码函数详解》Word 文档
重点：FOC 算法、SVPWM、三环控制、采样与反馈
"""
import os
from docx import Document
from docx.shared import Pt, RGBColor, Cm
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

SRC = r'C:\Users\lenovo\Desktop\FOC\01_固件\foc_selftest\Board'
OUT = r'C:\Users\lenovo\Desktop\FOC\02_文档\FOC项目代码函数详解.docx'

# ----------------------------------------------------------------------
# 工具函数
# ----------------------------------------------------------------------
def read_lines(fname):
    p = os.path.join(SRC, fname)
    with open(p, encoding='utf-8') as f:
        return f.read().split('\n')


def set_cn_font(run, ascii_font='Consolas', cn_font='宋体', size=9):
    run.font.name = ascii_font
    run.font.size = Pt(size)
    run._element.get_or_add_rPr().get_or_add_rFonts().set(qn('w:eastAsia'), cn_font)


def add_code(doc, lines, start_no, highlight=None):
    """添加带行号的代码块。highlight 是行号集合（1-based 原文件行号）"""
    highlight = highlight or set()
    for i, line in enumerate(lines):
        ln = start_no + i
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.line_spacing = 1.0
        p.paragraph_format.left_indent = Cm(0.3)
        r = p.add_run(f"{ln:4d}  {line}")
        set_cn_font(r)
        if ln in highlight:
            r.font.bold = True
            r.font.color.rgb = RGBColor(0xC0, 0x00, 0x00)


def add_tbl(doc, headers, rows, widths=None):
    t = doc.add_table(rows=1, cols=len(headers))
    t.style = 'Table Grid'
    hdr = t.rows[0].cells
    for i, h in enumerate(headers):
        hdr[i].text = ''
        p = hdr[i].paragraphs[0]
        r = p.add_run(h)
        r.font.bold = True
        r.font.size = Pt(9)
        r._element.get_or_add_rPr().get_or_add_rFonts().set(qn('w:eastAsia'), '黑体')
    for row in rows:
        cells = t.add_row().cells
        for i, v in enumerate(row):
            cells[i].text = ''
            p = cells[i].paragraphs[0]
            r = p.add_run(str(v))
            set_cn_font(r, 'Consolas', '宋体', 9)
    if widths:
        # 归一化：保证总宽不超过页面可用宽度（21 - 2 - 2 = 17 cm，留 0.4 余量）
        total = sum(widths)
        if total > 16.6:
            k = 16.6 / total
            widths = [w * k for w in widths]
        t.autofit = False
        for i, w in enumerate(widths):
            for row in t.rows:
                row.cells[i].width = Cm(w)
    doc.add_paragraph()
    return t


def para(doc, text, bold=False, size=10.5, cn='宋体', ascii_f='Calibri', indent=0, style=None):
    p = doc.add_paragraph(style=style) if style else doc.add_paragraph()
    if indent:
        p.paragraph_format.left_indent = Cm(indent)
    r = p.add_run(text)
    r.font.bold = bold
    r.font.name = ascii_f
    r.font.size = Pt(size)
    r._element.get_or_add_rPr().get_or_add_rFonts().set(qn('w:eastAsia'), cn)
    return p


def bullet(doc, text, size=10.5):
    p = doc.add_paragraph(style='List Bullet')
    r = p.add_run(text)
    r.font.size = Pt(size)
    r._element.get_or_add_rPr().get_or_add_rFonts().set(qn('w:eastAsia'), '宋体')
    return p


def h1(doc, text):
    p = doc.add_heading(level=1)
    r = p.add_run(text)
    r._element.get_or_add_rPr().get_or_add_rFonts().set(qn('w:eastAsia'), '黑体')
    return p


def h2(doc, text):
    p = doc.add_heading(level=2)
    r = p.add_run(text)
    r._element.get_or_add_rPr().get_or_add_rFonts().set(qn('w:eastAsia'), '黑体')
    return p


def h3(doc, text):
    p = doc.add_heading(level=3)
    r = p.add_run(text)
    r._element.get_or_add_rPr().get_or_add_rFonts().set(qn('w:eastAsia'), '黑体')
    return p


def chapter(doc, text):
    doc.add_page_break()
    h1(doc, text)


def func_block(doc, fname, name, purpose, proto, source, need_write,
               start, end, highlights=None, explain=None, note=None):
    """
    输出一个函数的完整说明块：
      标题 → 作用 → 原型 → 来源 → 代码 → 代码段解释表
    """
    h3(doc, f"{name}()  [{source}]")
    para(doc, f"作用：{purpose}")
    para(doc, f"原型：{proto}")
    para(doc, f"来源：[{source}]；需要自己写：{'是' if need_write else '否'}")
    if note:
        para(doc, f"说明：{note}", size=9.5)
    lines = read_lines(fname)
    body = lines[start - 1:end]
    add_code(doc, body, start, highlights)
    if explain:
        add_tbl(doc, ['行号', '代码 / 语句', '解释'], explain,
                widths=[1.6, 7.5, 7.5])
    doc.add_paragraph()


# ----------------------------------------------------------------------
# 文档开始
# ----------------------------------------------------------------------
doc = Document()

# 页面设置
sec = doc.sections[0]
sec.left_margin = Cm(2.0)
sec.right_margin = Cm(2.0)
sec.top_margin = Cm(2.2)
sec.bottom_margin = Cm(2.2)

# 默认样式
st = doc.styles['Normal']
st.font.name = 'Calibri'
st.font.size = Pt(10.5)
st._element.get_or_add_rPr().get_or_add_rFonts().set(qn('w:eastAsia'), '宋体')

# ---------------- 封面 ----------------
p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
r = p.add_run('FOC 项目代码')
r.font.size = Pt(28); r.font.bold = True; r.font.name = 'Calibri'
r._element.get_or_add_rPr().get_or_add_rFonts().set(qn('w:eastAsia'), '黑体')

p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
r = p.add_run('函数详解')
r.font.size = Pt(28); r.font.bold = True; r.font.name = 'Calibri'
r._element.get_or_add_rPr().get_or_add_rFonts().set(qn('w:eastAsia'), '黑体')

doc.add_paragraph()
p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
r = p.add_run('按函数讲作用，再讲函数里的代码段')
r.font.size = Pt(13)
r._element.get_or_add_rPr().get_or_add_rFonts().set(qn('w:eastAsia'), '楷体')

doc.add_paragraph()
for txt in [
    '项目：无刷电机 FOC 三环伺服驱动器',
    '硬件：STM32F407 + DRV8316 + MT6701',
    '对应代码版本：2026-11-29',
    '项目路径：FOC/01_固件/foc_selftest/Board',
    '范围：项目自写代码；ST HAL/CMSIS、startup、system 只做说明',
    '',
    '重点章节：第 3 章（FOC 数学核心）、第 4 章（SVPWM 专题）、',
    '第 5 章（控制器）、第 6 章（三环控制专题）、第 7 章（应用层）',
]:
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run(txt)
    r.font.size = Pt(11)
    r._element.get_or_add_rPr().get_or_add_rFonts().set(qn('w:eastAsia'), '宋体')

# ---------------- 阅读说明 ----------------
doc.add_page_break()
h1(doc, '阅读说明')

para(doc, '这份文档以“函数”为单位：每个函数先讲它是干什么的，再列出函数体代码，'
          '最后用表格解释函数里的每一段代码。和逐行版相比，它不会把括号、空行单独列成一行，'
          '读起来更像一份代码讲解，而不是代码清单。')

doc.add_paragraph()
h2(doc, '阅读顺序建议')
para(doc, '本项目的核心是「把三相电流变成力矩」，所以建议按数据流顺序读：')
add_tbl(doc, ['顺序', '章节', '内容', '为什么先读它'], [
    ['1', '第 1 章', '项目总览与代码地图', '先建立全局印象，知道文件怎么分工'],
    ['2', '第 2 章', '硬件配置 hw_config.h', '所有引脚、参数、限值的定义都在这里'],
    ['3', '第 3 章', 'FOC 数学核心 foc_core.c', 'Clarke/Park/SVPWM 的纯数学实现'],
    ['4', '第 4 章', 'SVPWM 专题', '全文最重点，把调制原理讲透'],
    ['5', '第 5 章', '控制器 foc_ctrl.c', 'PI 与三环串级'],
    ['6', '第 6 章', '三环控制专题', '为什么这么设计、参数怎么来的'],
    ['7', '第 7 章', '应用层 focapp.c', '时基、调度、状态机、串口'],
    ['8', '第 8 章', '采样与反馈专题', '低侧采样窗口、两相重构、零点校准'],
    ['9', '第 9 章', '保护机制', '电流/电压/超速/故障互锁'],
], widths=[1.4, 2.0, 6.0, 7.2])

h2(doc, '函数来源标记')
para(doc, '每个函数标题后面直接带标记，含义如下：')
add_tbl(doc, ['标记', '含义', '本项目里的例子'], [
    ['手写', '完全自己写的核心代码', 'foc_svpwm、foc_pi_step、foc_step_1khz'],
    ['参考官方例程改写', '结构来自芯片厂商例程，逻辑按本项目需要改过', 'tim1_pwm_init、tim3_encoder_init、adc1_init'],
    ['自动生成', 'CubeMX 生成的框架代码，只做了小幅修改', 'SystemClock_Config、MX_GPIO_Init'],
    ['调试工具', '只在调试/演示时用的代码', 'log_printf、handle_command、foc_core_selftest'],
], widths=[3.0, 6.0, 7.6])

h2(doc, '涉及的关键概念')
para(doc, '读代码之前，先把这几个概念对上号，后面会反复用到：')
add_tbl(doc, ['概念', '符号 / 代码名', '含义'], [
    ['电角度', 's_theta_e / theta_e', '机械角 × 极对数 − 对齐偏移，Park 变换的旋转角'],
    ['d 轴', 'id / vd', '沿转子磁极方向，控制磁通；本项目恒调为 0'],
    ['q 轴', 'iq / vq', '超前 d 轴 90° 电角度，控制力矩；T = Kt·Iq'],
    ['SVPWM', 'foc_svpwm()', '空间矢量调制，把 Vα/Vβ 变成三相占空比'],
    ['低侧采样', 'wait_low_side_window()', '只在低边 MOSFET 导通时采电流，否则读数为 0'],
    ['两相重构', 's_ia = -(s_ib + s_ic)', '用基尔霍夫定律从两路反推第三路'],
    ['串级闭环', 'foc_ctrl_outer_loops()', '位置环 → 速度环 → 电流环'],
], widths=[2.4, 4.4, 9.8])

doc.add_paragraph()
para(doc, '所有角度单位统一为「弧度」，转速为「rad/s」，位置为「rad」，'
          '电流为「A」，电压为「V」。串口输出为了可读性会换算成 mrad / mA，'
          '但代码内部一律用国际单位。', size=9.5)

# ---------------- 目录 ----------------
doc.add_page_break()
h1(doc, '目录')
toc = [
    ('第 1 章', '项目总览与代码地图'),
    ('第 2 章', '硬件配置 hw_config.h'),
    ('第 3 章', 'FOC 数学核心 foc_core.c ★'),
    ('第 4 章', 'SVPWM 专题 ★★★'),
    ('第 5 章', '控制器 foc_ctrl.c ★'),
    ('第 6 章', '三环控制专题 ★'),
    ('第 7 章', '应用层 focapp.c ★'),
    ('第 8 章', '采样与反馈专题 ★'),
    ('第 9 章', '保护机制'),
    ('第 10 章', '外设初始化（电机相关）★'),
    ('第 11 章', '串口与命令解析'),
    ('第 12 章', '主入口与初始化顺序 ★'),
    ('附录 A', '串口命令表'),
    ('附录 B', '实测数据与波形'),
    ('附录 C', '调试问题记录'),
]
for a, b in toc:
    p = doc.add_paragraph()
    r = p.add_run(f"{a}  {b}")
    r.font.size = Pt(11)
    r._element.get_or_add_rPr().get_or_add_rFonts().set(qn('w:eastAsia'), '宋体')

print('封面 / 阅读说明 / 目录 完成')

# ======================================================================
# 第 1 章  项目总览与代码地图
# ======================================================================
chapter(doc, '第 1 章  项目总览与代码地图')

para(doc, '这一章不讲具体代码，只回答三个问题：这个项目由哪些文件组成、'
          '数据在文件之间怎么流动、控制环在什么时基上跑。')

h2(doc, '1.1  文件结构与职责')
add_tbl(doc, ['文件', '行数', '职责', '重要度'], [
    ['foc_core.c', '266', '纯数学：Clarke / Park / 反 Park / SVPWM / 正弦查表', '★★★★★'],
    ['foc_core.h', '136', '上述函数的声明、foc_ab_t / foc_dq_t 结构体、数学常量', '★★★★'],
    ['foc_ctrl.c', '296', 'PI 控制器（含抗积分饱和）、电流环、速度环、位置环', '★★★★★'],
    ['foc_ctrl.h', '117', 'foc_pi_t / foc_ctrl_t 结构体、foc_mode_t 枚举', '★★★★'],
    ['focapp.c', '1048', '时基与调度、状态机、串口、PWM/ADC/编码器初始化、保护', '★★★★★'],
    ['hw_config.h', '272', '全部引脚定义、电机参数、采样系数、限值', '★★★★★'],
], widths=[3.0, 1.6, 8.6, 2.4])

doc.add_paragraph()
para(doc, 'HAL 库与 CMSIS 部分（stm32f4xx_hal_*.c、system_stm32f4xx.c、startup_stm32f407xx.s）'
          '不在这份文档的详解范围内，只在涉及调用约定时提一句。', size=9.5)

h2(doc, '1.2  三环控制数据流')
para(doc, '一句话概括本项目的控制链：')
para(doc, '编码器 → 机械角 → 电角度 → Park 变换 → 得到 Id/Iq → 与目标比 → PI → '
          'Vd/Vq → 反 Park → Vα/Vβ → SVPWM → 三相占空比 → 逆变桥 → 电机 → 编码器/电流采样',
     bold=True, size=9.5)
doc.add_paragraph()
para(doc, '把三环画成框图：')
add_code(doc, [
    '位置指令 P/R ──► 位置环 PI(kp=3.0, ki=0.4) ──► 速度指令 vcmd',
    '                                                    │',
    '速度指令 vcmd ──► 速度环 PI(kp=0.8, ki=8.0) ──► Iq 指令',
    '                                                    │',
    'Iq 指令 ────────► 电流环 PI(kp=0.2, ki=10.0) ──► Vq',
    'Id 指令(=0) ────► 电流环 PI(kp=0.5, ki=10.0) ──► Vd',
    '                                                    │',
    '                          (Vd, Vq) ──► 反 Park ──► (Vα, Vβ)',
    '                                                    │',
    '                                          SVPWM ──► 三路占空比',
], 1)
doc.add_paragraph()

para(doc, '反馈回路：')
add_tbl(doc, ['环', '反馈量', '传感器', '代码位置'], [
    ['电流环', 'Ia / Ib / Ic', 'DRV8316 低侧采样电阻 + ADC1', 'adc1_read_injected() → cs_raw_to_amp()'],
    ['速度环', '机械转速 rad/s', 'MT6701 编码器（差分+低通）', 'encoder_update()'],
    ['位置环', '机械角度 rad', 'MT6701 编码器（累计）', 'encoder_update()'],
], widths=[2.0, 3.2, 6.0, 7.4])

h2(doc, '1.3  时基与调度')
para(doc, '本项目有两个时基，分工非常明确：')
add_tbl(doc, ['时基', '频率', '谁在跑', '干什么', '为什么这么分'], [
    ['TIM1 更新中断', '20 kHz', 'TIM1_UP_TIM10_IRQHandler()',
     '只做两件事：把三路 CCR 写进寄存器、每 20 次数一次 1 kHz 标志',
     '载波必须 20 kHz（这是开关频率）；但 ISR 必须极短，否则会超时'],
    ['1 kHz 任务', '1 kHz', 'FocApp_Loop() 里的 foc_step_1khz()',
     'ADC 采样、Clarke/Park、PI、反 Park、SVPWM、写 s_ccr[]',
     '算法运算量大，放中断里会超过 50 µs 周期'],
], widths=[2.4, 1.6, 4.2, 5.4, 5.0])

doc.add_paragraph()
para(doc, '⚠️ 这一点很容易被误解：项目里 PWM 载波是 20 kHz，但**电流环实际只有 1 kHz**。'
          '原因是 ADC 采用软件轮询，单通道转换 7.45 µs、三通道 22.4 µs，'
          '加上运算约 32 µs，塞进 50 µs 周期余量不足。'
          '正确做法是 TIM 硬件触发 + DMA，这是已知的优化方向。', size=9.5)

h2(doc, '1.4  FOC 数学基础速查')
para(doc, '后面读代码会反复遇到这些变换，先把公式列清楚（本项目用**等幅值**变换）：')
add_tbl(doc, ['变换', '公式', '代码实现'], [
    ['Clarke（三相→两相静止）', 'Iα = Ia   Iβ = (Ia + 2·Ib)/√3', 'foc_clarke()'],
    ['Park（静止→旋转）', 'Id =  Iα·cosθ + Iβ·sinθ   Iq = −Iα·sinθ + Iβ·cosθ', 'foc_park() / foc_park_sc()'],
    ['反 Park（旋转→静止）', 'Vα = Vd·cosθ − Vq·sinθ   Vβ = Vd·sinθ + Vq·cosθ', 'foc_inv_park() / foc_inv_park_sc()'],
    ['反 Clarke（两相→三相）', 'Va = Vα   Vb = −Vα/2 + (√3/2)·Vβ   Vc = −Vα/2 − (√3/2)·Vβ', 'foc_svpwm() 内部'],
    ['电角度', 'θe = θmech × 极对数 − 对齐偏移', 'foc_step_1khz() 第 644 行'],
    ['力矩', 'T = Kt × Iq', 'foc_ctrl_torque_estimate()'],
], widths=[3.4, 8.0, 5.2])

doc.add_paragraph()
para(doc, '常量的数值（定义在 foc_core.h）：')
add_tbl(doc, ['常量', '数值', '说明'], [
    ['FOC_2PI', '6.283185307f', '2π，角度回绕用'],
    ['FOC_SQRT3', '1.732050808f', '√3'],
    ['FOC_SQRT3_2', '0.866025404f', '√3/2，反 Clarke 用'],
    ['FOC_1_SQRT3', '0.577350269f', '1/√3 = √3/3，Clarke 用'],
], widths=[3.2, 4.0, 9.4])

print('第 1 章 完成')

# ======================================================================
# 第 2 章  硬件配置 hw_config.h
# ======================================================================
chapter(doc, '第 2 章  硬件配置 hw_config.h')

para(doc, '这个文件不含任何可执行代码，全是 #define。但它是整个项目的地基——'
          '**引脚接错、参数写错，后面所有算法都是白搭**。所以单独一章把它列清楚。')

h2(doc, '2.1  引脚定义')
add_tbl(doc, ['功能', '宏', '引脚', '外设', '接到哪里'], [
    ['U 相 PWM', 'PIN_PWM_U', 'PA8', 'TIM1_CH1', '驱动板 IN1'],
    ['V 相 PWM', 'PIN_PWM_V', 'PA9', 'TIM1_CH2', '驱动板 IN2'],
    ['W 相 PWM', 'PIN_PWM_W', 'PA10', 'TIM1_CH3', '驱动板 IN3'],
    ['使能', 'PIN_EN', 'PC4', 'GPIO 输出', '驱动板 EN'],
    ['编码器 A', 'PIN_ENC_A', 'PC6', 'TIM3_CH1', '编码器 A 相'],
    ['编码器 B', 'PIN_ENC_B', 'PC7', 'TIM3_CH2', '编码器 B 相'],
    ['电流采样 U', 'PIN_CS_U', 'PC0', 'ADC1_IN10', '驱动板 CS1（本项目不用）'],
    ['电流采样 V', 'PIN_CS_V', 'PC1', 'ADC1_IN11', '驱动板 CS2'],
    ['电流采样 W', 'PIN_CS_W', 'PC2', 'ADC1_IN12', '驱动板 CS3'],
    ['串口 TX', 'PIN_UART_TX', 'PA2', 'USART2_TX', 'CH340 RX'],
    ['串口 RX', 'PIN_UART_RX', 'PA3', 'USART2_RX', 'CH340 TX'],
    ['采样标记', 'PIN_MARK', 'PB0', 'GPIO 输出', '逻辑分析仪（调试用）'],
    ['编码器镜像 A', 'PIN_ENC_A_MIRROR', 'PB1', 'GPIO 输出', '逻辑分析仪（调试用）'],
    ['编码器镜像 B', 'PIN_ENC_B_MIRROR', 'PB12', 'GPIO 输出', '逻辑分析仪（调试用）'],
], widths=[2.6, 4.2, 1.8, 2.6, 5.0])

doc.add_paragraph()
para(doc, '⚠️ CS1 虽然定义了但**不参与运算**——因为实测该通道读数不可信（详见 8.2 节两相重构）。', size=9.5)

h2(doc, '2.2  电机参数')
add_tbl(doc, ['宏', '数值', '含义', '从哪来的'], [
    ['MOTOR_POLE_PAIRS', '7', '极对数（12N14P 电机）', '电机规格书'],
    ['MOTOR_PHASE_R', '2.55 Ω', '相电阻', '万用表实测'],
    ['MOTOR_PHASE_L', '0.00086 H', '相电感', 'LCR 表实测'],
    ['MOTOR_KT', '0.0434 N·m/A', '转矩常数', '规格书的 Kv 反算'],
    ['MOTOR_KE', '0.0434 V/(rad/s)', '反电动势常数', 'KT ≈ KE（国际单位制下数值相等）'],
    ['MOTOR_I_RATED', '0.50 A', '额定电流', '规格书'],
    ['MOTOR_I_MAX', '2.00 A', '最大电流', '规格书'],
    ['MOTOR_V_RATED', '12.0 V', '母线额定电压', '电源'],
], widths=[3.6, 3.2, 4.2, 5.6])

doc.add_paragraph()
para(doc, '**为什么 KT 和 KE 数值相等**：在国际单位制下，转矩常数（N·m/A）和反电动势常数（V·s/rad）'
          '在数值上是同一个量，这是能量守恒的必然结果。所以代码里两个宏写一样的值。', size=9.5)

h2(doc, '2.3  编码器参数')
add_tbl(doc, ['宏', '数值', '含义'], [
    ['ENC_PPR', '1024', '每转脉冲数（编码器本体）'],
    ['ENC_CPR', '4096', '四倍频后每转计数（PPR × 4）'],
    ['ENC_ANGLE_PER_COUNT', '0.001534 rad', '每个计数对应的机械角（2π / 4096 ≈ 0.0879°）'],
    ['ENC_DIR_SIGN', '−1', '方向系数，实测确定的符号'],
    ['ENC_INPUT_FILTER', '15', 'TIM3 输入滤波，抗编码器抖动'],
], widths=[4.2, 3.4, 9.0])

doc.add_paragraph()
para(doc, '⚠️ **ENC_DIR_SIGN 是最容易踩坑的一个**：它是「编码器计数方向」和「电机相序方向」的相对关系。'
          '如果电机重新安装或换了相序，这个符号必须重新实测。写反了会怎样？'
          '闭环输出完全错误——位置环会往反方向跑，或者力矩模式只发热不转。', size=9.5)

h2(doc, '2.4  PWM 与采样参数')
add_tbl(doc, ['宏', '数值', '含义'], [
    ['PWM_FREQ_HZ', '20000', '载波频率 20 kHz'],
    ['PWM_ARR', '4199', '定时器自动重装值，决定 20 kHz'],
    ['PWM_CENTER', '2099', '50% 占空比对应的比较值'],
    ['ADC_VREF_V', '3.30', 'ADC 参考电压'],
    ['ADC_MAX_COUNT', '4095', '12 位 ADC 满量程'],
    ['CS_GAIN_V_PER_A', '0.15', '电流采样增益（V/A）'],
    ['CS_ZERO_VOLT', '1.66', '零电流时的输出电压（VREF/2）'],
    ['CS_CAL_SAMPLES', '64', '零点校准采样次数'],
    ['USE_TWO_SHUNT', '1', '两相重构开关（1 = 只用两路采样）'],
], widths=[4.0, 3.0, 9.6])

doc.add_paragraph()
para(doc, '**PWM_ARR 为什么是 4199**：')
para(doc, 'TIM1 时钟 168 MHz，中心对齐模式下计数一次上、一次下，实际周期 = 2 × (ARR+1) / 168 MHz。'
          '要得到 20 kHz（50 µs），需要 2 × (ARR+1) / 168e6 = 50e-6，解得 ARR+1 = 4200，所以 ARR = 4199。',
     size=9.5)

h2(doc, '2.5  保护限值')
add_tbl(doc, ['宏', '数值', '作用'], [
    ['LIMIT_I_DEBUG', '0.30 A', '调试期电流上限'],
    ['LIMIT_I_RUN', '0.50 A', '运行期电流上限（= 额定）'],
    ['LIMIT_V_DUTY_PCT', '60 %', '电压上限占母线比例（12 × 60% = 7.2 V）'],
    ['LIMIT_SPEED_RAD_S', '300 rad/s', '速度上限（约 2865 rpm）'],
    ['LIMIT_POS_ERR_RAD', '6.283 rad', '位置误差限幅（一圈）'],
], widths=[4.0, 3.0, 9.6])

doc.add_paragraph()
para(doc, '电压上限为什么取 60% 而不是 100%：')
para(doc, 'SVPWM 的线性区上限是 Vdc/√3 ≈ 0.577·Vdc。取 60% 已经是边界，'
          '留一点点余量可避免进入过调制产生非线性。', size=9.5)

print('第 2 章 完成')

# ======================================================================
# 第 3 章  FOC 数学核心 foc_core.c
# ======================================================================
chapter(doc, '第 3 章  FOC 数学核心 foc_core.c')

para(doc, 'foc_core.c 只做数学，不碰任何外设——这样设计有两个好处：'
          '① 可以在 PC 上单独验证；② 20 kHz 中断调用时不会有任何隐藏开销。')

para(doc, '文件里有两套 Park 变换实现，这是历史原因：')
add_tbl(doc, ['函数', '内部怎么算 sin/cos', '谁在用', '为什么保留两套'], [
    ['foc_park / foc_inv_park', '直接调 sinf/cosf', '只在自测里用', '作为参考实现，验证查表版是否等价'],
    ['foc_park_sc / foc_inv_park_sc', '外部传 s/c 进来', '**实际控制路径全用这套**', 'sinf 太慢，必须用查表'],
], widths=[4.4, 3.6, 4.2, 6.4])

# -------- 3.1 Clarke --------
doc.add_page_break()
h2(doc, '3.1  foc_clarke()  —— 三相静止 → 两相静止')

func_block(doc, 'foc_core.c', 'foc_clarke',
    '把三相电流 (ia, ib, ic) 变换到两相静止坐标系 (α, β)。这是 FOC 的第一步。',
    'void foc_clarke(float ia, float ib, float ic, foc_ab_t *out)',
    '手写', True, 17, 23,
    highlights={19, 21, 22},
    explain=[
        ['17', 'void foc_clarke(...)', '函数定义，输入三相电流，输出 foc_ab_t 结构体（含 alpha、beta）'],
        ['19', '(void)ic;', '**故意不使用 ic**——因为三相电流之和恒为 0（Ia+Ib+Ic=0），ic 是冗余的。这样少读一路 ADC、少做一次运算'],
        ['21', 'out->alpha = ia;', 'α 轴直接取 A 相电流（等幅值 Clarke 变换）'],
        ['22', 'out->beta = (ia + 2.0f * ib) * FOC_1_SQRT3;', 'β 轴 = (Ia + 2·Ib)/√3。分母的 √3 是等幅值变换的标志；如果是等功率变换，系数会是 √(2/3)'],
    ],
    note='本项目用等幅值变换，好处是 Id/Iq 的数值直接就是电流安培数，便于算力矩 T = Kt·Iq。')

para(doc, '**为什么 β 要那样算**：从三相推导，β 轴超前 α 轴 90°。'
          '经过推导可得 β = (Ia + 2Ib)/√3。另一种写法是 β = (Ib − Ic)/√3，'
          '两者在 Ia+Ib+Ic=0 的前提下完全等价——本项目用的是前一种（只需要 ia 和 ib）。', size=9.5)

# -------- 3.2 Park --------
doc.add_page_break()
h2(doc, '3.2  foc_park()  —— 两相静止 → 两相旋转')

func_block(doc, 'foc_core.c', 'foc_park',
    '把 (α, β) 投影到随转子旋转的 (d, q) 坐标系。这是 FOC 的第二步，也是「力矩/磁通解耦」的关键。',
    'void foc_park(const foc_ab_t *in, float theta, foc_dq_t *out)',
    '手写', True, 25, 32,
    highlights={27, 28, 30, 31},
    explain=[
        ['25', 'void foc_park(...)', '输入 α/β 和电角度 theta，输出 d/q'],
        ['27-28', 'float s = sinf(theta); float c = cosf(theta);', '算旋转角的正余弦。⚠️ 这里直接调 sinf，**只用于自测**；实际控制路径用 foc_park_sc() 查表'],
        ['30', 'out->d = in->alpha * c + in->beta * s;', 'd 轴分量 = 在转子磁极方向上的投影'],
        ['31', 'out->q = -in->alpha * s + in->beta * c;', 'q 轴分量 = 在垂直方向上的投影（超前 90°电角度）'],
    ],
    note='这个变换本质是「旋转坐标系变换」：把静止的 α/β 投影到跟着转子转的 d/q 上，'
         '投影后 Id 和 Iq 都是直流量，才能用 PI 无静差跟踪。如果直接用交流量的 α/β 做控制，'
         'PI 会跟不上。')

para(doc, '**为什么 Park 变换必须知道电角度**：d/q 坐标系是「贴着转子转」的——'
          'd 轴永远指向转子 N 极。如果电角度错了，投影出来的 Id/Iq 就是错的，'
          'PI 会按错误的方向使劲。本项目里「对齐（pre-align）」就是为了标定这个角度零点。', size=9.5)

# -------- 3.3 反 Park --------
doc.add_page_break()
h2(doc, '3.3  foc_inv_park()  —— 两相旋转 → 两相静止')

func_block(doc, 'foc_core.c', 'foc_inv_park',
    '把 PI 算出来的 (Vd, Vq) 变换回静止坐标系 (α, β)，准备送进 SVPWM。',
    'void foc_inv_park(const foc_dq_t *in, float theta, foc_ab_t *out)',
    '手写', True, 34, 41,
    highlights={39, 40},
    explain=[
        ['34', 'void foc_inv_park(...)', '输入 d/q 电压，输出 α/β 电压'],
        ['36-37', 'float s = sinf(theta); float c = cosf(theta);', '同上，这里只是参考实现'],
        ['39', 'out->alpha = in->d * c - in->q * s;', 'α = Vd·cosθ − Vq·sinθ'],
        ['40', 'out->beta  = in->d * s + in->q * c;', 'β = Vd·sinθ + Vq·cosθ'],
    ],
    note='这是 Park 变换的逆矩阵。注意符号：Park 的 q 行是「−sinθ, cosθ」，'
         '反 Park 的 β 行是「+sinθ, +cosθ」——符号不一致就转反了。')

para(doc, '**闭环里 Vd/Vq 是怎么来的**：电流环 PI 根据 (目标电流 − 实测电流) 算出该加多少电压，'
          '但 PI 输出的是「旋转坐标系下的电压」，必须反变换回「静止坐标系」，'
          '才能交给 SVPWM 去算三相占空比。', size=9.5)

# -------- 3.4 SVPWM（概览，详解放第 4 章） --------
doc.add_page_break()
h2(doc, '3.4  foc_svpwm()  —— 空间矢量调制  ★核心')

para(doc, '这个函数是整个项目最核心的算法之一，第 4 章会专门用一整章讲透。'
          '这里先给函数说明和代码段解释，原理推导见第 4 章。')

func_block(doc, 'foc_core.c', 'foc_svpwm',
    '把静止坐标系电压 (Vα, Vβ) 转换成三相 PWM 占空比（0~1）。'
    '用的是 min-max 中点注入法，等价于对称七段式 SVPWM。',
    'void foc_svpwm(float alpha, float beta, float vdc, float duty[3])',
    '手写', True, 47, 85,
    highlights={53, 58, 61, 62, 63, 74, 77, 78, 79, 82, 83, 84},
    explain=[
        ['47', 'void foc_svpwm(...)', '输入 α/β 电压（V）、母线电压 vdc（V），输出三路占空比 duty[0..2]'],
        ['49-51', '局部变量 va/vb/vc、vmax/vmin/voff', 'va/vb/vc 是三相电压；vmax/vmin 是三者极值；voff 是共模偏移'],
        ['53-57', 'if (vdc < 1.0f) { duty[0..2] = 0.5f; return; }',
         '**安全保护**：母线电压异常（小于 1 V）时输出 50% 占空比，三相电压为零，不会烧桥'],
        ['58', 'inv_vdc = 1.0f / vdc;', '预先算倒数，避免后面每次都做除法（浮点除法比乘法慢很多）'],
        ['60', '/* inverse Clarke */', '下面是反 Clarke 变换：把两相电压还原成三相电压'],
        ['61', 'va = alpha;', 'A 相电压 = Vα'],
        ['62', 'vb = -0.5f * alpha + FOC_SQRT3_2 * beta;', 'B 相 = −Vα/2 + (√3/2)·Vβ'],
        ['63', 'vc = -0.5f * alpha - FOC_SQRT3_2 * beta;', 'C 相 = −Vα/2 − (√3/2)·Vβ'],
        ['65', '/* mid-point injection ... */', '**这一行到 74 行是 SVPWM 的灵魂**——共模注入'],
        ['66-68', 'vmax = va; if (vb > vmax) vmax = vb; if (vc > vmax) vmax = vc;',
         '求三相电压的最大值（不用 fmaxf，直接比较更快）'],
        ['70-72', 'vmin = va; if (vb < vmin) vmin = vb; if (vc < vmin) vmin = vc;',
         '求三相电压的最小值'],
        ['74', 'voff = -0.5f * (vmax + vmin);', '**共模偏移 = −(vmax+vmin)/2**。加这个偏移后，vmax 和 vmin 关于 0 对称，三相占空比正好落在 0~1 且中心 50%'],
        ['76', '/* scale into 0..1, centre at 50 % */', '归一化：电压 → 占空比'],
        ['77', 'duty[0] = (va + voff) * inv_vdc + 0.5f;', 'A 相占空比 = (Va + voff)/Vdc + 0.5。加 0.5 是把 ±Vdc/2 的电压映射到 0~1'],
        ['78', 'duty[1] = (vb + voff) * inv_vdc + 0.5f;', 'B 相同理'],
        ['79', 'duty[2] = (vc + voff) * inv_vdc + 0.5f;', 'C 相同理'],
        ['81', '/* hard clamp ... */', '硬钳位——饱和的占空比会导致同一桥臂上下管直通'],
        ['82-84', 'duty[i] = foc_clampf(duty[i], 0.0f, 1.0f);', '钳到 [0,1]。正常线性区内不会触发，只有过调制时才起作用'],
    ],
    note='核心只有三行：求 max、求 min、算 (vmax+vmin)/2。这就是 SVPWM 的全部——'
         '不需要判断扇区、不需要查表、不需要算 T1/T2。详见第 4 章的推导。')

para(doc, '**为什么这三行就够了**：SVPWM 的本质是「在六边形内找最近的可用矢量组合」，'
          '而共模注入在数学上恰好等价于「对称分配零矢量」。'
          '六个扇区的六套公式，化简后都收敛到同一个式子——这就是不判扇区的理论依据。', size=9.5)

# -------- 3.5 自测 --------
doc.add_page_break()
h2(doc, '3.5  foc_core_selftest()  —— 数学自测')

para(doc, '这是一个纯软件的自测函数，不碰硬件。上电时如果调用它，'
          '可以在没有电机的情况下验证变换和 SVPWM 的数学是否正确。')

func_block(doc, 'foc_core.c', 'foc_core_selftest',
    '用 6 组已知答案的输入验证 Clarke/Park/反 Park/SVPWM 的正确性。返回失败项数（0 = 全通过）。',
    'int foc_core_selftest(void)',
    '手写', True, 98, 197,
    explain=[
        ['100-103', 'int fail = 0; foc_ab_t ab; foc_dq_t dq; float duty[3];',
         'fail 是失败计数；其余是测试用的临时变量'],
        ['105-123', '/* 1) Clarke */', '**测试 1**：构造三相平衡电流（幅值 1 A、互差 120°），验证 Clarke 后 |α,β| 仍为 1（等幅值变换的核心性质），并验证 Ia+Ib+Ic≈0'],
        ['125-139', '/* 2) Park 往返 */', '**测试 2**：给一个 (d,q)，反 Park 再 Park，应该回到原值。这是验证两个矩阵互为逆矩阵'],
        ['141-145', '/* 3) 零矢量 */', '**测试 3**：输入 (0,0)，三路占空比都应该是 0.5（因为 voff = 0）'],
        ['147-160', '/* 4) 最大线性矢量 */', '**测试 4**：输入 Vα = Vdc/√3（SVPWM 线性区上限），期望一路占空比 ≈0.9333、另一路 ≈0.0667。**这一个测试直接证明了最大调制比是 Vdc/√3 而不是 Vdc/2**'],
        ['162-176', '/* 5) 旋转矢量 */', '**测试 5**：让矢量转一整圈，每一刻都检查占空比在 [0,1] 内。防止数值溢出'],
        ['178-193', '/* 6) 纯 q 轴电流 */', '**测试 6**：构造 Id=0、Iq=A 的电流，经反 Park+Park 后应该还是 (0, A)。验证 q 轴确实对应力矩'],
        ['195', '(void)dq;', 'dq 变量在测试里没用到，加这句消除编译警告'],
        ['196', 'return fail;', '返回失败数。调用方判断 == 0 表示全部通过'],
    ],
    note='这类自测非常值得写——它让算法可以在没有硬件的情况下被验证，'
         '而且在改了公式之后能立刻发现回归。面试时提到「我写了 6 组数学自测」是加分项。')

# -------- 3.6 正弦查表 --------
doc.add_page_break()
h2(doc, '3.6  正弦查表 —— 为什么不用 sinf')

para(doc, '先讲清楚「为什么必须查表」，否则后面看不懂这个函数的必要性。')

add_tbl(doc, ['方案', '单次耗时（估算）', '1 kHz 调用 4 次的开销', '结论'], [
    ['sinf() + cosff()', '各约 3~5 µs（软件浮点库）', '约 12~20 µs', '占 1 ms 周期的 2%，可接受但没必要'],
    ['查表 + 线性插值', '约 0.3 µs', '约 1.2 µs', '**快 10 倍以上**'],
], widths=[3.6, 4.2, 4.6, 4.6])

doc.add_paragraph()
para(doc, '其实 1 kHz 下用 sinf 也来得及（这也是本项目最初的做法）。真正的问题在**早期的 20 kHz 中断**：'
          '当时把电流环放在 ISR 里，三次 sinf 调用直接把 50 µs 的周期占满，CPU 完全被拖死。'
          '改成查表后中断才腾出余量。虽然后来控制环降到了 1 kHz，查表代码保留了下来。', size=9.5)

h3(doc, '3.6.1  sc_build_table()  —— 建表')

func_block(doc, 'foc_core.c', 'sc_build_table',
    '把 0~2π 等分成 256 份，预先算出每一份的正弦值，存进静态数组。只在第一次调用时执行一次。',
    'static void sc_build_table(void)',
    '手写', True, 211, 218,
    explain=[
        ['203-206', '#define SC_TABLE_BITS 8 ... SC_INV_STEP',
         '表大小 256（2^8）。SC_STEP 是每格对应的弧度（2π/256≈0.0245）；SC_INV_STEP 是反向系数（256/2π），用于「角度 → 索引」'],
        ['208', 'static float s_sin_tab[SC_TABLE_SIZE + 1];',
         '**注意是 256+1**：多存一个，让最后一个索引能取到 i+1 而不越界（插值要用到下一个点）'],
        ['209', 'static int s_tab_ready = 0;', '惰性初始化标志，避免在 main 里显式调用'],
        ['214-216', 'for (i = 0; i <= SC_TABLE_SIZE; i++) s_sin_tab[i] = sinf(i * SC_STEP);',
         '建表时用 sinf 是可以的——因为只算 257 次、只算一次，耗时约 1 ms，上电时无所谓'],
        ['217', 's_tab_ready = 1;', '标记已建表'],
    ],
    note='建表用 sinf 完全没问题，因为这是一次性开销；关键是**热路径**（1 kHz 循环里）不能用 sinf。')

h3(doc, '3.6.2  foc_sincos()  —— 查表 + 线性插值')

func_block(doc, 'foc_core.c', 'foc_sincos',
    '输入任意角度，返回对应的 sin 和 cos。用 256 点查表 + 线性插值，误差约 1e-3。',
    'void foc_sincos(float theta, float *s, float *c)',
    '手写', True, 220, 254,
    highlights={229, 230, 232, 233, 237, 241, 244, 249},
    explain=[
        ['222', 'float x, frac, s0, s1, cv, sv; int i;',
         'x = 角度对应的「表格浮点索引」；frac = 小数部分（插值系数）；s0/s1 = 相邻两个表项；cv/sv = 结果'],
        ['225-227', 'if (!s_tab_ready) sc_build_table();', '惰性建表——第一次调用时才建，省掉 main 里的显式初始化'],
        ['229-230', 'while (theta >= FOC_2PI) theta -= FOC_2PI; while (theta < 0) theta += FOC_2PI;',
         '**角度回绕**。用 while 而不是 fmodf，因为回绕量通常很小，while 平均只跑一两次'],
        ['232', 'x = theta * SC_INV_STEP;', '角度 → 表格索引（浮点）。例如 θ=π 时 x=128'],
        ['233', 'i = (int)x;', '取整数部分作为表项索引'],
        ['234-236', 'if (i >= SC_TABLE_SIZE) i = SC_TABLE_SIZE - 1;',
         '**边界保护**：θ 正好等于 2π 时 x=256，索引会越界，钳到 255'],
        ['237', 'frac = x - (float)i;', '小数部分，范围 [0,1)，作为插值权重'],
        ['239-240', 's0 = s_sin_tab[i]; s1 = s_sin_tab[i + 1];',
         '取相邻两个表项。因为表多存了一个（+1），i=255 时 i+1=256 不越界'],
        ['241', 'sv = s0 + frac * (s1 - s0);', '**线性插值**：sin = 前一点 + 权重 × 斜率'],
        ['243-247', 'i += SC_TABLE_SIZE / 4; if (i > SC_TABLE_SIZE) i -= SC_TABLE_SIZE;',
         '**cos(x) = sin(x + 90°)**。90° 对应 1/4 个表（64 格），所以索引加 64 就能复用同一张表'],
        ['248-250', 's0 = s_sin_tab[i]; s1 = s_sin_tab[(i+1 > SC_TABLE_SIZE) ? 0 : (i+1)]; cv = s0 + frac * (s1 - s0);',
         'cos 的插值。注意 i+1 越界时回绕到 0（因为表是周期的）'],
        ['252-253', '*s = sv; *c = cv;', '通过指针返回两个结果'],
    ],
    note='**精度**：256 点 + 线性插值，最大误差约为 (π/256)²/8 ≈ 7.5e-6（理论上），'
         '实测约 1e-3（受 float 精度限制）。对 FOC 完全够用——电流环本来就有 PI 在纠偏。')

para(doc, '**为什么 cos 用索引偏移实现而不是建两张表**：')
para(doc, 'sin(x+π/2) = cos(x)，这是最基本的关系。只建一张 257 项的 sin 表，'
          'cos 时把索引加 64（256/4）再查同一张表，**省一半 Flash、也省一半建表时间**。'
          '这个技巧在嵌入式里非常常见。', size=9.5)

# -------- 3.7 查表版 Park --------
doc.add_page_break()
h2(doc, '3.7  foc_park_sc() / foc_inv_park_sc()  —— 查表版 Park 变换')

para(doc, '这两个函数和 3.2 / 3.3 的版本数学完全一样，唯一区别是**正余弦由外部传进来**，'
          '这样控制环里只需要算一次 sincos，就能同时给 Park 和反 Park 用。')

func_block(doc, 'foc_core.c', 'foc_park_sc',
    '用外部传入的 sin/cos 做 Park 变换。实际控制路径用的就是这个版本。',
    'void foc_park_sc(const foc_ab_t *in, float s, float c, foc_dq_t *out)',
    '手写', True, 256, 260,
    explain=[
        ['256', 'void foc_park_sc(...)', 's/c 由 foc_sincos() 算好传进来，避免重复计算'],
        ['258', 'out->d = in->alpha * c + in->beta * s;', '与 foc_park 的第 30 行完全相同'],
        ['259', 'out->q = -in->alpha * s + in->beta * c;', '与 foc_park 的第 31 行完全相同'],
    ],
    note='_sc 后缀是 sine/cosine 的缩写，表示「正余弦由调用方提供」。')

func_block(doc, 'foc_core.c', 'foc_inv_park_sc',
    '用外部传入的 sin/cos 做反 Park 变换。',
    'void foc_inv_park_sc(const foc_dq_t *in, float s, float c, foc_ab_t *out)',
    '手写', True, 262, 266,
    explain=[
        ['262', 'void foc_inv_park_sc(...)', '同上'],
        ['264', 'out->alpha = in->d * c - in->q * s;', '与 foc_inv_park 的第 39 行完全相同'],
        ['265', 'out->beta  = in->d * s + in->q * c;', '与 foc_inv_park 的第 40 行完全相同'],
    ])

para(doc, '**控制环里的实际调用顺序**（foc_step_1khz 里）：')
add_code(doc, [
    'foc_sincos(s_theta_e, &s_th, &c_th);      /* 算一次，两个函数共用 */',
    'foc_park_sc(&ab, s_th, c_th, &dq);        /* 用于测量电流 */',
    '... PI 运算 ...',
    'foc_inv_park_sc(&vdq, s_th, c_th, &vab);  /* 用于输出电压 */',
], 1)
doc.add_paragraph()
para(doc, '如果两次都用 foc_park / foc_inv_park，就要调 4 次 sinf/cosf；'
          '用 _sc 版本只需要 1 次 sincos。这就是拆成两个版本的全部意义。', size=9.5)

print('第 3 章 完成')

# ======================================================================
# 第 4 章  SVPWM 专题
# ======================================================================
chapter(doc, '第 4 章  SVPWM 专题  ★★★')

para(doc, '这一章把 SVPWM 从原理推导到代码，目标是让你能回答三个问题：')
bullet(doc, '为什么 SVPWM 比 SPWM 多用 15.5% 的母线电压？')
bullet(doc, '为什么本项目不判断扇区也能算出正确占空比？')
bullet(doc, 'min-max 注入和经典扇区法到底是不是一回事？')

# -------- 4.1 三相桥能输出什么 --------
h2(doc, '4.1  问题的起点：三相桥能输出什么')

para(doc, '三相逆变桥有 6 个开关管，每个桥臂只有两种状态：上管通（输出 +Vdc）或下管通（输出 0）。'
          '三个桥臂组合起来，一共 2³ = 8 种状态：')

add_tbl(doc, ['状态', 'A', 'B', 'C', '矢量名', '幅值', '角度'], [
    ['0', '0', '0', '0', 'V0', '0', '零矢量'],
    ['1', '1', '0', '0', 'V1', '2/3·Vdc', '0°'],
    ['2', '1', '1', '0', 'V2', '2/3·Vdc', '60°'],
    ['3', '0', '1', '0', 'V3', '2/3·Vdc', '120°'],
    ['4', '0', '1', '1', 'V4', '2/3·Vdc', '180°'],
    ['5', '0', '0', '1', 'V5', '2/3·Vdc', '240°'],
    ['6', '1', '0', '1', 'V6', '2/3·Vdc', '300°'],
    ['7', '1', '1', '1', 'V7', '0', '零矢量'],
], widths=[1.6, 1.2, 1.2, 1.2, 2.4, 3.2, 3.0])

doc.add_paragraph()
para(doc, '**6 个有效矢量 + 2 个零矢量**。6 个有效矢量的顶点连起来，就是一个正六边形：')
add_code(doc, [
    '                  V2(60°)',
    '                     ●',
    '                   ╱   ╲',
    '        V3(120°) ●       ● V1(0°)',
    '                 │   ●   │        ← 中心是原点',
    '        V4(180°) ●       ● V6(300°)',
    '                   ╲   ╱',
    '                     ●',
    '                  V5(240°)',
    '',
    '   六边形内切圆半径 = Vdc/√3 ≈ 0.577·Vdc   ← SVPWM 线性区上限',
    '   六边形顶点半径   = 2/3·Vdc ≈ 0.667·Vdc',
], 1)
doc.add_paragraph()

para(doc, '**关键结论**：三相桥能合成的电压矢量，只能落在六边形内部（用两个相邻矢量 + 零矢量，'
          '按不同时间比例混合，可以合成六边形内任意一点）。要输出**匀速旋转的圆形磁场**，'
          '电压矢量必须落在**内切圆**内——这就是 SVPWM 线性区的边界。')

add_tbl(doc, ['调制方式', '能输出的最大圆形半径', '相对 SPWM', '原因'], [
    ['SPWM（纯正弦）', 'Vdc/2 = 0.500·Vdc', '100%', '三相各自独立正弦，相电压峰值不能超过 Vdc/2'],
    ['SVPWM（注入共模）', 'Vdc/√3 ≈ 0.577·Vdc', '**115.5%**', '利用零矢量重新分配，把相电压"抬高"了'],
], widths=[3.6, 4.4, 2.6, 6.4])

doc.add_paragraph()
para(doc, '**这就是 SVPWM 的核心收益：同样的母线电压，能多输出 15.5% 的电压**，'
          '等价于多 15.5% 的最高转速、或多 15.5% 的力矩余量。', size=9.5)

# -------- 4.2 伏秒平衡 --------
h2(doc, '4.2  伏秒平衡：为什么两个矢量就够了')

para(doc, '假设要合成一个落在扇区 I（0°~60°，夹在 V1 和 V2 之间）的电压矢量 Vref，'
          '用 V1 作用 T1 时间、V2 作用 T2 时间、零矢量作用 T0 时间，在一个开关周期 Ts 内：')

add_code(doc, [
    '  伏秒平衡：  Vref · Ts  =  V1 · T1  +  V2 · T2  +  0 · T0',
    '  时间约束：  T1 + T2 + T0  =  Ts',
], 1)
doc.add_paragraph()

para(doc, '把两个方程联立，解出 T1、T2（以幅值和角度表示）：')
add_code(doc, [
    '  T1 = (√3 · |Vref| · Ts / Vdc) · sin(60° − θ)',
    '  T2 = (√3 · |Vref| · Ts / Vdc) · sin(θ)',
    '  T0 = Ts − T1 − T2',
], 1)
doc.add_paragraph()

para(doc, '**注意**：这组公式只对扇区 I 成立。另外 5 个扇区各有不同的公式（因为边界矢量不同、'
          '角度基准不同），这就是「扇区法」要判扇区的原因——不判扇区就没法套公式。')

# -------- 4.3 经典扇区法 --------
h2(doc, '4.3  经典扇区法：怎么判、怎么算')

h3(doc, '4.3.1  扇区判断')

para(doc, '最常用的方法是「符号判断法」，定义三个辅助量：')
add_code(doc, [
    '  A = Vβ',
    '  B = (√3 · Vα − Vβ) / 2',
    '  C = (−√3 · Vα − Vβ) / 2',
    '',
    '  N = 4·[A > 0] + 2·[B > 0] + [C > 0]      （[x] 表示 x 为真时取 1）',
], 1)
doc.add_paragraph()

para(doc, 'N 只会取 1~6（不会出现 0 或 7），对应关系：')
add_tbl(doc, ['N', '扇区', '角度范围', '两个边界矢量'], [
    ['3', 'I', '0° ~ 60°', 'V1, V2'],
    ['1', 'II', '60° ~ 120°', 'V2, V3'],
    ['5', 'III', '120° ~ 180°', 'V3, V4'],
    ['4', 'IV', '180° ~ 240°', 'V4, V5'],
    ['6', 'V', '240° ~ 300°', 'V5, V6'],
    ['2', 'VI', '300° ~ 360°', 'V6, V1'],
], widths=[1.6, 1.8, 4.0, 5.0])

doc.add_paragraph()
para(doc, '**为什么这个公式能判出扇区**：A/B/C 三个量的符号组合，实际上是在判断 '
          'Vref 落在哪两条边界线的哪一侧。三个符号有 2³=8 种组合，其中 6 种有效（对应 6 个扇区），'
          '另外 2 种（全正、全负）在几何上不可能出现。', size=9.5)

h3(doc, '4.3.2  扇区法的计算流程')

add_code(doc, [
    '① 判扇区       → 得到 N（1~6）',
    '② 算 X/Y/Z      → X = √3·Ts·Vβ/Vdc',
    '                    Y = Ts·( √3·Vβ/2 + 3·Vα/2 ) / Vdc',
    '                    Z = Ts·( √3·Vβ/2 − 3·Vα/2 ) / Vdc',
    '③ 按扇区查表    → 从 (X,Y,Z) 里挑出哪个是 T1、哪个是 T2',
    '④ 算 T0/T7     → T0 = T7 = (Ts − T1 − T2) / 2',
    '⑤ 按扇区排占空比 → 每个扇区的三相排列顺序不同',
    '⑥ 写入 CCR',
], 1)
doc.add_paragraph()

para(doc, '**代码量**：约 80 行，包含 6 个分支、每个分支一套公式。'
          '写成表格驱动可以压缩到 40 行左右，但仍然需要判扇区 + 查表。')

# -------- 4.4 min-max 注入 --------
h2(doc, '4.4  min-max 注入：跳过扇区的做法')

h3(doc, '4.4.1  直觉理解')

para(doc, '先抛开数学，用直觉想一个问题：')
para(doc, '**三相电压 va/vb/vc 之和恒为 0**（因为反 Clarke 从 α/β 来，保证了这个性质）。'
          '而逆变器输出的是线电压——**线电压只取决于三相之间的差值，跟三相共同抬高多少无关**。', bold=True)

doc.add_paragraph()
para(doc, '所以：**给三相同时加一个任意的共模量，线电压完全不变**。这就是「自由度」。')
add_code(doc, [
    '  va\' = va + voff',
    '  vb\' = vb + voff        线电压 (va\' − vb\') = (va − vb)，voff 被消掉了',
    '  vc\' = vc + voff',
], 1)
doc.add_paragraph()

para(doc, '既然线电压不变，那**怎么选 voff 最划算**？答案是：'
          '选一个让 vmax 和 vmin 关于 0 对称的 voff——这样三相占空比正好撑满 0~1 区间，'
          '调制范围最大。')

add_code(doc, [
    '  要满足：(vmax + voff) = −(vmin + voff)',
    '  解得：  voff = −(vmax + vmin) / 2',
], 1)
doc.add_paragraph()

para(doc, '**这就是 foc_svpwm() 第 74 行的全部来历。**')

h3(doc, '4.4.2  数学推导：为什么这等价于 SVPWM')

para(doc, '以扇区 I（θ ∈ [0°,60°]）为例，三相电压的表达式为：')
add_code(doc, [
    '  va = Vm · cos(θ)',
    '  vb = Vm · cos(θ − 120°)',
    '  vc = Vm · cos(θ + 120°)',
], 1)
doc.add_paragraph()

para(doc, '在扇区 I 内，va 最大、vc 最小（这一点可以验证：θ=30° 时 va=Vm·0.866、'
          'vb=Vm·0、vc=−Vm·0.866，确实是 va 最大 vc 最小）。代入 voff：')
add_code(doc, [
    '  voff = −(va + vc) / 2',
    '       = −Vm·[cos(θ) + cos(θ+120°)] / 2',
    '       = −Vm·[2·cos(θ+60°)·cos(60°)] / 2        （和差化积）',
    '       = −Vm·cos(θ+60°)/2',
], 1)
doc.add_paragraph()

para(doc, '把三相电压加上 voff，再归一化成占空比：')
add_code(doc, [
    '  da = 0.5 + [Vm·cos(θ) − Vm·cos(θ+60°)/2] / Vdc',
    '     = 0.5 + Vm·[cos(θ) − cos(θ+60°)/2] / Vdc',
], 1)
doc.add_paragraph()

para(doc, '而扇区法算出的 Ta 为：')
add_code(doc, [
    '  Ta = (T1 + T2 + T0) / Ts',
    '     = 0.5 + (√3·Vm/Vdc)·sin(θ+60°)      （经过三角恒等式化简）',
], 1)
doc.add_paragraph()

para(doc, '这两个表达式**是同一个函数**——可以展开验证：'
          'cos(θ) − cos(θ+60°)/2 = 0.75·cos(θ) + (√3/4)·sin(θ)，'
          '而 (√3/2)·sin(θ+60°) = 0.75·cos(θ) + (√3/4)·sin(θ)，两者相等。', size=9.5)

para(doc, '**这就是等价性的证明**：min-max 注入 ≡ 对称七段式 SVPWM（T0 = T7）。', bold=True)

# -------- 4.5 等价条件与差异 --------
h2(doc, '4.5  等价的前提与两者的真实差异')

para(doc, '等价**不是无条件的**，必须满足：')
add_tbl(doc, ['条件', '说明'], [
    ['零矢量对称分配', 'T0 = T7。如果 T0≠T7（比如 DPWM），min-max 中点注入就不再等价'],
    ['线性区', '|Vref| ≤ Vdc/√3。进入过调制后，min-max 会靠 clamp 硬截，波形失真'],
    ['等幅值 Clarke', '如果改用等功率变换，系数不同，需要相应调整'],
], widths=[4.0, 12.6])

doc.add_paragraph()
para(doc, '两者的工程差异：')
add_tbl(doc, ['维度', '扇区法', 'min-max 注入（本项目）'], [
    ['代码量', '约 80 行，6 个分支', '**约 15 行，无分支**'],
    ['中断开销', '符号判断 + 乘法 + 查表', '**2 次比较 + 1 次加法**'],
    ['可读性', '差（每个扇区公式不同）', '**好（一眼看懂共模注入）**'],
    ['移植性', '差（要重写 6 个公式）', '**好（纯数学，与平台无关）**'],
    ['调试难度', '高（6 个分支要逐个验）', '**低（只有一条路径）**'],
    ['支持过调制', '✅ 容易（按扇区延长矢量时间）', '❌ 只能 clamp'],
    ['支持死区补偿', '✅ 自然（知道矢量状态+电流方向）', '🟡 要额外算电流符号'],
    ['支持 DPWM', '✅ 容易（T0/T7 独立分配）', '❌ 要改注入策略'],
], widths=[3.4, 6.0, 7.2])

doc.add_paragraph()
para(doc, '**本项目的选择依据**：常规 FOC 线性区 + 20 kHz 中断 + MCU 算力有限，'
          '所以选 min-max——用 15 行换 80 行的等价功能，还能保证中断不超时。'
          '如果以后要做过调制或 DPWM，会切回扇区法。', size=9.5)

# -------- 4.6 代码逐行对照 --------
h2(doc, '4.6  代码与公式的逐行对照')

add_tbl(doc, ['公式', '代码（foc_core.c）', '行号'], [
    ['va = Vα', 'va = alpha;', '61'],
    ['vb = −Vα/2 + (√3/2)·Vβ', 'vb = -0.5f * alpha + FOC_SQRT3_2 * beta;', '62'],
    ['vc = −Vα/2 − (√3/2)·Vβ', 'vc = -0.5f * alpha - FOC_SQRT3_2 * beta;', '63'],
    ['vmax = max(va,vb,vc)', 'vmax = va; if (vb > vmax) vmax = vb; if (vc > vmax) vmax = vc;', '66-68'],
    ['vmin = min(va,vb,vc)', 'vmin = va; if (vb < vmin) vmin = vb; if (vc < vmin) vmin = vc;', '70-72'],
    ['voff = −(vmax+vmin)/2', 'voff = -0.5f * (vmax + vmin);', '74'],
    ['da = (va+voff)/Vdc + 0.5', 'duty[0] = (va + voff) * inv_vdc + 0.5f;', '77'],
    ['db = (vb+voff)/Vdc + 0.5', 'duty[1] = (vb + voff) * inv_vdc + 0.5f;', '78'],
    ['dc = (vc+voff)/Vdc + 0.5', 'duty[2] = (vc + voff) * inv_vdc + 0.5f;', '79'],
    ['钳位 0~1', 'duty[i] = foc_clampf(duty[i], 0.0f, 1.0f);', '82-84'],
], widths=[4.8, 8.8, 2.0])

# -------- 4.7 自测验证 --------
h2(doc, '4.7  用自测代码验证最大调制比')

para(doc, 'foc_core_selftest() 的第 4 组测试（第 147~160 行）直接验证了最大调制比：')

add_code(doc, [
    'float vmax_lin = 12.0f / FOC_SQRT3;   /* 6.928 V */',
    'foc_svpwm(vmax_lin, 0.0f, 12.0f, duty);',
    '/* 期望：hi ≈ 0.9333, lo ≈ 0.0667 */',
], 147)

para(doc, '手算验证：')
add_code(doc, [
    'Vα = 12/√3 = 6.928 V, Vβ = 0',
    'va = 6.928',
    'vb = −0.5 × 6.928 + 0.866 × 0 = −3.464',
    'vc = −0.5 × 6.928 − 0.866 × 0 = −3.464',
    '',
    'vmax = 6.928, vmin = −3.464',
    'voff = −(6.928 + (−3.464)) / 2 = −1.732',
    '',
    'da = (6.928 − 1.732)/12 + 0.5 = 0.4330 + 0.5 = 0.9330  ✓',
    'db = (−3.464 − 1.732)/12 + 0.5 = −0.4330 + 0.5 = 0.0670 ✓',
    'dc = 0.0670  ✓',
], 1)
doc.add_paragraph()

para(doc, '**如果最大调制比只有 Vdc/2（即 SPWM）**，输入 Vα = 6.0 V 时 da 就已经等于 1.0，'
          '再大就钳位失真。而这里 Vα 可以到 6.928 V 才到 0.933——**多出来的 15.5% 就是 SVPWM 的贡献**。')

# -------- 4.8 波形验证 --------
h2(doc, '4.8  实测波形验证')

para(doc, '用逻辑分析仪抓 PA8/PA9/PA10 三路 PWM，采样率 2 MS/s、抓 1 秒，可以得到：')
add_tbl(doc, ['观察点', '预期', '实测'], [
    ['三路频率', '都是 20 kHz', '✅ 20 kHz（周期 50 µs）'],
    ['占空比范围', '在 25%~75% 之间摆动', '✅ 符合（IDLE 时恰好 50%）'],
    ['相位关系', '三路错开 120°', '✅ 错开'],
    ['占空比调制', '按正弦缓慢变化（电频率 1 Hz）', '✅ 可见包络变化'],
], widths=[3.6, 6.0, 7.0])

doc.add_paragraph()
para(doc, '波形图见项目 README 的「实测波形与测试数据」章节：'
          'SVPWM_三相PWM波形_20kHz.png。')

para(doc, '**为什么占空比是 25%~75% 而不是 0%~100%**：因为注入共模后，三相占空比以 50% 为中心摆动。'
          '在额定电压 7.2 V（60% 母线）时，最大摆动到 50% ± 30%。'
          '只有在最大调制比 Vdc/√3 时才会摆到 6.67%~93.3%。', size=9.5)

# -------- 4.9 面试要点 --------
h2(doc, '4.9  这一章要能回答的问题')

add_tbl(doc, ['问题', '答案要点'], [
    ['SVPWM 怎么判断扇区？',
     '本项目的实现**不判扇区**——用 min-max 中点注入。共模偏移 voff=-(vmax+vmin)/2 在数学上等价于对称七段式的零矢量分配。经典扇区法是 N = 4[A>0]+2[B>0]+[C>0]，N=1~6 对应 6 个扇区'],
    ['为什么不判扇区也能对？',
     '因为三相电压之和恒为 0，加共模量不改变线电压；选 voff 让 vmax/vmin 对称，就能撑满调制范围。六个扇区的公式化简后都收敛到同一个式子'],
    ['两种方法结果一样吗？',
     '**在线性区、零矢量对称分配（T0=T7）时，逐位相同**。但过调制、DPWM 时不等价'],
    ['SVPWM 比 SPWM 强在哪？',
     '最大调制比从 Vdc/2 提高到 Vdc/√3，多 15.5%；同母线电压下能多 15.5% 的转速/力矩余量'],
    ['min-max 有什么缺点？',
     '不支持过调制（只能 clamp 失真）、死区补偿要额外算电流符号、不能直接做 DPWM'],
    ['20 kHz 中断里为什么用这个？',
     '代码 15 行无分支 vs 扇区法 80 行 6 分支，中断开销小很多，能保证不超时'],
], widths=[4.4, 12.2])

print('第 4 章 完成')

# ======================================================================
# 第 5 章  控制器 foc_ctrl.c
# ======================================================================
chapter(doc, '第 5 章  控制器 foc_ctrl.c')

para(doc, '这个文件实现了 PI 控制器和三环串级的逻辑。核心只有两个函数值得细看：'
          '**foc_pi_step()（带抗积分饱和）** 和 **foc_ctrl_current_loop()（电流环）**，'
          '其余都是配置和调度代码。')

# -------- 5.1 PI 初始化 --------
h2(doc, '5.1  foc_pi_init()  /  foc_pi_reset()')

func_block(doc, 'foc_ctrl.c', 'foc_pi_init',
    '初始化一个 PI 控制器：设增益、清积分、设输出限幅、设积分限幅。',
    'void foc_pi_init(foc_pi_t *pi, float kp, float ki, float out_min, float out_max)',
    '手写', True, 29, 40,
    explain=[
        ['31-32', 'pi->kp = kp; pi->ki = ki;', '比例增益和积分增益'],
        ['33', 'pi->integral = 0.0f;', '积分器清零（上电或切模式时必须清，否则会带着历史累积）'],
        ['34-35', 'pi->out_min / out_max', '输出限幅，防止 PI 输出超过执行机构能力'],
        ['37-38', 'pi->i_term_min / i_term_max', '**积分项单独限幅**（抗饱和第一步）。默认等于输出范围'],
        ['39', 'pi->i_sep_thresh = 0.0f;',
         '积分分离阈值，**默认 0 = 禁用**。这是实验功能，试过但失败（见 5.3 节说明）'],
    ],
    note='注意「输出限幅」和「积分限幅」是两套独立的东西。输出限幅管最终结果，'
         '积分限幅管积分器本身——只用输出限幅是不够的，积分器会继续累积（windup）。')

func_block(doc, 'foc_ctrl.c', 'foc_pi_reset',
    '只清零积分器，不动增益和限幅。切换控制模式时调用。',
    'void foc_pi_reset(foc_pi_t *pi)',
    '手写', True, 42, 45,
    explain=[
        ['44', 'pi->integral = 0.0f;', '一行搞定——积分器是唯一需要清零的状态'],
    ])

# -------- 5.2 PI 步进 --------
doc.add_page_break()
h2(doc, '5.2  foc_pi_step()  —— PI 运算 + 双重抗饱和  ★核心')

para(doc, '这是整个项目被调用最频繁的函数（1 kHz × 最多 4 个 PI）。'
          '看似简单，但里面有三层保护逻辑，每一层都有实际用途。')

func_block(doc, 'foc_ctrl.c', 'foc_pi_step',
    '给定误差和步长，算出 PI 输出。内部做了三重抗积分饱和处理。',
    'float foc_pi_step(foc_pi_t *pi, float error, float dt)',
    '手写', True, 47, 93,
    highlights={49, 65, 69, 73, 75, 79, 80, 84, 86},
    explain=[
        ['49', 'float p_term = pi->kp * error;', '比例项：P = Kp × 误差'],
        ['53-64', '/* INTEGRAL SEPARATION [EXPERIMENTAL - DISABLED] */',
         '**实验性功能，默认禁用**。思路是「误差大时冻结积分器，防止积分累积导致超调」。'
         '**实测失败**：位置环的积分器是唯一能消除稳态误差的机制，冻结后轴停在离目标差一截的地方。'
         'i_sep_thresh 全程为 0，所以这个分支是死代码，保留作为文档'],
        ['65-70', 'if (i_sep_thresh > 0 && |error| > thresh) i_new = integral; else i_new = integral + ki·error·dt;',
         '积分更新的实际代码。正常情况走 else 分支'],
        ['72-73', 'i_new = foc_clampf(i_new, i_term_min, i_term_max);',
         '**抗饱和第一层：积分项限幅**。积分器本身不能无限增长。'
         '这是最基础也最重要的一层'],
        ['75', 'out = p_term + i_new;', '输出 = P + I'],
        ['77-89', 'if (out > out_max) { out = out_max; if (error > 0) i_new = integral; } ...',
         '**抗饱和第二层：条件积分**。当输出已经饱和、且误差方向与饱和方向一致时，'
         '**撤销这一步的积分**（i_new 回滚到旧值）。这样积分器不会在饱和期间继续累积，'
         '误差反向后能立刻退饱和'],
        ['91', 'pi->integral = i_new;', '保存积分器状态'],
        ['92', 'return out;', '返回限幅后的输出'],
    ],
    note='为什么需要两层抗饱和：只用积分限幅的话，积分器会一直顶在限幅值上，'
         '误差反向后要花很久才能退下来（表现为「过冲后回不来」）；'
         '加条件积分后，饱和期间积分器不再增长，退出更快。')

para(doc, '**抗饱和的直观理解**：')
para(doc, '想象你在推一扇门，门已经顶到墙了（输出饱和）。你继续用力（误差还在），'
          '但门不会动得更远——这时候聪明的做法是**不要再增加力气**，'
          '否则等门松开时你会冲过头。条件积分就是这个「别再增加力气」的逻辑。', size=9.5)

# -------- 5.3 控制器初始化 --------
doc.add_page_break()
h2(doc, '5.3  foc_ctrl_init()  —— 所有环的增益都在这里')

func_block(doc, 'foc_ctrl.c', 'foc_ctrl_init',
    '初始化控制器结构体：清零目标值、设限幅、配置四个 PI 的增益。',
    'void foc_ctrl_init(foc_ctrl_t *c)',
    '手写', True, 99, 137,
    highlights={116, 117, 118, 123, 124, 129, 134, 136},
    explain=[
        ['101-104', 'target_id / target_iq / target_vel / target_pos = 0',
         '四个目标值清零。注意 target_id 恒为 0——表贴式 PMSM 不需要 d 轴电流'],
        ['106-109', 'id_meas / iq_meas / vel_meas / pos_meas = 0', '四个反馈值清零'],
        ['111-113', 'vd / vq / theta_e = 0', '输出电压和电角度清零'],
        ['116', 'c->i_limit = LIMIT_I_DEBUG;',
         '**初始限幅用调试值 0.3 A**（保守），调好后再提到 0.5 A。这是安全的做法'],
        ['117', 'c->v_limit = MOTOR_V_RATED * LIMIT_V_DUTY_PCT * 0.01f;',
         '**电压上限 = 12 × 60% = 7.2 V**。圆形限幅用这个值'],
        ['118', 'c->speed_limit = LIMIT_SPEED_RAD_S;', '速度上限 300 rad/s'],
        ['123', 'foc_pi_init(&c->pi_id, 0.50f, 10.0f, ...)',
         '**d 轴电流环：Kp=0.50, Ki=10.0**。Kp 比 q 轴大，因为 d 轴目标恒为 0，可以用更硬的增益压住'],
        ['124', 'foc_pi_init(&c->pi_iq, 0.20f, 10.0f, ...)',
         '**q 轴电流环：Kp=0.20, Ki=10.0**。q 轴要跟随时变指令，Kp 小一点更稳'],
        ['129', 'foc_pi_init(&c->pi_vel, 0.80f, 8.00f, ...)',
         '**速度环：Kp=0.80, Ki=8.00**。输入 rad/s 误差，输出安培'],
        ['134', 'foc_pi_init(&c->pi_pos, 3.0f, 0.40f, ...)',
         '**位置环：Kp=3.0, Ki=0.40**。输入 rad 误差，输出 rad/s'],
        ['136', 'c->mode = FOC_MODE_STOP;', '初始模式为停止'],
    ],
    note='这四组增益是**实测调出来的**，不是抄的。原始参考值来自 M创动工坊 的例程，'
         '在实机上大改过——尤其位置环的 ki 从 0.5 降到 0.4，是为了减小超调。')

para(doc, '**调参顺序为什么是「从内到外」**：')
add_tbl(doc, ['顺序', '环', '为什么先调它'], [
    ['1', '电流环', '最内层、最快。它的带宽决定了整个系统的响应上限'],
    ['2', '速度环', '依赖电流环已经稳定。如果电流环有振荡，速度环永远调不好'],
    ['3', '位置环', '最外层、最慢。依赖速度环已经稳定'],
], widths=[1.6, 2.4, 10.6])
doc.add_paragraph()
para(doc, '**经验法则**：外层环的带宽应该是内层的 1/5 ~ 1/20，否则串级会振荡。'
          '本项目三环同样是 1 kHz，实际上没有拉开这个比例——这是已知的局限，'
          '理想情况电流环应该跑 20 kHz。', size=9.5)

# -------- 5.4 模式切换 --------
h2(doc, '5.4  foc_ctrl_set_mode()  —— 切模式时清积分')

func_block(doc, 'foc_ctrl.c', 'foc_ctrl_set_mode',
    '切换控制模式。如果模式真的变了，清积分器并清输出电压。',
    'void foc_ctrl_set_mode(foc_ctrl_t *c, foc_mode_t mode)',
    '手写', True, 147, 156,
    explain=[
        ['149', 'if (c->mode != mode) {', '只有真正改变模式才做清理（重复设同一模式不做事）'],
        ['150', 'foc_ctrl_reset_integrators(c);', '**清四个 PI 的积分器**。不清的话，从力矩模式切到位置模式会带着历史的积分值，导致突然冲出去'],
        ['151-152', 'c->vd = 0; c->vq = 0;', '输出电压清零'],
        ['153', 'c->theta_e = c->theta_e;   /* keep the angle */',
         '**注释很有意思**：这一行实际上什么也没做（自赋值），但它记录了「电角度不能随模式切换而清零」这个约束。'
         '角度是连续物理量，清零会让磁场突然跳 90°'],
        ['155', 'c->mode = mode;', '记录新模式'],
    ],
    note='第 153 行是个「用自赋值当注释」的写法。虽然编译器可能警告，'
         '但它明确表达了「这里曾经想清角度但是不能清」的设计意图。')

# -------- 5.5 电流环 --------
doc.add_page_break()
h2(doc, '5.4.1  foc_ctrl_reset_integrators()  —— 清所有积分器')

func_block(doc, 'foc_ctrl.c', 'foc_ctrl_reset_integrators',
    '把四个 PI 的积分器全部清零。切模式时调用。',
    'void foc_ctrl_reset_integrators(foc_ctrl_t *c)',
    '手写', True, 139, 145,
    explain=[
        ['141-144', 'foc_pi_reset(&c->pi_id); ... pi_iq; ... pi_vel; ... pi_pos;',
         '四个 PI 逐个清零。为什么不能只清当前模式的：因为切回来时旧的积分值还在，会导致突然的力矩冲击'],
    ],
    note='这个函数很关键——如果不清理，从速度模式切到位置模式时，'
         '速度环的积分器里可能还留着上一种模式累积的 0.4 A，一进入位置模式就会突然输出 0.4 A 的力矩。')

h2(doc, '5.5  foc_ctrl_current_loop()  —— 电流环  ★核心')

para(doc, '这是三环的最内环，也是 FOC 真正「干活」的地方——'
          '它决定给电机加多少电压，才能让电流跟上指令。')

func_block(doc, 'foc_ctrl.c', 'foc_ctrl_current_loop',
    '用两个 PI 分别调节 Id 和 Iq，输出 Vd/Vq，并做圆形限幅。',
    'void foc_ctrl_current_loop(foc_ctrl_t *c, float dt)',
    '手写', True, 162, 189,
    highlights={167, 173, 175, 180, 181, 183, 184, 187, 188},
    explain=[
        ['167-170', 'pi_id.out_max = v_limit; pi_iq.out_max = v_limit;',
         '**每次调用都同步限幅**——因为 v_limit 可能在运行中改变（比如改了母线电压）'],
        ['172', '/* Id is normally regulated to zero */',
         '注释点明：表贴式 PMSM 的 Id 目标恒为 0，因为 d 轴电流只增加铜损、不产生力矩'],
        ['173', 'vd_cmd = foc_pi_step(&c->pi_id, c->target_id - c->id_meas, dt);',
         '**d 轴 PI**：误差 = 目标 Id(0) − 实测 Id，输出 Vd'],
        ['174', '/* Iq produces torque: T = Kt * Iq */',
         '力矩与 q 轴电流成正比——这是 FOC 的核心结论'],
        ['175', 'vq_cmd = foc_pi_step(&c->pi_iq, c->target_iq - c->iq_meas, dt);',
         '**q 轴 PI**：误差 = 目标 Iq − 实测 Iq，输出 Vq'],
        ['177-179', '/* circular voltage limiting ... */',
         '下面是**圆形电压限幅**——这是本项目的一个设计亮点'],
        ['180', 'vmag = sqrtf(vd_cmd*vd_cmd + vq_cmd*vq_cmd);',
         '算电压矢量的**幅值**（圆的半径）'],
        ['181', 'if (vmag > c->v_limit && vmag > 1e-6f) {',
         '如果幅值超过上限（且不为零，防止除零）就限幅'],
        ['182', 'scale = c->v_limit / vmag;', '缩放系数'],
        ['183-184', 'vd_cmd *= scale; vq_cmd *= scale;',
         '**vd 和 vq 按同一比例缩小**——这样矢量的**方向（角度）不变**，只缩短长度。'
         '对电流环来说，方向比幅值更重要（方向错了力矩就错了）'],
        ['187-188', 'c->vd = vd_cmd; c->vq = vq_cmd;', '保存结果，供反 Park 使用'],
    ],
    note='对比「分别限幅」（vd 和 vq 各自钳到 ±v_limit）：那样会改变矢量角度，'
         '导致磁场方向错乱。**圆形限幅保方向**是伺服驱动的标准做法。')

para(doc, '**为什么用圆形而不是方形限幅**：')
add_code(doc, [
    '  方形限幅（错误）：         圆形限幅（本项目）：',
    '    vq ↑                       vq ↑',
    '      │  ┌────┐                  │    ╭───╮',
    '      │  │    │  超出的角        │   ╱     ╲',
    '      │  │ ●→ │  度会被改变      │  │   ●→  │  角度保持',
    '      │  └────┘                  │   ╲     ╱',
    '      └────────→ vd              └────╰───╯──→ vd',
], 1)
doc.add_paragraph()

para(doc, 'SVPWM 的线性区本身就是一个圆（六边形的内切圆），所以**电压约束天然是圆形的**。'
          '用方形限幅会让某些角度下的实际输出超出 SVPWM 能力，导致波形失真。', size=9.5)

# -------- 5.6 外环 --------
doc.add_page_break()
h2(doc, '5.6  foc_ctrl_outer_loops()  —— 速度环与位置环')

para(doc, '这个函数用 switch 按当前模式决定「外环要不要跑、跑哪个」。'
          '理解它的关键是：**三种模式下的串级层数不同**。')

add_tbl(doc, ['模式', '串级层数', '启用了哪些环', '代码分支'], [
    ['FOC_MODE_STOP', '0', '全部清零', '第 199-202 行'],
    ['FOC_MODE_TORQUE', '1 环', '只有电流环（直接给 target_iq）', '第 204-224 行'],
    ['FOC_MODE_VELOCITY', '2 环', '速度环 → 电流环', '第 226-230 行'],
    ['FOC_MODE_POSITION', '3 环', '位置环 → 速度环 → 电流环', '第 232-278 行'],
], widths=[4.0, 2.4, 6.4, 3.8])

doc.add_paragraph()

func_block(doc, 'foc_ctrl.c', 'foc_ctrl_outer_loops',
    '按模式调度外环：力矩模式只做超速保护，速度模式跑速度环，位置模式跑位置环+速度环。',
    'void foc_ctrl_outer_loops(foc_ctrl_t *c, float dt)',
    '手写', True, 195, 287,
    highlights={199, 204, 212, 216, 222, 226, 229, 232, 238, 243, 271, 274, 276, 286},
    explain=[
        ['197', 'switch (c->mode) {', '按模式分派'],
        ['199-202', 'case FOC_MODE_STOP: target_vel = 0; target_iq = 0;',
         '停止模式：目标和电流指令都清零'],
        ['204-224', 'case FOC_MODE_TORQUE: {...超速折叠...}',
         '**力矩模式**。本来只需 `target_iq = 指令值` 就够了，但这里加了一段「超速折叠」保护（见 9.3 节）'],
        ['212-213', 'float f = 1.0f; float av = |vel_meas|;', 'f 是衰减系数，av 是转速绝对值'],
        ['214', 'const float v_knee = 120.0f;', '**拐点转速 120 rad/s（约 1146 rpm）**'],
        ['216-221', 'if (av > v_knee) { f = v_knee/av; if (f < 0.05f) f = 0.05f; }',
         '超过拐点后按比例衰减电流。最低保留 5%（不完全切断，避免突然失去力矩）'],
        ['222', 'target_iq = clamp(target_iq * f, ±i_limit);', '应用衰减'],
        ['226-230', 'case FOC_MODE_VELOCITY: target_iq = pi_step(&pi_vel, target_vel − vel_meas)',
         '**速度模式（2 环）**：速度误差 → 速度环 PI → Iq 指令'],
        ['232-278', 'case FOC_MODE_POSITION: {...}',
         '**位置模式（3 环）**——最重要的分支'],
        ['237-239', 'perr = clamp(target_pos − pos_meas, ±LIMIT_POS_ERR_RAD);',
         '**位置误差**，限幅到 ±2π（一圈）。防止大行程时误差过大导致速度指令爆掉'],
        ['241-243', 'vcmd = pi_step(&pi_pos, perr, dt);',
         '**位置环 PI**：位置误差 → 速度指令 vcmd'],
        ['245-266', '/* FRICTION COMPENSATION [DISABLED] */',
         '**摩擦补偿，已禁用**。思路是「误差大时强制给最低速度 0.8 rad/s，跳过静摩擦死区」。'
         '**实测失败**：强制最低速度与 PI 的 P 项冲突，产生正反馈，导致电机狂转 57 圈'],
        ['267', '(void)0;', '占位语句，保持语法完整'],
        ['268-271', 'c->pi_pos.i_sep_thresh = 0.0f;',
         '**显式关闭积分分离**（详见 5.2 节的说明）'],
        ['273-276', 'target_iq = pi_step(&pi_vel, vcmd − vel_meas, dt);',
         '**速度环 PI**：速度误差 → Iq 指令。注意这里用的是位置环输出的 vcmd 作为目标'],
        ['285-286', 'c->target_id = 0.0f;', '**所有模式下 Id 目标都恒为 0**（表贴式 PMSM）'],
    ],
    note='这段代码里有两处「试过但失败」的功能（摩擦补偿、积分分离），'
         '都保留了完整注释。这比直接删掉更有价值——它记录了设计边界，'
         '也说明作者知道正确解法是梯形速度规划。')

para(doc, '**位置模式的完整数据流**：')
add_code(doc, [
    'target_pos ──┐',
    '             ├─► 位置误差 perr ─► [位置环 PI] ─► vcmd',
    'pos_meas ◄───┘                                       │',
    '                                                     ▼',
    'target_vel = 0 ──────────────► 速度误差 ─► [速度环 PI] ─► target_iq',
    'vel_meas ◄────────────────────┘                          │',
    '                                                          ▼',
    'target_id = 0 ────────────────────────────► [电流环] ─► Vd/Vq',
    'id_meas / iq_meas ◄────────────────────────┘',
], 1)
doc.add_paragraph()

para(doc, '⚠️ 注意：位置模式下**速度环的目标不是 target_vel，而是 vcmd**（位置环的输出）。'
          '这就是「串级」的含义——外环的输出成为内环的输入。', size=9.5)

# -------- 5.7 力矩估算 --------
h2(doc, '5.7  foc_ctrl_torque_estimate()  —— 力矩估算')

func_block(doc, 'foc_ctrl.c', 'foc_ctrl_torque_estimate',
    '用实测的 q 轴电流乘以转矩常数，估算当前输出力矩。',
    'float foc_ctrl_torque_estimate(const foc_ctrl_t *c)',
    '手写', True, 293, 296,
    explain=[
        ['295', 'return MOTOR_KT * c->iq_meas;',
         '**T = Kt × Iq**。Kt = 0.0434 N·m/A，所以 200 mA 对应 8.68 mN·m'],
    ],
    note='这个函数目前没有在主流程里调用，它是给「力矩显示」或「力控」用的接口。'
         '要做到真正的力控（阻抗控制），就用这个估算值做闭环反馈——不需要额外的力矩传感器。')

para(doc, '**这个函数的意义**：它让「用电流估算力矩」成为一个可用的接口。'
          '200 mA × 0.0434 = 8.68 mN·m，这个量级刚好能驱动 12 cm 连杆上的 15 g 配重'
          '（重力矩 = 0.015 × 9.8 × 0.12 = 17.6 mN·m，需要约 400 mA）。')

print('第 5 章 完成')

# ======================================================================
# 第 6 章  三环控制专题
# ======================================================================
chapter(doc, '第 6 章  三环控制专题')

para(doc, '本章不讲代码，讲「为什么这么设计」。如果你被问「为什么用 PI 不用 PID」'
          '「三个环的带宽怎么定」，答案在这里。')

h2(doc, '6.1  为什么是串级而不是并联')

para(doc, '三个环不是并联的，而是**串联**（外环输出 = 内环输入）：')
add_code(doc, [
    '位置环       速度环        电流环       功率级',
    '  │            │             │            │',
    '  ├─ vcmd ────►│             │            │',
    '  │            ├─ iq_cmd ───►│            │',
    '  │            │             ├─ Vd/Vq ───►│',
    '  │            │             │            ├─► 力矩',
    '  │◄── 位置 ───┤◄── 转速 ────┤◄── 电流 ───┤',
], 1)
doc.add_paragraph()

para(doc, '**串级的好处**：')
add_tbl(doc, ['好处', '说明'], [
    ['每层只管一件事', '位置环只管「该走多快」，速度环只管「该用多大力」，电流环只管「该加多少电压」'],
    ['内环快速抑制扰动', '负载突变时，电流环立刻响应，不需要等外环反应过来'],
    ['限幅更自然', '每层的输出限幅就是下一层的输入上限（比如电流环限幅 0.5 A = 最大力矩）'],
    ['调试更容易', '从内到外逐个调，每调一层都有明确的判据'],
], widths=[4.0, 12.6])

h2(doc, '6.2  为什么用 PI 不用 PID')

para(doc, '这是面试必问题。本项目的答案是：**三个环都用 PI，是有意为之**。')

add_tbl(doc, ['环', '用 D 会怎样', '结论'], [
    ['电流环', '电流信号本身带 PWM 开关噪声，D 项会把这个噪声放大几十倍，'
               '直接导致输出剧烈抖动', '**绝对不能用 D**'],
    ['速度环', '速度是由位置差分得到的，本身已经是噪声放大的量。再加 D 相当于二次放大噪声。'
               '而且速度环内部已经有一个积分环节（电流环）', '**不建议用 D**'],
    ['位置环', '理论上可以用 D 增加阻尼、减小超调。本项目**试过**，但效果不如前馈补偿，'
               '而且调参更麻烦', '**试过，不用**'],
], widths=[2.4, 10.0, 4.2])

doc.add_paragraph()
para(doc, '**面试标准回答**：')
para(doc, '「三个环我都用 PI，是有依据的：'
          '**电流环**的电流信号带 PWM 开关噪声，D 项会放大噪声——这是教科书级的禁忌；'
          '**速度环**的速度是位置差分出来的，本身噪声就大，而且内环已有积分环节，不需要再加 D；'
          '**位置环**我试过加 D，能减少超调但调参麻烦，**更好的解法是梯形速度规划或速度前馈**，'
          '这才是工业上的标准做法。」', size=9.5)

h2(doc, '6.3  三环的带宽与频率')

para(doc, '理想情况下，内环应该比外环快 5~20 倍。本项目的实际情况：')
add_tbl(doc, ['环', '理想频率', '本项目实际', '评价'], [
    ['电流环', '20 kHz（跟载波同频）', '**1 kHz**', '⚠️ 偏慢，受 ADC 软件轮询限制'],
    ['速度环', '1~2 kHz', '**1 kHz**', '✅ 合理'],
    ['位置环', '100~500 Hz', '**1 kHz**', '⚠️ 偏快（理想应该比速度环慢）'],
], widths=[2.6, 4.4, 3.2, 6.4])

doc.add_paragraph()
para(doc, '**为什么三环同频不理想**：串级控制要求外环带宽明显低于内环，'
          '否则外环会把内环的延迟当成真实误差去纠正，产生振荡。'
          '本项目三环同为 1 kHz，实际效果是「能跑但不理想」——'
          '位置环超调 4.25% 就与此有关。')
para(doc, '**正确的做法**：电流环 20 kHz、速度环 1 kHz、位置环 200 Hz。'
          '这需要先把 ADC 改成硬件触发 + DMA，是明确的下一步优化方向。', size=9.5)

h2(doc, '6.4  抗积分饱和的两种实现')

para(doc, '本项目在 foc_pi_step() 里用了**两层**保护，缺一不可：')

add_tbl(doc, ['层次', '做法', '代码位置', '解决的问题'], [
    ['第一层：积分限幅', '把积分项本身钳到 [i_term_min, i_term_max]',
     'foc_ctrl.c 第 73 行', '防止积分器无限增长'],
    ['第二层：条件积分', '输出饱和且误差方向一致时，撤销这一步的积分',
     'foc_ctrl.c 第 79-89 行', '让积分器在饱和期间停止增长，误差反向后能快速退饱和'],
], widths=[3.0, 5.4, 3.6, 4.6])

doc.add_paragraph()
para(doc, '**只做第一层会怎样**：积分器顶在限幅值上不动，但这个值可能很大'
          '（比如位置环的 300 rad/s）。当误差反向后，PI 需要很长时间才能把这个大积分量'
          '「消化」掉——表现为明显的过冲和回不来。')

h2(doc, '6.5  位置环超调为什么消不掉')

para(doc, '实测位置阶跃超调 4.25%。这个数字不是调参没调好，而是**结构决定的**：')

add_code(doc, [
    '  位置误差 e(t) ──► [位置环 P] ──► vcmd ──► 电机开始加速',
    '                                              │',
    '                    电机有转动惯量 J，不会瞬间停下',
    '                                              │',
    '  e(t) 归零时，vcmd 也归零，但转子还有动能 Jω²/2',
    '                                              │',
    '                    冲过头 → e(t) 变负 → 反向拉回',
    '                                              │',
    '                    形成二阶欠阻尼响应，超调不可避免',
], 1)
doc.add_paragraph()

para(doc, '从超调量反推阻尼比：')
add_code(doc, [
    '  σ% = e^(−πζ/√(1−ζ²)) × 100%',
    '',
    '  σ = 4.25%  →  ζ ≈ 0.72',
    '',
    '  参考：ζ=0.5 → 16%，ζ=0.7 → 4.3%，ζ=1.0 → 0%',
], 1)
doc.add_paragraph()

para(doc, '**ζ≈0.72 是合理值**，不是参数错误。要彻底消除超调有两条路：')
add_tbl(doc, ['方案', '效果', '代价'], [
    ['梯形/S 曲线速度规划', '超调 < 1%', '要实现轨迹规划器，位置环架构改动大'],
    ['位置环加 D 项', '能减少超调', '调参复杂，且 D 项放大编码器噪声'],
    ['速度前馈', '能减少跟随误差', '需要知道轨迹的速度，本质还是规划'],
], widths=[4.4, 4.2, 8.0])

h2(doc, '6.6  圆形电压限幅 vs 分轴限幅')

para(doc, '代码里 vd 和 vq 是按同一比例缩放的（foc_ctrl.c 第 180-185 行），'
          '这叫圆形限幅。为什么不能分别限幅？')

add_code(doc, [
    '  分轴限幅（错误）：              圆形限幅（本项目）：',
    '    vq                              vq',
    '     ↑                               ↑',
    '     │ ┌──────────┐                  │    ╭─────╮',
    '     │ │   ●      │  ← 角度被扭曲    │   ╱   ●─► │ ← 角度保持',
    '     │ │  ╱       │                  │  │        │',
    '     │ └──────────┘                  │   ╲      ╱',
    '     └─────────────→ vd              └────╰────╯──→ vd',
], 1)
doc.add_paragraph()

para(doc, '**物理原因**：SVPWM 的线性区是**圆**（六边形内切圆），不是方。'
          '分轴限幅会让某些角度下的矢量跑到圆外，导致实际输出失真、磁场方向错误。'
          '圆形限幅保证矢量角度正确，只是缩短长度——这才是电流环需要的。', size=9.5)

para(doc, '**代价**：圆形限幅后 vd 和 vq 的幅值都变小了，'
          '理论上某个轴还有余量但用不上。这是「保方向」的必要牺牲。')

print('第 6 章 完成')

# ======================================================================
# 第 7 章  应用层 focapp.c
# ======================================================================
chapter(doc, '第 7 章  应用层 focapp.c')

para(doc, '这是最长的文件（1048 行），包含：时基与调度、状态机、PWM/ADC/编码器初始化、'
          '采样与校准、串口协议、保护逻辑。本章按「数据流顺序」讲，不按文件顺序。')

para(doc, '阅读建议：先看 7.1（20 kHz ISR，很短）→ 7.2（1 kHz 主任务，最核心）→ '
          '7.3~7.6（采样相关）→ 7.7（状态机）→ 7.8（串口）。')

# -------- 7.1 20 kHz ISR --------
h2(doc, '7.1  TIM1_UP_TIM10_IRQHandler()  —— 20 kHz 载波中断')

para(doc, '这个中断每 50 µs 触发一次。**它的全部工作就是「把上一周期算好的占空比写进寄存器」**，'
          '不做任何算法运算。这是本项目最重要的架构决策之一。')

func_block(doc, 'focapp.c', 'TIM1_UP_TIM10_IRQHandler',
    '20 kHz 载波中断：写三路 CCR、每 20 次置一个 1 kHz 标志。',
    'void TIM1_UP_TIM10_IRQHandler(void)',
    '手写', True, 584, 612,
    highlights={586, 595, 599, 605, 609, 610},
    explain=[
        ['586-594', '/* copy encoder A/B levels to PB1/PB12 */',
         '**调试用辅助功能**：把编码器 A/B 电平镜像到 PB1/PB12，供逻辑分析仪观测。'
         '因为编码器 A/B 是开漏输出，直接拔下来接分析仪会失去上拉、读不到信号'],
        ['595-597', 'if (TIM1 更新标志 == RESET) return;',
         '**中断源检查**：TIM1_UP 和 TIM10 共享一个中断向量，'
         '如果不是 TIM1 的更新事件就直接返回'],
        ['598', '__HAL_TIM_CLEAR_FLAG(&s_htim1, TIM_FLAG_UPDATE);', '清标志，否则会反复进中断'],
        ['599', 's_isr_count++;', '中断计数器，用于产生 1 kHz 时基'],
        ['601-604', '/* Deliberately tiny ... */',
         '**这段注释是全文件最重要的设计说明**：故意让 ISR 极小，'
         '把所有算法（ADC/Park/PI/SVPWM）都挪到 1 kHz 的 1kHz 任务里。'
         '原因：在 ISR 里采 ADC 不可靠，而且会超过 50 µs 预算'],
        ['605-607', '__HAL_TIM_SET_COMPARE(... s_ccr[0..2]);',
         '**只做这件事**：把上一周期算好的占空比写进三个捕获比较寄存器。'
         '用 s_ccr[] 缓存而不是直接算，避免 ISR 里做浮点运算'],
        ['609-611', 'if ((s_isr_count % 20) == 0) s_tick_1khz = 1;',
         '每 20 次中断置一次标志 = 20 kHz / 20 = **1 kHz**。'
         '这就是 1 kHz 任务的时间基准'],
    ],
    note='ISR 里只有 3 条写寄存器 + 1 次取模，执行时间约 1~2 µs，占 50 µs 周期的 2~4%。'
         '这就是「中断必须极短」的具体实现。')

para(doc, '**为什么不用 HAL 的 TIM_PeriodElapsedCallback**：直接写 IRQHandler 少一层函数指针调用，'
          '在 20 kHz 中断里每一微秒都值得省。', size=9.5)

# -------- 7.2 1 kHz 主任务 --------
doc.add_page_break()
h2(doc, '7.2  foc_step_1khz()  —— 1 kHz 主任务  ★★★ 全项目最核心')

para(doc, '**这个函数是整个 FOC 的心脏**。它每 1 ms 执行一次，完成从「采电流」到「写占空比」的整条链。'
          '把它彻底读懂了，FOC 就懂了 80%。')

para(doc, '先看整体流程（对照代码行号）：')
add_code(doc, [
    '① 625-642   采三路 ADC → 换算成安培（两相重构）',
    '② 644       机械角 × 极对数 − 偏移 = 电角度',
    '③ 646-650   Clarke → Park → 得到实测 Id/Iq',
    '④ 652-699   状态机：按当前模式算出目标 Vd/Vq',
    '⑤ 706       重新算 sincos（因为状态机可能改了电角度）',
    '⑥ 708-710   反 Park → SVPWM → 写占空比',
], 1)
doc.add_paragraph()

func_block(doc, 'focapp.c', 'foc_step_1khz',
    '1 kHz 控制主任务：采样 → 变换 → 状态机 → 反变换 → SVPWM → 输出。',
    'static void foc_step_1khz(float dt)',
    '手写', True, 617, 711,
    highlights={625, 634, 636, 644, 646, 647, 648, 649, 650, 654, 655, 656, 657, 661, 666, 677, 679, 688, 706, 708, 709, 710},
    explain=[
        ['619-623', '局部变量 raw[3] / ab / vab / dq / vdq / s_th,c_th / duty[3]',
         '**全部在栈上，不用全局**——减少跨函数依赖，也便于重入'],
        ['625', 'if (adc1_read_injected(raw) == 0) {',
         '**第①步：采样**。返回 0 表示成功；失败（ADC 超时）就沿用上一次的值，不更新'],
        ['626', 's_raw[0..2] = raw[0..2];', '保存原始码值，供遥测和调试查看'],
        ['628-641', '#if USE_TWO_SHUNT ... #else ...',
         '**两相重构分支**（详见第 8 章）。本项目走 USE_TWO_SHUNT=1 分支'],
        ['634-635', 's_ib = cs_raw_to_amp(raw[1], 1); s_ic = cs_raw_to_amp(raw[2], 2);',
         '只换算 B、C 两相（因为 A 相采样通道不可信）'],
        ['636', 's_ia = -(s_ib + s_ic);',
         '**基尔霍夫定律重构 A 相**：Ia + Ib + Ic = 0，所以 Ia = −(Ib+Ic)'],
        ['644', 's_theta_e = foc_wrap_2pi(mech_angle × 7 − s_elec_offset);',
         '**第②步：算电角度**。机械角 × 极对数(7) − 对齐偏移，然后回绕到 [0, 2π)'],
        ['646', 'foc_clarke(s_ia, s_ib, s_ic, &ab);', '**第③步**：三相 → α/β'],
        ['647', 'foc_sincos(s_theta_e, &s_th, &c_th);', '查表算 sin/cos（只算一次，两个变换共用）'],
        ['648', 'foc_park_sc(&ab, s_th, c_th, &dq);', 'α/β + 角度 → d/q'],
        ['649-650', 's_id = dq.d; s_iq = dq.q;',
         '**保存实测电流**。Id 应该接近 0，Iq 正比于力矩'],
        ['652', 'switch (s_state) {', '**第④步：状态机**。按模式决定输出什么电压'],
        ['654-664', 'case ST_ALIGN: vdq.d = s_align_vd; vdq.q = 0;',
         '**对齐模式**：强制 θe=0，只加 d 轴电压。转子会被"吸"到对齐位置。'
         '持续 ALIGN_TIME_ISR/20 = 1000 次（1 秒）后记录偏移、转 IDLE'],
        ['655', 's_theta_e = 0.0f;', '**强制电角度为 0**——这是对齐的核心：让定子磁场固定在 d 轴'],
        ['660-661', 's_mech_at_align = s_mech_angle; s_elec_offset = wrap(mech × 7);',
         '**记录对齐偏移**。以后所有电角度计算都要减这个值'],
        ['666-683', 'case ST_OPENLOOP: ...',
         '**开环模式**：自己递增电角度（按设定频率），不看编码器。'
         '用于验证功率级和相序'],
        ['677', 's_theta_ol += (2π × fr) × dt;',
         '**角度累加**：每毫秒增加 2π×f×0.001 弧度。注意是乘号不是除号（这里踩过坑）'],
        ['685-691', 'case ST_TORQUE / VELOCITY / POSITION: foc_ctrl_current_loop(...)',
         '**闭环模式**：三种模式共用电流环，区别只在外环（见第 5 章）'],
        ['693-698', 'case ST_IDLE / ST_FAULT: vdq.d = vdq.q = 0',
         '停止/故障：输出电压为零（占空比 50%）'],
        ['702-706', 'foc_sincos(s_theta_e, &s_th, &c_th);   /* Recompute HERE */',
         '**第⑤步：重新算 sincos**。⚠️ **这一行是本项目最重要的 bug 修复**：'
         '状态机可能改了 s_theta_e（对齐强制为 0、开环用 s_theta_ol），'
         '如果还用第 647 行算的旧值，反 Park 会转到错误角度——'
         '表现为占空比冻结、磁场完全不转'],
        ['708', 'foc_inv_park_sc(&vdq, s_th, c_th, &vab);', '**第⑥步**：d/q 电压 → α/β 电压'],
        ['709', 'foc_svpwm(vab.alpha, vab.beta, MOTOR_V_RATED, duty);',
         'SVPWM：α/β 电压 → 三相占空比（详见第 4 章）'],
        ['710', 'apply_duty(duty[0], duty[1], duty[2]);', '写进 s_ccr[] 和 CCR 寄存器'],
    ],
    note='这个函数的执行时间约 30 µs（其中 ADC 采样 22 µs、运算 8 µs），'
         '在 1 ms 周期里只占 3%——这也是为什么敢把它放在主循环里。')

para(doc, '⚠️ **第 706 行的 bug 值得单独说**：')
para(doc, '最初版本只在第 647 行算了一次 sincos。在 ST_ALIGN 模式下，第 655 行把 s_theta_e 强制改成 0，'
          '但 sincos 还是开机角度算出来的值。结果反 Park 用错误角度旋转矢量，'
          '三相占空比冻结在 1215/3526/672 三个值不动，电机完全不转。'
          '这个 bug 花了很久才定位——**因为从代码上看逻辑完全正确，问题是「变量被改了但缓存没更新」**。', size=9.5)

para(doc, '**修复方式**有两种：一是把 sincos 挪到 switch 之后（本项目的做法）；'
          '二是在每个改 s_theta_e 的分支里重新算。前者更简洁、更不容易漏。', size=9.5)

# -------- 7.3 低侧采样窗口 --------
doc.add_page_break()
h2(doc, '7.3  wait_low_side_window()  —— 低侧采样时序  ★关键')

para(doc, '这是本项目最容易做错、也最有含金量的一个函数。先讲清楚**为什么需要它**。')

h3(doc, '7.3.1  低侧采样的物理约束')

para(doc, 'DRV8316 的电流采样电阻接在**低边 MOSFET 的源极**（这是最常见的低成本方案）。'
          '这意味着：')
add_tbl(doc, ['PWM 状态', '电流流向', '采样电阻上有没有电流', 'ADC 读到什么'], [
    ['上管导通、下管关断', 'Vdc → 上管 → 电机绕组', '**没有电流流过采样电阻**', '≈ 0（错误值）'],
    ['下管导通、上管关断', '绕组 → 下管 → 采样电阻 → GND', '**电流正常流过**', '真实电流 ✅'],
], widths=[4.0, 3.6, 5.0, 4.0])

doc.add_paragraph()
para(doc, '**结论：只能在「下管导通」期间采样**。否则读到的是 0，电流环会以为「电流不够」'
          '疯狂加电压，最终饱和、电机发热。', bold=True)

para(doc, '**中心对齐 PWM 的时序**（本项目 TIM1 用 CENTERALIGNED1 模式）：')
add_code(doc, [
    '   CNT',
    '   ARR ┤      ╱╲          ╱╲          ╱╲',
    '       │     ╱  ╲        ╱  ╲        ╱  ╲',
    '       │    ╱    ╲      ╱    ╲      ╱    ╲',
    '   CCR ┤   ╱──────╲────╱──────╲────╱──────╲',
    '       │  ╱        ╲  ╱        ╲  ╱        ╲',
    '     0 └─╱──────────╲╱──────────╲╱──────────╲─► t',
    '',
    '   输出:  ┌───┐       ┌───┐       ┌───┐',
    '          │   │       │   │       │   │      ← 上管导通（CNT < CCR）',
    '      ────┘   └───────┘   └───────┘   └───',
    '',
    '   ⚠️ 注意：这里说的"高/低"取决于 PWM 模式 1 的极性配置',
    '   本项目实测：CNT 接近 0 时输出高（上管通），CNT 接近 ARR 时输出低（下管通）',
], 1)
doc.add_paragraph()

para(doc, '所以采样必须等 CNT 接近 ARR（计数峰值）。这就是 wait_low_side_window() 干的事。')

h3(doc, '7.3.2  代码实现')

func_block(doc, 'focapp.c', 'wait_low_side_window',
    '等待 TIM1 计数器进入低边导通窗口（CNT 接近 ARR）后再返回，保证采样时刻正确。',
    'static void wait_low_side_window(void)',
    '手写', True, 461, 474,
    highlights={466, 471},
    explain=[
        ['463', 'uint32_t guard = 0;', '**看门狗计数器**——防止 TIM1 没跑时死等'],
        ['465-468', 'while (TIM1->CNT > (PWM_ARR/4) && guard++ < 20000) ;',
         '**第一步：先退出高电平区**。如果当前 CNT 还比较小（在高电平区），等它涨上去'],
        ['469', 'guard = 0;', '重置看门狗'],
        ['470-473', 'while (TIM1->CNT < (PWM_ARR*5/8) && guard++ < 20000) ;',
         '**第二步：等进入低边窗口**。PWM_ARR×5/8 = 2624，占空比 62.5%。'
         '等 CNT 涨过这个值，就进入了低边导通区（占空比 <62.5% 时安全）'],
    ],
    note='⚠️ 这个实现有个已知的局限：两段等待的阈值是硬编码的（ARR/4 和 ARR×5/8），'
         '**假设占空比不超过 62.5%**。如果占空比很高（>62.5%），下管导通时间很短，'
         '这个窗口就不够用了。本项目电压上限 60%，刚好在范围内。')

para(doc, '**为什么第二个 while 的条件是 `<` 而不是 `>`**：')
para(doc, 'TIM1 中心对齐时，CNT 从 0 涨到 ARR 再降回 0。'
          '当 CNT > CCR 时输出为低（下管通）。所以要等 CNT **涨过** CCR 才进入低边窗口。'
          '这里用 ARR×5/8 作为近似阈值（因为 CCR 最大是 ARR×60%），'
          '保证在任何合法占空比下 CNT 都已经超过 CCR。', size=9.5)

h3(doc, '7.3.3  逻辑分析仪验证')

para(doc, '本项目用逻辑分析仪抓了 PA8（PWM）和 PB0（采样标记）来验证这个时序：')
add_tbl(doc, ['观察点', '预期', '实测'], [
    ['标记脉冲位置', '落在 PA8 低电平期间', '✅ 落在低电平内'],
    ['标记相对下降沿的延迟', '几个 µs（要避开开关噪声）', '✅ 约 3.7 µs'],
    ['低电平窗口宽度', '约 25 µs（50% 占空比时）', '✅ 25 µs'],
], widths=[4.4, 6.0, 6.2])

doc.add_paragraph()
para(doc, '波形图见 README 的 ADC采样窗口_低边导通时序_20kHz.png。')

# -------- 7.4 ADC 读取 --------
doc.add_page_break()
h2(doc, '7.4  adc_read_ch() / adc1_read_injected()  —— ADC 采样')

func_block(doc, 'focapp.c', 'adc_read_ch',
    '用软件轮询方式读一个 ADC 通道，返回 12 位原始值。超时返回 0xFFFF。',
    'static uint16_t adc_read_ch(uint32_t ch)',
    '参考官方例程改写', True, 440, 453,
    highlights={444, 445, 447, 448, 452},
    explain=[
        ['444', 'ADC1->SQR3 = ch;', '**设置转换通道**。SQR3 寄存器决定规则组的第一个通道'],
        ['445', 'ADC1->CR2 |= ADC_CR2_SWSTART;', '**软件触发转换**。这是「软件轮询」方案的核心——'
         '如果是硬件触发，就不会有这一行'],
        ['447-451', 'for (w = 0; w < 300000; w++) { if (ADC1->SR & ADC_SR_EOC) return ADC1->DR; }',
         '**轮询等待 EOC（转换结束）标志**，最多等 30 万次。'
         '⚠️ 这个循环就是本项目电流环只能 1 kHz 的根本原因——每次转换要等 7.45 µs'],
        ['452', 'return 0xFFFFu;', '**超时返回值**。调用方必须检查这个值，否则会用到无效数据'],
    ],
    note='⚠️ 这段代码有两个问题：① 采样时间设成 144 周期（为了抗干扰），导致 7.45 µs/通道；'
         '② 软件轮询本身有开销。正确做法是 TIM 硬件触发 + DMA，两者都能省掉。')

func_block(doc, 'focapp.c', 'adc1_read_injected',
    '读三路电流通道，并在采样全程拉高 PB0 作为逻辑分析仪的标记。',
    'static int adc1_read_injected(uint16_t out[3])',
    '手写', True, 476, 495,
    highlights={478, 483, 489, 491},
    explain=[
        ['478', 'wait_low_side_window();', '**先等低边窗口**——这是保证采样有效的关键'],
        ['480-482', '/* Marker high ... */', '注释说明：PB0 的高电平脉冲必须落在 PWM 的低电平期间'],
        ['483', 'GPIOB->BSRR = GPIO_BSRR_BS_0;', '**PB0 拉高**，标记采样开始'],
        ['485-487', 'out[0] = adc_read_ch(10); out[1] = adc_read_ch(11); out[2] = adc_read_ch(12);',
         '**依次读三个通道**。10/11/12 对应 PC0/PC1/PC2（IN10/IN11/IN12）。'
         '注意这是顺序转换，总共约 22 µs'],
        ['489', 'GPIOB->BSRR = GPIO_BSRR_BR_0;', '**PB0 拉低**，标记采样结束'],
        ['491-493', 'if (out[i] == 0xFFFF) return -1;',
         '**检查超时**。任何一路失败都返回 -1，调用方会跳过本次更新'],
    ],
    note='PB0 标记是纯调试功能，但它让「采样时序是否正确」变成了一件**可观测**的事——'
         '这是本项目能用逻辑分析仪证明时序正确的关键。')

# -------- 7.5 零点校准 --------
h2(doc, '7.5  cs_calibrate()  —— 电流零点自动校准')

para(doc, '#### 为什么需要校准')
para(doc, '电流采样放大器的输出在零电流时不是精确的 VREF/2——受运放失调、电阻误差、'
          '温度影响，实测是 2057/2058/2058（理论值 2059）。'
          '如果不校准，每 1 个 count 的偏差对应 5.37 mA 的电流误差，累积起来很可观。')

func_block(doc, 'focapp.c', 'cs_calibrate',
    '上电时连续采 64 次求平均，得到三路采样零点。返回超范围通道数。',
    'static int cs_calibrate(void)',
    '手写', True, 499, 521,
    highlights={506, 510, 515, 516},
    explain=[
        ['501-504', 'uint32_t acc[3]; int bad = 0; uint16_t raw[3];',
         'acc 是累加器；bad 是超范围计数；raw 是单次采样结果'],
        ['506-513', 'for (i = 0; i < 64; i++) { adc1_read_injected(raw); acc[k] += raw[k]; }',
         '**连续采 64 次累加**。64 次平均理论上能把噪声降低 8 倍（√64）'],
        ['507-509', 'if (adc1_read_injected(raw) != 0) return -1;',
         '**任何一次采样失败就整体放弃**（返回 -1），避免用部分数据算出错误零点'],
        ['514-515', 's_zero[k] = acc[k] / CS_CAL_SAMPLES;', '求平均，存为各通道零点'],
        ['516-518', 'if (s_zero[k] < 1500 || s_zero[k] > 2600) bad++;',
         '**合理性检查**。零电流时应该接近 2059（1.66V/3.3V×4095）。'
         '超出 1500~2600 说明硬件有问题（没供电、线没接、运放坏）'],
        ['520', 'return bad;', '返回异常通道数。0 = 全部正常'],
    ],
    note='这个函数在 FocApp_Init() 里被调用，失败会重试 12 次（每次间隔 500ms），'
         '因为驱动板可能比 MCU 晚上电。重试仍失败则进入 FAULT 状态，拒绝一切运动命令。')

para(doc, '**实测零点为什么不是理论值 2059**：')
add_tbl(doc, ['通道', '实测零点', '对应电压', '偏差'], [
    ['CS1', '2057', '1.658 V', '−2 count（−11 mV）'],
    ['CS2', '2058', '1.658 V', '−1 count（−5 mV）'],
    ['CS3', '2058', '1.658 V', '−1 count（−5 mV）'],
], widths=[2.4, 3.4, 3.6, 7.2])
doc.add_paragraph()
para(doc, '偏差极小（<0.1%），说明运放的一致性很好。**校准的价值在于消除系统偏差，'
          '而不是修正随机噪声**。', size=9.5)

func_block(doc, 'focapp.c', 'cs_raw_to_amp',
    '把 ADC 原始码值换算成电流（安培），扣掉零点、除以增益。',
    'static float cs_raw_to_amp(uint16_t raw, int ch)',
    '手写', True, 523, 527,
    explain=[
        ['525', 'int32_t d = raw − s_zero[ch];',
         '**先扣零点**得到差值（有符号）。这一步是校准的体现'],
        ['526', 'return ((d × 3.3 / 4095) / 0.15);',
         '**换算链**：count → 电压（×VREF/4095）→ 电流（÷0.15 V/A）。'
         '所以 1 count = 3.3/4095/0.15 = **5.37 mA**'],
    ],
    note='1 count = 5.37 mA 这个数字要记住——它决定了个电流环的理论分辨率。'
         '对于 200 mA 的目标，分辨率约 2.7%，与实测的 ±2~4% 误差吻合。')

# -------- 7.6 编码器 --------
doc.add_page_break()
h2(doc, '7.6  encoder_update()  —— 编码器测速与位置')

func_block(doc, 'focapp.c', 'encoder_update',
    '读 TIM3 计数、算增量、累计位置、差分算速度（带一阶低通）。1 kHz 调用。',
    'static void encoder_update(float dt)',
    '手写', True, 532, 549,
    highlights={534, 535, 539, 541, 542, 546, 547},
    explain=[
        ['534', 'int16_t now = (int16_t)TIM3->CNT;',
         '**读硬件计数器**。TIM3 配置为编码器模式，硬件自动四倍频计数。'
         '强转 int16_t 是因为计数器是 16 位，会回绕'],
        ['535', 'int16_t d = (int16_t)(now − s_enc_last);',
         '**算增量**。用 int16_t 相减能自动处理回绕（比如 0 − 65535 = 1）'],
        ['538-539', 's_enc_last = now; s_enc_total += d;',
         '更新上次值、累加总计数（用于多圈位置）'],
        ['541', 'dth = d × ENC_ANGLE_PER_COUNT × ENC_DIR_SIGN;',
         '**count → 弧度**。ENC_ANGLE_PER_COUNT = 2π/4096 ≈ 0.00153 rad。'
         '**乘 ENC_DIR_SIGN 是修正方向**'],
        ['542', 's_mech_angle += dth;', '累计机械角度（多圈，不回绕）'],
        ['544-548', '{ float v = dth / dt; s_mech_vel += 0.12f * (v − s_mech_vel); }',
         '**速度 = 角度增量 / 时间**，然后做**一阶低通**：'
         'new = old + 0.12×(measured − old)。0.12 是滤波系数，对应截止频率约 20 Hz'],
    ],
    note='⚠️ 速度必须滤波：位置差分会把编码器量化噪声放大（1 count / 1 ms = 1.53 rad/s 的噪声！）。'
         '不滤波的话速度环会被噪声淹没。0.12 的系数是实测调出来的，'
         '太小响应慢、太大会振荡。')

para(doc, '**为什么用一阶低通而不是更复杂的滤波器**：')
add_tbl(doc, ['方案', '运算量', '相位滞后', '本项目选择'], [
    ['一阶 IIR', '1 次乘加', '中等', '**✅ 用这个**'],
    ['滑动平均（N=8）', '需要 8 个历史值', '较大', '❌ 占内存'],
    ['卡尔曼滤波', '矩阵运算', '小', '❌ 太重了'],
    ['不滤波', '0', '0', '❌ 噪声太大'],
], widths=[3.6, 4.0, 3.4, 5.6])

para(doc, '**滤波系数 0.12 的物理意义**：一阶 IIR 的时间常数 τ = dt/α = 0.001/0.12 ≈ 8.3 ms，'
          '对应截止频率约 19 Hz。这个带宽足以跟上速度环（1 kHz）的变化，又能压住量化噪声。')

# -------- 7.7 输出占空比 --------
h2(doc, '7.7  apply_duty()  —— 写三路占空比')

func_block(doc, 'focapp.c', 'apply_duty',
    '把 0~1 的占空比转成 CCR 计数值，写进 s_ccr[] 缓存和 TIM1 寄存器。',
    'static inline void apply_duty(float du, float dv, float dw)',
    '手写', True, 554, 571,
    highlights={556, 560, 564, 568},
    explain=[
        ['554', 'static inline', '**inline 关键字**：这个函数调用极其频繁，内联能省掉函数调用开销'],
        ['556-558', 'uint32_t a = du × PWM_ARR; ...', '**占空比 × ARR = CCR 计数值**。例如 0.5 × 4199 = 2099'],
        ['560-562', 'if (a > PWM_ARR) a = PWM_ARR;', '**硬钳位**，防止写入非法值（会破坏 PWM 输出）'],
        ['564-566', 's_ccr[0] = a; ...', '**写缓存**。这个缓存是给 20 kHz ISR 用的——ISR 直接读它写寄存器，不重新计算'],
        ['568-570', '__HAL_TIM_SET_COMPARE(...);', '立刻写进寄存器。1 kHz 任务里先写一次，ISR 每个周期再写一次（保证不会被覆盖）'],
    ],
    note='为什么要同时写缓存和寄存器：**缓存是为了让 ISR 有值可写**（ISR 里不能做浮点运算）；'
         '立刻写寄存器是为了减少延迟。两者配合保证占空比在下一个 PWM 周期就生效。')

# -------- 7.8 状态机入口 --------
doc.add_page_break()
h2(doc, '7.8  状态机入口函数 enter_*()')

para(doc, '这组函数很短，都是「设置参数 + 改状态 + 打印提示」，但每个都有需要注意的点。')

add_tbl(doc, ['函数', '行号', '做什么', '注意点'], [
    ['enter_idle', '716-722', '停止：输出 50%、清积分、打印 STATE: STOP', '清积分很重要，否则下次启动会带着历史'],
    ['enter_align', '724-730', '对齐：清零计数、设 Vd=1.0V、进 ALIGN 状态', '不能重复调用，否则会重新开始 1 秒'],
    ['enter_openloop', '732-739', '开环：清零角度和计数、进 OPENLOOP', 's_theta_ol 必须清零，否则角度不连续'],
    ['enter_torque', '741-748', '力矩：设 i_limit、钳位 target_iq、设 FOC_MODE_TORQUE', '**i_limit 用 LIMIT_I_RUN（0.5A）**'],
    ['enter_velocity', '750-760', '速度：设速度限幅、钳位 target_vel', '打印时用了整数+小数分离的写法'],
    ['enter_position', '762-770', '位置：设目标位置、设 FOC_MODE_POSITION', '**P 是绝对角度**，R 命令会先换算'],
], widths=[2.6, 1.6, 6.6, 5.8])

doc.add_paragraph()
para(doc, '**为什么 enter_velocity 的打印要拆成整数和小数两部分**：')
add_code(doc, [
    'log_printf("STATE: SPEED  target %d.%02d rad/s\\r\\n",',
    '           (int)s_ctrl.target_vel,',
    '           (int)((s_ctrl.target_vel - (int)s_ctrl.target_vel) * 100.0f));',
], 757)
doc.add_paragraph()
para(doc, '因为 **newlib-nano 的 printf 默认不支持 %f**（浮点格式化需要额外的库支持，'
          '会增大代码体积）。所以用「整数部分 + 小数部分×100 取整」的方式手动拼出 '
          '"10.50" 这样的字符串。这是嵌入式里非常常见的技巧。', size=9.5)

# -------- 7.9 主入口 --------
h2(doc, '7.9  FocApp_Init() / FocApp_Loop()  —— 主入口')

para(doc, '这两个函数由 main.c 调用。Init 里做硬件初始化，Loop 里做调度。')

h3(doc, '7.9.1  FocApp_Init()  初始化顺序很重要')

add_tbl(doc, ['顺序', '初始化内容', '为什么是这个顺序'], [
    ['1', 'uart2_init()', '最先初始化，因为后面所有步骤都要打印状态'],
    ['2', 'en_init() / mark_init() / enc_mirror_init()', 'GPIO 输出类，可以随便早'],
    ['3', 'tim1_pwm_init()', 'PWM 必须先于 ADC——因为采样窗口依赖 TIM1 计数'],
    ['4', 'tim3_encoder_init()', '编码器独立，顺序无所谓'],
    ['5', 'adc1_init()', 'ADC 放在 PWM 之后'],
    ['6', 'foc_ctrl_init() / foc_core 相关', '控制器参数'],
    ['7', 'HAL_Delay(200)', '**关键**：等驱动板稳定，否则零点校准会读到异常值'],
    ['8', 'cs_calibrate()（带 12 次重试）', '**最后做校准**，需要 ADC 和驱动板都就绪'],
], widths=[1.4, 6.4, 8.8])

doc.add_paragraph()
para(doc, '**为什么零点校准要重试 12 次**：驱动板（12V）可能比 MCU（USB 供电）晚上电。'
          '如果校准太早，DRV8316 的 AVDD 还没建立，采样输出会饱和，'
          '校准必然失败。重试 12 次 × 500ms = 6 秒窗口，足够覆盖各种上电顺序。')

h3(doc, '7.9.2  FocApp_Loop()  调度逻辑')

add_code(doc, [
    'FocApp_Loop() {',
    '    /* 1) 1 kHz 段：靠 s_tick_1khz 标志触发 */',
    '    if (s_tick_1khz) {',
    '        s_tick_1khz = 0;',
    '        dt = 算实际间隔;',
    '        encoder_update(dt);       /* 先更新反馈 */',
    '        foc_step_1khz(dt);        /* 再跑控制 */',
    '        s_ctrl 反馈赋值;',
    '        foc_ctrl_outer_loops(dt); /* 外环 */',
    '    }',
    '    /* 2) 遥测：按 s_telemetry_ms 周期 */',
    '    if (now - s_last_telemetry >= s_telemetry_ms) {',
    '        打印遥测;',
    '    }',
    '    /* 3) 串口命令 */',
    '    poll_uart();',
    '}',
], 981)
doc.add_paragraph()

para(doc, '**顺序很讲究**：')
bullet(doc, '先 encoder_update → 拿到最新位置/速度')
bullet(doc, '再 foc_step_1khz → 用最新反馈算控制量')
bullet(doc, '然后赋值给 s_ctrl 的反馈字段')
bullet(doc, '最后 foc_ctrl_outer_loops → 算下一周期的目标')

para(doc, '⚠️ 这里的顺序有一个**已知的 1 周期延迟**：foc_step_1khz 里的电流环用的是'
          '上一周期的 id_meas/iq_meas（因为反馈赋值在它之后）。'
          '这个延迟在 1 kHz 下影响很小，但严格说是个瑕疵。', size=9.5)

print('第 7 章 完成')

# ======================================================================
# 第 8 章  采样与反馈专题
# ======================================================================
chapter(doc, '第 8 章  采样与反馈专题')

para(doc, 'FOC 的两路反馈：**电流**（决定力矩）和**位置**（决定电角度）。'
          '这一章把这两条链路的细节讲清楚。')

h2(doc, '8.1  电流采样链路')

para(doc, '完整链路：')
add_code(doc, [
    '电机绕组电流',
    '    ↓',
    '低边 MOSFET 源极的采样电阻（DRV8316 内部）',
    '    ↓  差分电压 = I × R_shunt',
    '内部电流采样放大器（CSA），增益 0.15 V/A',
    '    ↓  输出 = 1.66V + I × 0.15',
    '引脚 CS1/CS2/CS3（PC0/PC1/PC2）',
    '    ↓',
    'ADC1 通道 IN10/IN11/IN12，12 位，VREF=3.3V',
    '    ↓  raw = (电压 / 3.3) × 4095',
    '软件：raw → 扣零点 → 除增益 → 安培',
], 1)
doc.add_paragraph()

para(doc, '关键换算：')
add_tbl(doc, ['换算', '公式', '数值'], [
    ['count → 电压', 'V = raw × 3.3 / 4095', '1 count = 0.806 mV'],
    ['电压 → 电流', 'I = (V − 1.66) / 0.15', '1 mV = 6.67 mA'],
    ['**count → 电流**', '**I = (raw − zero) × 5.37 mA**', '**1 count = 5.37 mA**'],
    ['满量程电流', '±1.65V / 0.15', '**±10.9 A**'],
    ['理论分辨率', '1 count', '**5.37 mA**'],
], widths=[4.0, 7.0, 5.6])

doc.add_paragraph()
para(doc, '**对 200 mA 目标来说，5.37 mA 的分辨率相当于 2.7%**——'
          '这就是实测电流误差 ±2~4% 的一个来源（另一个来源是 PWM 开关噪声）。')

h2(doc, '8.2  两相重构（Two-shunt reconstruction）')

para(doc, '本项目**故意只用两路采样**（CS2 和 CS3），第三路用基尔霍夫定律重构。'
          '这不是偷懒，而是有实际原因的。')

h3(doc, '8.2.1  为什么')

add_tbl(doc, ['原因', '具体'], [
    ['硬件问题', '实测 CS1（PC0）通道读数系统性偏低约 0.18 V，无法用于电流计算'],
    ['成本考虑', '工业驱动器常用两电阻方案，少一路采样电路'],
    ['数学可行性', '三相电流之和恒为 0（星形接法、无中性线），任两路即可推出第三路'],
], widths=[3.0, 13.6])

h3(doc, '8.2.2  代码')

add_code(doc, [
    '#if USE_TWO_SHUNT',
    '    s_ib = cs_raw_to_amp(raw[1], 1);      /* B 相实测 */',
    '    s_ic = cs_raw_to_amp(raw[2], 2);      /* C 相实测 */',
    '    s_ia = -(s_ib + s_ic);                /* A 相重构 */',
    '#else',
    '    s_ia = cs_raw_to_amp(raw[0], 0);      /* 三相全实测 */',
    '    s_ib = cs_raw_to_amp(raw[1], 1);',
    '    s_ic = cs_raw_to_amp(raw[2], 2);',
    '#endif',
], 628)
doc.add_paragraph()

para(doc, '**重构的误差有多大**：')
para(doc, 'Ia 的误差 = Ib 误差 + Ic 误差。如果两路各有 ±5.37 mA 的量化误差，'
          '重构出的 Ia 最坏有 ±10.7 mA 误差。对 200 mA 的电流环来说，误差约 5%。'
          '这是两相重构的固有代价，可以接受。')

h3(doc, '8.2.3  怎么验证重构是对的')

para(doc, '用基尔霍夫定律本身验证：**Ia + Ib + Ic 应该恒等于 0**。')
add_tbl(doc, ['状态', '实测 Ia+Ib+Ic', '判断'], [
    ['静置（无电流）', '≈ 0（±30 mA，噪声）', '✅'],
    ['电流环工作', '应该 ≈ 0（这是必然的，因为是构造出来的）', '🟡 不能作为验证'],
    ['开环（用三相全采）', '实测约 ±3/63 的样本违反 KCL', '✅ 说明采样时序基本正确'],
], widths=[4.0, 8.0, 4.6])

doc.add_paragraph()
para(doc, '⚠️ 注意：两相重构之后 Ia+Ib+Ic 恒为 0（因为是算出来的），'
          '所以不能用它验证。要验证得用 `#if USE_TWO_SHUNT` 的 else 分支（三相全采）。', size=9.5)

h2(doc, '8.3  编码器链路')

add_code(doc, [
    'MT6701 磁编码器（ABZ 输出）',
    '    ↓  A/B 两路正交信号，相位差 90°',
    'PC6 / PC7（TIM3_CH1 / TIM3_CH2）',
    '    ↓  TIM3 硬件编码器模式，自动四倍频计数',
    'TIM3->CNT（16 位，0~65535）',
    '    ↓  软件差分',
    '增量 count → 弧度 → 累计机械角',
    '    ↓  × 极对数(7) − 对齐偏移',
    '电角度 θe',
], 1)
doc.add_paragraph()

para(doc, '**关键参数**：')
add_tbl(doc, ['参数', '数值', '含义'], [
    ['PPR', '1024', '编码器本体每转脉冲数'],
    ['CPR（四倍频）', '4096', '每转计数（硬件自动四倍频）'],
    ['ANGLE_PER_COUNT', '0.001534 rad', '每 count 的机械角 = 2π/4096'],
    ['机械分辨率', '0.0879°', '4096 分之一圈'],
    ['电角度分辨率', '0.615°', '机械 × 7'],
    ['方向系数', '−1', 'ENC_DIR_SIGN，实测确定'],
], widths=[4.0, 3.4, 9.2])

doc.add_paragraph()
para(doc, '**四倍频是什么**：A/B 两路正交信号有 4 种组合（00/01/11/10），每次跳变都计数，'
          '所以实际分辨率是 PPR 的 4 倍。这是硬件自动完成的，软件只需要读 CNT。')

h2(doc, '8.4  对齐（pre-align）到底在做什么')

para(doc, '这是 FOC 里最容易含糊的一个步骤，讲清楚：')

para(doc, '**问题**：编码器给的是机械角，但 Park 变换需要的是「转子磁极相对于定子 A 相轴线的电角度」。'
          '编码器的零点（上电时的位置）和转子 N 极的位置没有固定关系——'
          '**每次上电，编码器读数都是 0，但转子可能在任意位置**。')

para(doc, '**解法**：给一个已知方向的磁场，把转子「吸」过去，然后记录此时编码器读数，'
          '这个读数就是「转子 N 极对准 A 相轴线」时的机械角，用它算偏移量。')

add_code(doc, [
    '① 强制 θe = 0',
    '        ↓',
    '② 只加 d 轴电压（Vd = 1.0V，Vq = 0）',
    '        ↓  产生一个固定方向的磁场',
    '③ 转子被磁力吸到该方向（轴会"抖一下"）',
    '        ↓',
    '④ 持续 1 秒，等转子稳定',
    '        ↓',
    '⑤ 记录 s_mech_angle',
    '        ↓',
    '⑥ s_elec_offset = mech_angle × 7',
    '        ↓',
    '⑦ 以后所有电角度 = mech × 7 − offset',
], 1)
doc.add_paragraph()

para(doc, '**为什么用 Vd 而不是 Vq**：')
para(doc, 'Vd 产生的是 d 轴电流，d 轴是转子磁极方向——**同向对齐**，转子被吸住。'
          '如果用 Vq，产生的是垂直于磁极的力矩，转子会转起来而不是停在固定位置。', size=9.5)

para(doc, '**对齐失败的典型表现**：')
add_tbl(doc, ['现象', '原因'], [
    ['轴完全不抖', '驱动板没通电 / EN 没拉高 / 电压太小'],
    ['轴抖动但闭环后不转', '对齐后电角度仍不对（编码器方向反了）'],
    ['闭环时电机抖动、电流很大但不出力矩', '**ENC_DIR_SIGN 符号错了**——Park 变换的旋转方向反了，'
     '电流全跑到 d 轴上去了'],
], widths=[5.0, 11.6])

print('第 8 章 完成')

# ======================================================================
# 第 9 章  保护机制
# ======================================================================
chapter(doc, '第 9 章  保护机制')

para(doc, '伺服驱动器必须有保护——一个失控的电机能瞬间烧掉驱动板或电源。'
          '本项目实现了四层保护，从内到外。')

h2(doc, '9.1  第一层：电流限幅')

para(doc, '位置：foc_ctrl.c 第 167-170 行、第 222 行、各 enter_* 函数。')

add_tbl(doc, ['限值', '数值', '用在哪'], [
    ['LIMIT_I_DEBUG', '0.30 A', '调试期，最保守'],
    ['LIMIT_I_RUN', '0.50 A', '运行期（= 额定电流）'],
    ['LIMIT_I_MAX', '2.00 A', '绝对上限（定义了但故意不用）'],
], widths=[4.0, 3.0, 9.6])

doc.add_paragraph()
para(doc, '**怎么实现的**：PI 的输出限幅直接设成电流限值：')
add_code(doc, [
    'c->pi_vel.out_max =  c->i_limit;',
    'c->pi_vel.out_min = -c->i_limit;',
    'c->target_iq = foc_pi_step(&c->pi_vel, vcmd - c->vel_meas, dt);',
], 274)
doc.add_paragraph()
para(doc, '这样速度环输出的 Iq 指令永远不会超过 i_limit。而电流环的电压输出'
          '又被 v_limit（7.2V）限制，所以即使电流环饱和，实际电流也不会无限增长'
          '（受绕组电阻限制：7.2V / 2.55Ω ≈ 2.8 A，这是物理上限）。')

h2(doc, '9.2  第二层：圆形电压限幅')

para(doc, '位置：foc_ctrl.c 第 177-185 行。已在 6.6 节详细讨论过，这里只给结论：')
add_code(doc, [
    'vmag = sqrtf(vd*vd + vq*vq);',
    'if (vmag > v_limit) {',
    '    scale = v_limit / vmag;',
    '    vd *= scale;  vq *= scale;    /* 同比例缩放，保角度 */',
    '}',
], 180)
doc.add_paragraph()
para(doc, '**保护的是什么**：SVPWM 的线性区上限是 Vdc/√3 ≈ 6.93 V。'
          '如果电压矢量超过这个值，SVPWM 会进入过调制——min-max 注入靠 clamp 硬截，'
          '波形失真、电流畸变。v_limit = 7.2 V 略高于 6.93 V，'
          '留了约 4% 的余量（实际会先被 SVPWM 的 clamp 限制）。')

h2(doc, '9.3  第三层：力矩模式超速折叠')

para(doc, '位置：foc_ctrl.c 第 204-224 行（TORQUE 模式分支）。')

para(doc, '**为什么需要**：力矩模式下恒定力矩驱动空载电机，会一直加速到反电动势限制'
          '（约 2600 rpm）。这在物理上是正确的，但在实验台上表现为「飞车」，'
          '而且绕组会持续大电流发热。')

add_code(doc, [
    'float f  = 1.0f;',
    'float av = |vel_meas|;',
    'const float v_knee = 120.0f;              /* 拐点 120 rad/s ≈ 1146 rpm */',
    '',
    'if (av > v_knee) {',
    '    f = v_knee / av;                      /* 按比例衰减 */',
    '    if (f < 0.05f) f = 0.05f;             /* 最低保留 5% */',
    '}',
    'c->target_iq = clamp(c->target_iq * f, ±i_limit);',
], 212)
doc.add_paragraph()

para(doc, '**衰减曲线**：')
add_tbl(doc, ['转速 [rad/s]', '衰减系数 f', '实际电流（目标 200mA）'], [
    ['0 ~ 120', '1.00', '200 mA'],
    ['240', '0.50', '100 mA'],
    ['480', '0.25', '50 mA'],
    ['1200', '0.10', '20 mA'],
    ['2400', '0.05（下限）', '10 mA'],
], widths=[4.0, 4.0, 8.6])

doc.add_paragraph()
para(doc, '**注意这不是 PI 环**，是纯前馈衰减——没有反馈，只是按转速比例缩小目标。'
          '所以它不会振荡。')

h2(doc, '9.4  第四层：FAULT 状态互锁')

para(doc, '位置：focapp.c handle_command() 开头（第 785-791 行）。')

para(doc, '**触发条件**：上电零点校准失败（12 次重试后仍失败）。')

add_code(doc, [
    'if (s_state == ST_FAULT) {',
    '    char cc = cmd[0];',
    '    if (cc != ''h'' && cc != ''q'' && cc != ''s'') {',
    '        log_printf("ERR: FAULT - check the 12V supply ...\\r\\n");',
    '        return;',
    '    }',
    '}',
], 785)
doc.add_paragraph()

para(doc, '**为什么要这个互锁**：如果零点校准失败（比如驱动板没通电），'
          '三路电流采样值全是错的（会读到饱和值 20 A 这种）。'
          '这时候如果允许运行闭环，电流环会基于错误的反馈疯狂输出，'
          '一旦驱动板真的通电，瞬间满压冲击，可能烧板或烧电机。')

para(doc, '**允许的命令**：只有 H（帮助）、Q（查询）、S（停止）能通过——'
          '这三个都不产生运动。所有运动命令（A/O/T/V/P/R）都被拒绝。')

add_tbl(doc, ['场景', '没有互锁会怎样', '有互锁'], [
    ['驱动板没上电时发了 T0.2', '电流环看到 0 电流、拼命加电压、PI 积分饱和', '拒绝执行，只返回错误提示'],
    ['之后接通 12V', '饱和的电压瞬间输出，冲击电流', '状态仍是 FAULT，必须重新上电'],
], widths=[4.6, 7.4, 4.6])

h2(doc, '9.5  保护机制汇总')

add_tbl(doc, ['层', '机制', '触发条件', '动作', '代码位置'], [
    ['1', '电流限幅', '指令超过 i_limit', '钳位指令', 'foc_ctrl.c 167-170, 222'],
    ['2', '圆形电压限幅', '|Vd,Vq| > v_limit', '等比例缩小（保角度）', 'foc_ctrl.c 180-185'],
    ['3', '超速折叠', '力矩模式转速 > 120 rad/s', '按比例衰减电流指令', 'foc_ctrl.c 212-222'],
    ['4', 'FAULT 互锁', '零点校准失败', '拒绝所有运动命令', 'focapp.c 785-791'],
    ['—', 'SVPWM 硬钳位', '占空比超出 [0,1]', '钳到边界（防直通）', 'foc_core.c 82-84'],
    ['—', 'ADC 超时检查', 'ADC 无响应', '返回 -1，跳过本次更新', 'focapp.c 491-493'],
], widths=[0.8, 2.6, 4.0, 4.4, 4.4])

doc.add_paragraph()
para(doc, '⚠️ **缺少的保护**（诚实列出）：')
add_tbl(doc, ['缺什么', '风险', '怎么加'], [
    ['过温保护', '电机/驱动板过热烧毁', '读 DRV8316 内部温度或加 NTC'],
    ['堵转检测', '长时间堵转导致过热', '检测「有电流无转速」持续超时'],
    ['母线过压/欠压', '电源异常时失控', 'ADC 采母线电压，超范围进 FAULT'],
    ['编码器断线检测', '位置反馈丢失时乱转', '检测编码器长时间无变化但电机有输出'],
], widths=[3.4, 6.0, 7.2])

print('第 9 章 完成')

# ======================================================================
# 附录
# ======================================================================

# ======================================================================
# 第 10 章  外设初始化（电机相关）
# ======================================================================
chapter(doc, '第 10 章  外设初始化（电机相关）')

para(doc, '这一章讲四个和电机直接相关的外设初始化：使能引脚、PWM（TIM1）、编码器（TIM3）、'
          '电流采样 ADC（ADC1）。它们决定了「硬件能不能动」。')

# ---------- 10.1 EN ----------
h2(doc, '10.1  en_init() / en_off()  —— 驱动板使能')

func_block(doc, 'focapp.c', 'en_init',
    '把 PC4 配置成推挽输出并拉高，使能 DRV8316。',
    'static void en_init(void)',
    '手写', True, 251, 262,
    explain=[
        ['255', '__HAL_RCC_GPIOC_CLK_ENABLE();', '**开 GPIOC 时钟**。忘了这行的话后面所有配置都无效'],
        ['256-259', 'gpio.Pin = PIN_EN; Mode = OUTPUT_PP; Pull = NOPULL; Speed = LOW;',
         '推挽输出。用 LOW 速度就够了——EN 是静态信号，不需要快速翻转'],
        ['260', 'HAL_GPIO_Init(GPIO_EN_PORT, &gpio);', '应用配置'],
        ['261', 'HAL_GPIO_WritePin(..., GPIO_PIN_SET);',
         '**拉高使能**。DRV8316 的 EN 是高有效，拉高后输出级才工作'],
    ],
    note='⚠️ 上电顺序很重要：EN 必须在 PWM 配置好之后再拉高，否则可能在占空比还没设置时'
         '就输出不确定的脉冲。本项目在 FocApp_Init 里，tim1_pwm_init 之后才调用 en_init。')

func_block(doc, 'focapp.c', 'en_off',
    '拉低 EN，关闭驱动板输出。',
    'static void en_off(void)',
    '手写', True, 264, 267,
    explain=[
        ['266', 'HAL_GPIO_WritePin(..., GPIO_PIN_RESET);', '一行：拉低。DRV8316 进入低功耗、输出高阻'],
    ],
    note='这个函数在 FAULT 状态下会被调用，作为最后的硬件保险。')

# ---------- 10.2 TIM1 ----------
doc.add_page_break()
h2(doc, '10.2  tim1_pwm_init()  —— 20 kHz 三相 PWM  ★关键')

para(doc, '这个函数配置了本项目最核心的外设。每个参数都直接影响电机能否正常转动。')

func_block(doc, 'focapp.c', 'tim1_pwm_init',
    '配置 TIM1 输出三路 20 kHz 中心对齐 PWM，并使能更新中断。',
    'static void tim1_pwm_init(void)',
    '参考官方例程改写', True, 301, 350,
    highlights={311, 315, 319, 320, 321, 323, 330, 331, 340, 342, 346, 347, 348},
    explain=[
        ['308-309', '__HAL_RCC_TIM1_CLK_ENABLE(); __HAL_RCC_GPIOA_CLK_ENABLE();',
         '开 TIM1 和 GPIOA 时钟（PWM 引脚在 PA8/PA9/PA10）'],
        ['311-316', 'gpio.Pin = PIN_PWM_U|V|W; Mode = AF_PP; Speed = VERY_HIGH; Alternate = PWM_AF;',
         '**三路复用推挽输出**。Speed 必须 VERY_HIGH——20 kHz 的边沿不能有延迟'],
        ['318', 's_htim1.Instance = TIM1;', 'TIM1 是高级定时器，有互补输出和死区（本项目没用到互补）'],
        ['319', 'Prescaler = 0;', '**不分频**。168 MHz 直接进计数器'],
        ['320', 'CounterMode = CENTERALIGNED1;', '**中心对齐模式 1**。这是关键：计数器先上后下，'
         '产生对称的 PWM，谐波更小、电流采样窗口更居中'],
        ['321', 'Period = PWM_ARR (4199);',
         '**自动重装值**。中心对齐时周期 = 2×4200/168MHz = 50 µs = 20 kHz'],
        ['322', 'ClockDivision = DIV1;', '死区和滤波器时钟不分频'],
        ['323', 'RepetitionCounter = 1;',
         '**重复计数器 = 1**。控制更新事件频率：中心对齐下计数器上下各一次，'
         '设 1 表示每两个方向（一个完整周期）才产生一次更新中断。'
         '⚠️ 如果设 0，会在上下各触发一次，中断频率变 40 kHz'],
        ['324', 'AutoReloadPreload = ENABLE;', 'ARR 有预装载，改周期时不会产生毛刺'],
        ['325-328', 'HAL_TIM_PWM_Init(); HAL_TIM_ConfigClockSource();',
         '初始化时基 + 内部时钟源'],
        ['330-335', 'oc.OCMode = PWM1; Pulse = PWM_CENTER (2099); Polarity = HIGH; ...',
         '**PWM 模式 1 + 50% 初始占空比**。PWM1 表示「CNT < CCR 时输出有效电平」。'
         '初始给 50% 是为了上电时三相电压为零，电机不动'],
        ['336-338', 'HAL_TIM_PWM_ConfigChannel(..., TIM_CHANNEL_1/2/3);',
         '三个通道分别配置（U/V/W 三相）'],
        ['340-344', 'msc.MasterOutputTrigger = TIM_TRGO_UPDATE;',
         '**TRGO = 更新事件**。这为「将来用硬件触发 ADC」预留了通路——'
         '虽然是现在的做法是软件触发，但这条路径已经配好了'],
        ['346-347', '__HAL_TIM_CLEAR_FLAG(); __HAL_TIM_ENABLE_IT(TIM_IT_UPDATE);',
         '清标志、使能更新中断。⚠️ 只开中断还不够'],
        ['348-349', 'HAL_NVIC_SetPriority(TIM1_UP_TIM10_IRQn, 4, 0); HAL_NVIC_EnableIRQ(...);',
         '**还要在 NVIC 里使能**。优先级设 4（数值越小优先级越高）'],
    ],
    note='⚠️ 三个最容易搞错的参数：① CounterMode 必须是 CENTERALIGNED（不是 UP）；'
         '② RepetitionCounter 必须是 1（否则中断频率翻倍）；'
         '③ 别忘了 NVIC 使能（只开 TIM_IT_UPDATE 不会进中断）。')

para(doc, '**为什么用中心对齐而不是边沿对齐**：')
add_tbl(doc, ['对比项', '边沿对齐（UP）', '中心对齐（本项目）'], [
    ['PWM 波形', '不对称（左对齐）', '**对称**'],
    ['谐波', '奇次谐波多', '**谐波更小**'],
    ['采样窗口', '每个周期一个窗口（靠近 ARR）', '**每个周期两个窗口（CNT=0 和 CNT=ARR 附近）**'],
    ['电流纹波', '较大', '**较小**'],
    ['实现复杂度', '简单', '稍复杂（周期要 ×2）'],
], widths=[3.4, 5.6, 6.6])

# ---------- 10.3 TIM3 ----------
doc.add_page_break()
h2(doc, '10.3  tim3_encoder_init()  —— 编码器四倍频接口  ★关键')

func_block(doc, 'focapp.c', 'tim3_encoder_init',
    '配置 TIM3 为编码器模式，硬件自动四倍频计数 A/B 两路正交信号。',
    'static void tim3_encoder_init(void)',
    '参考官方例程改写', True, 355, 392,
    highlights={364, 366, 374, 378, 382, 386},
    explain=[
        ['361-362', '__HAL_RCC_TIM3_CLK_ENABLE(); __HAL_RCC_GPIOC_CLK_ENABLE();',
         '开时钟（编码器在 PC6/PC7）'],
        ['364-369', 'gpio.Pin = PIN_ENC_A|PIN_ENC_B; Mode = AF_PP; Pull = PULLUP; Speed = VERY_HIGH;',
         '**注意 Pull = PULLUP**：MT6701 的 AB 输出是开漏，必须先上拉才能读到高电平。'
         '**这是最容易漏的一个配置**——漏了会一直读到 0'],
        ['371-376', 's_htim3.Instance = TIM3; Prescaler = 0; Period = 65535; CounterMode = UP;',
         '**16 位计数器、不分频、满量程 0~65535**。读原始 CNT 即可'],
        ['378', 'enc.EncoderMode = TIM_ENCODERMODE_TI12;',
         '**TI12 模式 = 四倍频**。TI1 和 TI2 都参与计数，A/B 的每个边沿都计一次。'
         '另外两种模式是 TI1（只数 A，2 倍频）和 TI2（只数 B，2 倍频）'],
        ['379-386', 'IC1/IC2 配置：Polarity = RISING; Selection = DIRECTTI; Prescaler = DIV1; Filter = 15',
         '**滤波 15** 很关键——编码器信号可能带抖动，不滤波会多计数。'
         '15 是最大滤波值，适合低速场合。⚠️ 高速时滤波太大会丢脉冲'],
        ['387', 'HAL_TIM_Encoder_Init(&s_htim3, &enc);', '应用编码器配置'],
        ['389-391', 'msc.MasterOutputTrigger = TIM_TRGO_RESET;', '不输出触发信号（编码器不需要）'],
    ],
    note='⚠️ 编码器模式初始化后**不需要调用 HAL_TIM_Encoder_Start**？'
         '需要！但在本项目里由 FocApp_Init 调用。少了这句，CNT 永远是 0。')

para(doc, '**四倍频的原理**：')
add_code(doc, [
    '  A: ──┐   ┌───┐   ┌───┐   ┌──',
    '       └───┘   └───┘   └───┘',
    '  B: ────┐   ┌───┐   ┌───┐   ┌',
    '         └───┘   └───┘   └───┘',
    '         ↑ ↑ ↑ ↑ ↑ ↑ ↑ ↑',
    '         A↑ B↑ A↓ B↓ ...  每个边沿都计一次 = 4×',
    '',
    '  PPR = 1024 → CPR = 4096 → 每 count 0.0879°',
], 1)
doc.add_paragraph()

para(doc, '**滤波器 15 的代价**：')
add_tbl(doc, ['滤波值', '能滤除的最高噪声频率', '对最高转速的限制'], [
    ['0（无滤波）', '无', '无限制，但容易多计数'],
    ['7', '中等', '较高'],
    ['15（本项目）', '最低', '**约 3000 rpm 以内安全**'],
], widths=[3.4, 6.6, 5.6])
doc.add_paragraph()
para(doc, '本项目最高转速 2865 rpm，滤波 15 刚好够用。如果以后要跑更高转速，需要把滤波降到 7 或更低。', size=9.5)

# ---------- 10.4 ADC ----------
doc.add_page_break()
h2(doc, '10.4  adc1_init()  —— 电流采样 ADC  ★关键')

para(doc, '这是本项目最「将就」的一个初始化——用了最原始的寄存器操作，'
          '而且采样时间配置直接导致了电流环只能跑 1 kHz。')

func_block(doc, 'focapp.c', 'adc1_init',
    '配置 ADC1 为单通道软件触发模式，设置采样时间。',
    'static void adc1_init(void)',
    '参考官方例程改写', True, 410, 438,
    highlights={417, 418, 422, 426, 430, 432, 434, 436},
    explain=[
        ['400-408', '/* 大段注释 */',
         '**这段注释值得一读**：明确写了「这是唯一被验证能读到真实值的配置」、'
         '「它没有和 PWM 同步，所以会有 KCL 违反」、'
         '「正确做法是 TIM1_CH4 硬件触发」。诚实记录技术债务的范例'],
        ['417-420', 'gpio.Pin = PIN_CS_U|PIN_CS_V|PIN_CS_W; Mode = ANALOG;',
         '**模拟模式**。GPIO 必须在模拟模式下才能给 ADC 用'],
        ['422', 'ADC->CCR = (ADC->CCR & ~ADC_CCR_ADCPRE) | ADC_CCR_ADCPRE_0;',
         '**ADC 时钟 = PCLK2 / 4 = 84/4 = 21 MHz**。F407 的 ADC 最高 36 MHz，21 MHz 合法'],
        ['424-425', 'ADC1->CR1 = 0; ADC1->CR2 = 0;',
         '**彻底复位控制寄存器**。比逐位改更安全，避免残留配置'],
        ['426', 'ADC1->SMPR1 = (1<<0)|(1<<3)|(1<<6);',
         '**采样时间**。每位对应一个通道的采样周期数：000=3、001=15、010=28、011=56、100=84、101=112、110=144、111=480。'
         '这里写 001 = **15 周期 = 1.3 µs**（注释说的是这个）。'
         '⚠️ 但实际测得 7.45 µs/通道，说明有效采样时间更长（可能受 ADC 时钟和转换时间影响）'],
        ['427-429', 'SMPR2 = 0; SQR1 = 0; SQR2 = 0;', '清其他配置'],
        ['430', 'ADC1->SQR3 = 10;', '**规则组第一个通道 = IN10**（PC0）。每次转换前会改这个寄存器'],
        ['432', 'ADC1->CR2 |= ADC_CR2_ADON;', '**开 ADC**'],
        ['433', 'for (k=0; k<30000; k++) __NOP();',
         '**上电稳定延时**。ADC 开启后需要 tSTAB（约 10 µs）才能正常工作'],
        ['434-435', 'ADC1->CR2 |= (1<<3); while (CR2 & (1<<3));',
         '**位 3 = RSTCAL（复位校准）**，自清零后结束'],
        ['436-437', 'ADC1->CR2 |= (1<<2); while (CR2 & (1<<2));',
         '**位 2 = CAL（启动校准）**。这两步是 F4 ADC 必须做的，不做的话精度会很差'],
    ],
    note='⚠️ 这段代码有三个已知问题：'
         '① SMPR1 的采样时间设得太短（15 周期），但实测 7.45 µs/通道说明还有其他开销；'
         '② 软件触发导致无法和 PWM 同步；'
         '③ 没有用 DMA，每次都要 CPU 轮询等待。'
         '合起来就是「电流环只能 1 kHz」的根本原因。')

para(doc, '**为什么采样时间会影响精度**：')
add_tbl(doc, ['采样时间', '等效时间', '适用场景'], [
    ['3 周期', '约 0.14 µs', '信号源阻抗极低（<1 kΩ）'],
    ['15 周期（本项目）', '约 0.71 µs', '中等阻抗'],
    ['144 周期', '约 6.9 µs', '**高阻抗或需要抗干扰**'],
    ['480 周期', '约 22.9 µs', '极慢变化信号'],
], widths=[3.4, 4.0, 8.2])
doc.add_paragraph()
para(doc, '采样时间越长，采样电容充电越充分、抗噪越好，但转换越慢。'
          '电流采样信号来自运放（低阻抗），理论上 15 周期够用；'
          '但如果周围有 PWM 开关噪声，就需要更长的时间来平均。', size=9.5)

# ---------- 10.5 调试引脚 ----------
h2(doc, '10.5  mark_init() / enc_mirror_init() / output_zero()')

func_block(doc, 'focapp.c', 'mark_init',
    '配置 PB0 为输出，作为 ADC 采样的逻辑分析仪标记。',
    'static void mark_init(void)',
    '手写', True, 285, 296,
    explain=[
        ['289', '__HAL_RCC_GPIOB_CLK_ENABLE();', '开 GPIOB 时钟'],
        ['290-293', 'Pin = PIN_MARK; Mode = OUTPUT_PP; Speed = VERY_HIGH;',
         '**Speed 必须 VERY_HIGH**——标记脉冲只有几 µs 宽，速度慢的话边沿会变形'],
        ['295', 'HAL_GPIO_WritePin(..., GPIO_PIN_RESET);', '初始拉低'],
    ],
    note='这个引脚只用于调试，但它的价值很大——正因为有它，'
         '才能用逻辑分析仪证明「采样脉冲落在低边导通窗口内」。')

func_block(doc, 'focapp.c', 'enc_mirror_init',
    '把编码器 A/B 电平镜像到 PB1/PB12，供逻辑分析仪观测。',
    'static void enc_mirror_init(void)',
    '手写', True, 274, 283,
    explain=[
        ['278-281', 'Pin = PIN_ENC_A_MIRROR | PIN_ENC_B_MIRROR; Speed = VERY_HIGH;',
         '两个输出引脚，高速。刷新在 20 kHz ISR 里完成'],
    ],
    note='**为什么需要镜像**：编码器 A/B 是开漏输出，并联逻辑分析仪会加载、'
         '甚至导致读不到信号。用「复制一份到普通 GPIO」的方式，'
         '既不干扰编码器，又能观测。这是很实用的调试技巧。')

func_block(doc, 'focapp.c', 'output_zero',
    '把三路占空比设成 50%（三相电压为零），电机关闭输出但不失能。',
    'static void output_zero(void)',
    '手写', True, 573, 582,
    explain=[
        ['575-577', 's_ccr[0] = s_ccr[1] = s_ccr[2] = PWM_CENTER;',
         '三路都设成 50%。此时三相电压完全相同，线电压为零，电机不出力'],
        ['578-580', '__HAL_TIM_SET_COMPARE(...);', '写进寄存器'],
    ],
    note='注意这是「零电压」而不是「关闭 PWM」——PWM 还在跑，只是占空比相同。'
         '好处是切换时不会因为 PWM 突然消失产生电流冲击。')

print('第 10 章 完成')
# ======================================================================
# 第 11 章  串口与命令解析
# ======================================================================
chapter(doc, '第 11 章  串口与命令解析')

para(doc, '串口在本项目里承担三个角色：**调试输出**、**命令输入**、**遥测上报**。'
          '这一章讲清楚它是怎么做到「不阻塞控制环」的。')

# ---------- 11.1 UART 初始化 ----------
h2(doc, '11.1  uart2_init()  —— 115200 8N1 + 接收中断')

func_block(doc, 'focapp.c', 'uart2_init',
    '配置 USART2 为 115200 8N1，使能接收中断。',
    'static void uart2_init(void)',
    '参考官方例程改写', True, 164, 196,
    highlights={170, 175, 180, 186, 190},
    explain=[
        ['164-196', '整个函数', '配置 PA2/PA3 复用、USART2 参数、NVIC'],
        ['', 'BaudRate = 115200', '**115200 是折中值**：太快容易丢字节（本项目用轮询发送），太慢会占满遥测带宽'],
        ['', 'WordLength = 8B, StopBits = 1, Parity = NONE', '**8N1**，最通用的配置，串口助手默认就是这个'],
        ['', 'Mode = TX_RX', '收发都开'],
        ['', '__HAL_UART_ENABLE_IT(&huart2, UART_IT_RXNE)', '**使能接收中断**——这是非阻塞接收的关键'],
        ['', 'NVIC 优先级低于 TIM1', '**串口中断不能抢占 PWM 中断**，否则会打乱 PWM 时序'],
    ],
    note='⚠️ 串口中断优先级必须低于 TIM1 更新中断（数值更大）。'
         '否则串口收数据时会打断 20 kHz 的 PWM 更新，导致占空比抖动。')

# ---------- 11.2 接收中断 ----------
h2(doc, '11.2  USART2_IRQHandler()  —— 接收中断，只做入队')

para(doc, '这是「非阻塞接收」的核心——中断里**只把字节塞进环形缓冲**，不做任何解析。')

func_block(doc, 'focapp.c', 'USART2_IRQHandler',
    '收一个字节，塞进 64 字节环形缓冲，立刻返回。',
    'void USART2_IRQHandler(void)',
    '手写', True, 127, 150,
    explain=[
        ['', '检查 RXNE 标志', '判断是不是接收中断（USART2 还有 TXE 等其他中断源）'],
        ['', '读 DR 寄存器', '**读 DR 会自动清 RXNE 标志**，不需要手动清'],
        ['', '算环形缓冲的下一个写位置', 'head = (head + 1) % 64'],
        ['', '如果缓冲区满 → 丢弃', '**出错时丢弃而不是死等**，避免阻塞中断'],
        ['', '写入缓冲区、更新 head', '完成入队'],
    ],
    note='中断里只做「读一个字节 + 存起来」，执行时间约 1~2 µs。'
         '所有解析（找命令、拆参数）都在主循环里做。')

# ---------- 11.3 环形缓冲 ----------
h2(doc, '11.3  rx_get()  —— 从环形缓冲取字节')

func_block(doc, 'focapp.c', 'rx_get',
    '从环形缓冲取一个字节，没有数据返回 0。',
    'static int rx_get(uint8_t *out)',
    '手写', True, 152, 162,
    explain=[
        ['', 'if (head == tail) return 0;', '缓冲区空 → 返回 0'],
        ['', '*out = buf[tail]; tail = (tail+1) % 64;', '取出并移动读指针'],
        ['', 'return 1;', '返回 1 表示取到了'],
    ],
    note='环形缓冲的标准写法：head 由中断写、tail 由主循环读，'
         '两者只差一个取模运算，不需要临界区保护（因为是单生产者单消费者）。')

# ---------- 11.4 日志 ----------
h2(doc, '11.4  log_printf()  —— 非阻塞格式化输出  ★关键')

para(doc, '这个函数是本项目「不阻塞控制环」的关键。普通做法直接用 '
          'HAL_UART_Transmit，每行阻塞 9.5 ms——这就是曾经把控制环拖到 50 Hz 的元凶。')

func_block(doc, 'focapp.c', 'log_printf',
    '用 vsnprintf 格式化成字符串，然后塞进 512 字节发送缓冲，TXE 中断逐字节发出。',
    'static void log_printf(const char *fmt, ...)',
    '手写', True, 213, 238,
    highlights={220, 226, 230},
    explain=[
        ['', 'va_list ap; va_start(ap, fmt);', '可变参数处理'],
        ['220', 'vsnprintf(tmp, sizeof(tmp), fmt, ap);',
         '**先格式化成字符串**（不直接发），这样后面可以整块入队'],
        ['', 'va_end(ap);', '释放参数列表'],
        ['226-232', '把 tmp 的每个字符塞进发送环形缓冲',
         '**逐字节入队**。缓冲 512 字节，一行遥测约 70 字符，能缓存 7 行'],
        ['230', '如果满了怎么办', '**丢弃**（或等），不能阻塞——这是设计原则'],
        ['234-237', '__HAL_UART_ENABLE_IT(&huart2, UART_IT_TXE);',
         '**使能 TXE 中断**，让硬件自己慢慢发'],
    ],
    note='⚠️ 这个函数不是完全非阻塞的：vsnprintf 本身有开销（约 30~50 µs）。'
         '但相比 9.5 ms 的阻塞发送，已经好了 200 倍。'
         '真正的完全非阻塞需要 DMA + 双缓冲，这是进一步优化方向。')

para(doc, '**TXE 中断怎么工作**：')
add_code(doc, [
    '  主循环：log_printf() → 格式化 → 塞进发送缓冲 → 使能 TXE 中断 → 立刻返回',
    '                                                              ↓',
    '  TXE 中断：缓冲非空？→ 写一个字节到 DR → 检查是否发完',
    '                          ↓                    ↓',
    '                       缓冲空了就关 TXE 中断   没发完就等下次 TXE',
], 1)
doc.add_paragraph()

para(doc, '**对比两种方案**：')
add_tbl(doc, ['方案', '每行耗时', '对 1 kHz 控制环的影响'], [
    ['HAL_UART_Transmit（阻塞）', '**9.5 ms**', '控制环被拖到 50 Hz，电机剧烈震动 ❌'],
    ['环形缓冲 + TXE 中断（本项目）', '**约 50 µs**', '控制环基本不受影响 ✅'],
    ['DMA + 双缓冲', '约 10 µs', '完全无影响（未实现）'],
], widths=[6.0, 3.4, 6.2])

# ---------- 11.5 状态名 ----------
h2(doc, '11.5  state_name()  —— 状态机名字')

func_block(doc, 'focapp.c', 'state_name',
    '把状态枚举转成 6 字符以内的字符串，供遥测显示。',
    'static const char *state_name(unsigned st)',
    '手写', True, 198, 211,
    explain=[
        ['', 'switch (st) { case ST_IDLE: return "STOP"; ... }',
         '**返回短字符串**。因为遥测一行的长度要控制在 70 字符内，'
         '状态名只能占 6 个字符'],
        ['', '"STOP" / "ALIGN" / "OPEN" / "TORQUE" / "SPEED" / "POS" / "FAULT"',
         '七种状态对应的短名'],
    ],
    note='⚠️ 这些字符串**必须全是 ASCII**——AC6 编译器对中文字符串字面量有坑，'
         '而且串口助手按 ASCII 显示。所以遥测里一个中文都没有。')

# ---------- 11.6 命令解析 ----------
doc.add_page_break()
h2(doc, '11.6  handle_command()  —— 命令解析')

para(doc, '这个函数约 90 行，是一条 switch-case 链，每个 case 处理一个命令。')

add_tbl(doc, ['命令字符', '参数解析方式', '调用的函数', '行号区间'], [
    ['A / a', '无参数', 'enter_align()', '约 800'],
    ['O / o', '无参数', 'enter_openloop()', '约 805'],
    ['S / s', '无参数', 'enter_idle()', '约 810'],
    ['T / t', 'atof(&cmd[1])', 'enter_torque()', '约 815'],
    ['V / v', 'atof(&cmd[1])', 'enter_velocity()', '约 825'],
    ['P / p', 'atof(&cmd[1])', 'enter_position()', '约 835'],
    ['R / r', 'atof(&cmd[1]) × 2π + 当前角度', 'enter_position()', '约 845'],
    ['G / g', 'atoi + strchr 解析两个数', '改 pi_pos 增益', '约 855'],
    ['K / k', 'atoi + strchr', '改 pi_vel 增益', '约 862'],
    ['F / f', 'atoi(&cmd[1])', '改遥测周期', '约 870'],
    ['Q / q', '无参数', '打印当前参数', '约 880'],
    ['H / h', '无参数', '打印命令列表', '约 885'],
], widths=[2.2, 5.0, 5.0, 3.4])

doc.add_paragraph()

func_block(doc, 'focapp.c', 'handle_command',
    '解析一条命令字符串，执行对应动作。开头有 FAULT 互锁检查。',
    'static void handle_command(const char *cmd)',
    '手写', True, 778, 869,
    highlights={785, 790, 800, 820, 830, 840, 850, 855},
    explain=[
        ['780-783', 'if (!cmd[0]) return;', '空命令直接返回'],
        ['785-791', 'if (s_state == ST_FAULT) { if (cc != h && cc != q && cc != s) { 报错; return; } }',
         '**FAULT 互锁**：只允许 H/Q/S 通过，其他一切运动命令都被拒绝。'
         '这是防止「零点校准失败后强行运行」的最后防线'],
        ['', 'char c = cmd[0];', '取命令首字符'],
        ['800 附近', 'case \'a\': case \'A\': enter_align(); break;',
         '大小写都支持，用两个 case 标签'],
        ['820 附近', 'case \'t\': case \'T\': enter_torque((float)atof(&cmd[1])); break;',
         '**参数用 atof**，比如 T0.2 → 0.2 安培'],
        ['830 附近', 'case \'p\': case \'P\': enter_position((float)atof(&cmd[1])); break;',
         '**P 是绝对角度**'],
        ['840-845', 'case \'r\': case \'R\': { float turns = atof(&cmd[1]); 钳位 ±50; '
         'enter_position(s_mech_angle + turns × FOC_2PI); }',
         '**R 是相对圈数**。内部换算成绝对角度再调 enter_position，所以最终走的是同一条路径'],
        ['850-860', 'case \'g\': case \'G\': { 用 atoi + strchr 解析 "3000,400" ... }',
         '**为什么不用 sscanf("%f,%f")**：newlib-nano 不支持浮点格式化，'
         'sscanf 直接失败（这是个真实的坑）。改用「毫单位整数」传递：G3000,400 表示 Kp=3.0、Ki=0.4'],
        ['865-869', 'default: log_printf("ERR: unknown cmd ...")',
         '未知命令报错'],
    ],
    note='⚠️ **参数用「毫单位」是个聪明的设计**：既绕过了浮点格式化的限制，'
         '又保持了整数解析的高效。这个技巧在嵌入式里很常用。')

# ---------- 11.7 轮询 ----------
h2(doc, '11.7  poll_uart()  —— 主循环里的命令轮询')

func_block(doc, 'focapp.c', 'poll_uart',
    '从环形缓冲逐字节取出，遇到 CR/LF 就当作一条完整命令交给 handle_command。',
    'static void poll_uart(void)',
    '手写', True, 871, 888,
    explain=[
        ['', 'while (rx_get(&ch)) {', '把缓冲区里的字节全取完'],
        ['', 'if (ch == \'\\r\' || ch == \'\\n\') {', '**遇到换行就认为命令结束**'],
        ['', 's_rxbuf[s_rx_len] = 0; handle_command(s_rxbuf); s_rx_len = 0;',
         '**字符串以 0 结尾**（这是 handle_command 能安全用 atof/atoi 的前提）'],
        ['', 'else if (s_rx_len < 31) s_rxbuf[s_rx_len++] = ch;',
         '**长度保护**：最多 31 字符，防止溢出'],
    ],
    note='⚠️ 命令必须以 CR 或 LF 结尾。串口助手必须勾选「发送新行」，'
         '否则命令永远不完整、永远不执行。这是最常见的用户问题。')

print('第 11 章 完成')
# ======================================================================
# 第 12 章  主入口与初始化顺序
# ======================================================================
chapter(doc, '第 12 章  主入口与初始化顺序')

para(doc, '这一章讲 main.c 如何调用本模块，以及 FocApp_Init 里的顺序为什么不能随意调换。')

h2(doc, '12.1  main.c 与本模块的关系')

add_code(doc, [
    'main() {',
    '    HAL_Init();                    /* ST HAL 初始化 */',
    '    SystemClock_Config();          /* 168 MHz */',
    '    MX_GPIO_Init();                /* CubeMX 生成的 GPIO */',
    '    /* ... 其他 MX_xxx_Init() ... */',
    '',
    '    FocApp_Init();                 /* ★ 本项目初始化 */',
    '',
    '    while (1) {',
    '        FocApp_Loop();             /* ★ 本项目主循环 */',
    '    }',
    '}',
], 1)
doc.add_paragraph()

para(doc, '**分工**：CubeMX 生成的 main.c 负责时钟和基础 GPIO；'
          'FocApp_Init/Loop 负责所有电机相关的初始化与调度。'
          '这种分层让电机代码可以独立移植到别的工程。')

# ---------- 12.2 FocApp_Init ----------
doc.add_page_break()
h2(doc, '12.2  FocApp_Init()  —— 初始化顺序  ★关键')

para(doc, '这个函数约 90 行，但**顺序比内容更重要**。很多「上电不工作」的问题都出在顺序上。')

func_block(doc, 'focapp.c', 'FocApp_Init',
    '按严格顺序初始化所有外设，最后做电流零点校准。',
    'void FocApp_Init(void)',
    '手写', True, 890, 979,
    highlights={895, 896, 897, 898, 905, 906, 907, 908, 910, 911, 914, 916, 923, 936, 938, 949, 962, 967},
    explain=[
        ['895-898', 'en_init(); mark_init(); enc_mirror_init(); uart2_init();',
         '**第 1 组：纯输出类**。uart2 要先初始化，因为后面每一步都要打印'],
        ['900-903', '打印横幅', '给人看的启动标识'],
        ['905', 'tim1_pwm_init();',
         '**第 2 组：PWM 先于 ADC**。因为 wait_low_side_window 依赖 TIM1 计数'],
        ['906', 'tim3_encoder_init();', '编码器初始化'],
        ['907', 'adc1_init();', '**ADC 在 PWM 之后**'],
        ['908', 'foc_ctrl_init(&s_ctrl);', '**控制器参数**（四个 PI 的增益在这里设）'],
        ['910', 'output_zero();',
         '**先把占空比设成 50%**，再启动 PWM——防止上电瞬间输出不确定电压'],
        ['911-913', 'HAL_TIM_PWM_Start(..., CH1/CH2/CH3);', '启动三路 PWM 输出'],
        ['914', '__HAL_TIM_MOE_ENABLE(&s_htim1);',
         '**⚠️ 高级定时器必须单独使能 MOE（主输出使能）**。'
         '少了这一句，PWM 波形有但引脚没输出——这是 TIM1/TIM8 特有的坑'],
        ['916', 'HAL_TIM_Encoder_Start(&s_htim3, TIM_CHANNEL_ALL);',
         '**启动编码器计数**。少了这句 CNT 永远是 0'],
        ['918-920', '打印外设配置摘要', '便于核对'],
        ['923', 'HAL_Delay(200);',
         '**等 200ms**。让驱动板的 AVDD 稳定，否则零点校准会读到饱和值'],
        ['932-945', 'for (retry = 0; retry < 12; retry++) { cal = cs_calibrate(); if (cal==0) break; HAL_Delay(500); }',
         '**零点校准 + 12 次重试**。总窗口 6 秒，覆盖「MCU 先上电、12V 后上电」的情况'],
        ['947-951', 'if (cal != 0) { 报错; s_state = ST_FAULT; return; }',
         '**12 次都失败 → 进入 FAULT**。此时所有运动命令都会被拒绝（见 9.4 节）'],
        ['953-959', 'if (retry > 0) 打印恢复信息; 打印三路零点',
         '如果重试成功了，告诉用户「第几次恢复的」，并把零点值打出来便于核对'],
        ['962-967', 's_enc_last = TIM3->CNT; s_mech_angle = 0; ...; s_state = ST_IDLE;',
         '**编码器基线归零**。注意 s_enc_last 要取当前 CNT 值，'
         '否则第一次 encoder_update 会算出一个巨大的增量'],
        ['969-973', '打印 READY 和命令提示', ''],
        ['975-978', 's_last_step = 0; s_last_telemetry = 0; ...',
         '**时间戳全部归零**，避免第一次执行时算出巨大的 dt'],
    ],
    note='⚠️ **三个最容易漏的关键步骤**：'
         '① __HAL_TIM_MOE_ENABLE（TIM1 特有，漏了就没波形）'
         '② HAL_TIM_Encoder_Start（漏了编码器不动）'
         '③ s_enc_last = TIM3->CNT（漏了第一次会算出巨大增量）')

para(doc, '**初始化顺序的三条硬约束**：')
add_tbl(doc, ['约束', '为什么', '违反后的现象'], [
    ['uart2 最先', '后续所有步骤都要打印状态', '看不到任何启动信息'],
    ['PWM 先于 ADC', 'wait_low_side_window 依赖 TIM1 计数', 'ADC 采样永远等不到窗口，卡死'],
    ['校准在最后', '需要 ADC + 驱动板都就绪', '校准读到异常值，进 FAULT'],
], widths=[3.4, 6.4, 6.6])

# ---------- 12.3 FocApp_Loop ----------
doc.add_page_break()
h2(doc, '12.3  FocApp_Loop()  —— 主循环调度  ★关键')

para(doc, '这是主循环，被 main 的 while(1) 反复调用。它内部有三个「节奏」：串口、1 kHz 任务、遥测。')

func_block(doc, 'focapp.c', 'FocApp_Loop',
    '主循环：轮询串口 + 执行 1 kHz 控制任务 + 定时上报遥测。',
    'void FocApp_Loop(void)',
    '手写', True, 981, 1046,
    highlights={987, 992, 993, 997, 1000, 1005, 1027, 1038},
    explain=[
        ['987', 'poll_uart();',
         '**最优先：处理串口命令**。放在最前面，保证用户命令能尽快响应'],
        ['990-993', 'if (s_tick_1khz) { s_tick_1khz = 0; ... }',
         '**1 kHz 任务入口**。s_tick_1khz 由 20 kHz ISR 每 20 次置一次'],
        ['994-1000', 'now = HAL_GetTick(); dt = (now - s_last_step) / 1000.0f; s_last_step = now;',
         '**算实际 dt**。用实测时间间隔而不是固定 0.001，'
         '这样即使某一周期被拉长，PI 的积分也不会算错'],
        ['1002-1004', 'encoder_update(dt);',
         '**先更新反馈**。位置、速度都要在控制之前算好'],
        ['1006-1008', 'foc_step_1khz(dt);',
         '**再跑控制**。这一步做完，占空比已经写进 s_ccr[]'],
        ['1010-1015', 's_ctrl.id_meas = s_id; s_ctrl.iq_meas = s_iq; s_ctrl.vel_meas = s_mech_vel; s_ctrl.pos_meas = s_mech_angle;',
         '**把反馈塞进控制器结构体**'],
        ['1017-1020', 'foc_ctrl_outer_loops(&s_ctrl, dt);',
         '**最后算外环**。位置环/速度环的输出成为下一周期的 target_iq'],
        ['1027-1043', 'if (now - s_last_telemetry >= s_telemetry_ms) { 打印遥测 }',
         '**遥测上报**。按 s_telemetry_ms 周期（默认 250ms，F 命令可改）'],
        ['1038', 'log_printf("Torque=%4dmA Ang=%3u Pos=%7d State=%-6s Cur=%4d,%4d,%4dmA\\r\\n", ...)',
         '遥测格式。**控制在一行 70 字符内**，否则会占满串口带宽'],
    ],
    note='⚠️ **已知的 1 周期延迟**：foc_step_1khz 里的电流环用的是上一周期塞进去的 id_meas/iq_meas，'
         '因为反馈赋值在它之后。在 1 kHz 下影响很小（延迟 1 ms），'
         '但严格说应该把反馈赋值挪到 foc_step_1khz 之前。')

para(doc, '**三个节奏的时序关系**：')
add_code(doc, [
    '  t=0ms    串口轮询 ─┐',
    '                    ├─ 1kHz 标志到？→ 是：encoder_update → foc_step_1khz → outer_loops',
    '                    ├─ 遥测到点？  → 是：打印一行',
    '                    └─ 返回，立刻再进来',
    '',
    '  ── 1ms ──  ── 2ms ──  ── 3ms ──     ← 1 kHz 任务',
    '  ────────── 250ms ──────────        ← 遥测周期',
    '  每圈都轮询                          ← 串口',
], 1)
doc.add_paragraph()

para(doc, '**为什么 dt 要用实测值而不是固定 0.001**：')
para(doc, '如果某次循环被串口阻塞或其他中断拉长到 2 ms，用固定 0.001 会让 PI 的积分项算少一半——'
          '表现为「偶尔卡顿后位置偏差」。用实测 dt 则能自动补偿。', size=9.5)

# ---------- 12.4 完整启动流程 ----------
h2(doc, '12.4  完整启动流程（从按复位键到电机可动）')

add_code(doc, [
    '① 按复位',
    '   ↓',
    '② main(): HAL_Init → SystemClock_Config → MX_GPIO_Init',
    '   ↓',
    '③ FocApp_Init():',
    '   en_init / mark_init / enc_mirror_init / uart2_init   （打印横幅）',
    '   tim1_pwm_init / tim3_encoder_init / adc1_init',
    '   foc_ctrl_init',
    '   output_zero → PWM_Start ×3 → MOE_ENABLE → Encoder_Start',
    '   HAL_Delay(200)',
    '   cs_calibrate（最多 12 次）',
    '   编码器基线归零 → 状态设 IDLE',
    '   打印 READY',
    '   ↓',
    '④ while(1) FocApp_Loop():',
    '   poll_uart / 1kHz 任务 / 遥测',
    '   ↓',
    '⑤ 用户发 A（对齐）→ 电机动一下 → 完成 pre-align',
    '   ↓',
    '⑥ 用户发 T/V/P/R → 闭环控制开始',
], 1)
doc.add_paragraph()

para(doc, '**启动后必须做的第一件事**：发 A 命令对齐。'
          '不对齐的话电角度是错的，闭环会输出错误方向的力矩。')

print('第 12 章 完成')

chapter(doc, '附录 A  串口命令表')

para(doc, '串口参数：115200 / 8N1 / 文本模式 / 命令需带 CRLF。')

add_tbl(doc, ['命令', '参数', '作用', '进入的状态'], [
    ['A', '无', '转子对齐（pre-align），持续 1 秒', 'ST_ALIGN'],
    ['O', '无', '开环转动，频率 0→3 Hz 爬坡', 'ST_OPENLOOP'],
    ['S', '无', '立即停止，占空比回 50%', 'ST_IDLE'],
    ['T', '<安培>', '力矩模式，如 T0.2 = 200mA', 'ST_TORQUE'],
    ['V', '<rad/s>', '速度模式，如 V10', 'ST_VELOCITY'],
    ['P', '<弧度>', '位置模式（绝对角度），如 P6.283', 'ST_POSITION'],
    ['R', '<圈数>', '位置模式（相对当前），如 R1 = 再转一圈', 'ST_POSITION'],
    ['G', '<kp>,<ki>', '设置位置环增益（毫单位），如 G3000,400', '不变'],
    ['K', '<kp>,<ki>', '设置速度环增益', '不变'],
    ['F', '<ms>', '设置遥测周期（10~2000ms），如 F10', '不变'],
    ['Q', '无', '查询当前 PI 参数', '不变'],
    ['H', '无', '打印命令列表', '不变'],
], widths=[1.4, 3.0, 7.0, 4.4])

doc.add_paragraph()
para(doc, '**P 和 R 的区别**（最容易搞混）：')
add_tbl(doc, ['命令', '目标计算方式', '什么时候用', '例子'], [
    ['P<rad>', '**绝对角度**（从编码器零点算）', '需要精确回到某个固定位置', 'P0 回零、P42.278 转到绝对 42 弧度'],
    ['R<turns>', '**相对当前**（当前位置 + N×2π）', '演示、示教时最方便', 'R1 再转一圈、R-0.5 反向半圈'],
], widths=[2.0, 5.0, 4.6, 5.0])

doc.add_paragraph()
para(doc, '**遥测格式**（默认 250ms 一行，可用 F 命令调整）：')
add_code(doc, [
    'Torque= 200mA Ang= 47 Pos=  1002 State=TORQUE Cur= 104,  -5,  -5mA',
    '   │              │         │           │              │',
    '   │              │         │           │              └─ 三相电流 Ia,Ib,Ic',
    '   │              │         │           └─ 状态机（STOP/ALIGN/OPEN/TORQUE/SPEED/POS/FAULT）',
    '   │              │         └─ 机械位置 [mrad]',
    '   │              └─ 电角度 [deg]',
    '   └─ q 轴电流 [mA]（= 力矩）',
], 1)

# ----------------------------------------------------------------------
chapter(doc, '附录 B  实测数据与波形')

h2(doc, 'B.1  三环实测性能')
add_tbl(doc, ['环', '指标', '实测值', '备注'], [
    ['电流环', '跟踪误差', '±2~4%', '100/200/300/500 mA 四档'],
    ['电流环', '电压-电流线性度', '390/695/996/1302 mV', '对应 100/200/300/500 mA'],
    ['速度环', '上升时间', '80 ms', '0 → 9 rad/s'],
    ['速度环', '稳态误差', '0.5%', '目标 10，实测 9.95'],
    ['速度环', '波动', '±1.5 rad/s', '主要是编码器量化噪声'],
    ['位置环', '到达 ±1% 时间', '1100 ms', '1 圈阶跃'],
    ['位置环', '稳态误差', '4%（250 mrad）', '与起始位置有关'],
    ['位置环', '超调', '4.25%', '二阶欠阻尼固有特性'],
], widths=[2.2, 4.4, 4.4, 5.6])

h2(doc, 'B.2  时序实测')
add_tbl(doc, ['项', '实测值', '测量手段'], [
    ['PWM 频率', '20 kHz（周期 50 µs）', '逻辑分析仪（2 MS/s）'],
    ['占空比（IDLE）', '50%（高电平 25 µs）', '逻辑分析仪'],
    ['采样标记滞后下降沿', '3.7 µs', '逻辑分析仪（PA8 + PB0）'],
    ['控制环频率', '1 kHz', '逻辑分析仪（PB0 脉冲间隔 1 ms）'],
    ['编码器 A/B 频率', '33.68 Hz（手转 1/4 圈用时 2 s）', '逻辑分析仪'],
    ['编码器相位差', '90°', '逻辑分析仪'],
], widths=[4.0, 7.0, 5.6])

h2(doc, 'B.3  波形图清单')
add_tbl(doc, ['文件', '内容', '证明了什么'], [
    ['SVPWM_三相PWM波形_20kHz.png', 'PA8/PA9/PA10 三路 PWM', '占空比正弦变化、相位差 120°'],
    ['ADC采样窗口_低边导通时序_20kHz.png', 'PA8 + PB0', '采样脉冲在低电平窗口内、滞后 3.7 µs'],
    ['编码器AB正交_四倍频验证.png', 'PC6 + PC7', '相位差 90°、四倍频正确'],
    ['电流环1kHz_采样标记频率.png', 'PB0 脉冲串', '控制环 1 kHz'],
    ['fig_current.png / fig_velocity.png / fig_position.png', '三环阶跃曲线', '三项性能指标'],
], widths=[7.0, 4.0, 5.6])

# ----------------------------------------------------------------------
chapter(doc, '附录 C  调试问题记录')

para(doc, '这一章记录开发过程中遇到的真实故障，每个都按「现象 → 根因 → 修复」写。')

h2(doc, 'C.1  SVPWM 引用陈旧角度（最严重）')
add_tbl(doc, ['项', '内容'], [
    ['现象', '电机完全不转，三相占空比冻结在 1215/3526/672 三个值不动'],
    ['根因', 'foc_sincos() 在 switch 之前算，但 ALIGN 分支把 s_theta_e 强制改成 0，'
             '反 Park 用的还是旧角度的 sin/cos'],
    ['修复', '把 foc_sincos() 挪到 switch 之后（focapp.c 第 706 行）'],
    ['教训', '**「变量被改了但缓存没更新」是嵌入式最隐蔽的 bug 类型**'],
], widths=[1.6, 15.0])

h2(doc, 'C.2  20 kHz 中断里调用 sinf 导致超时')
add_tbl(doc, ['项', '内容'], [
    ['现象', 'CPU 完全被占满，主循环几乎不执行'],
    ['根因', '最初把电流环放在 20 kHz ISR 里，每次调用 3 次 sinf，'
             '软件浮点实现每次约 4 µs，3 次 12 µs + ADC 22 µs 已超 50 µs'],
    ['修复', '改 256 点正弦查表（foc_sincos），并把电流环降到 1 kHz'],
], widths=[1.6, 15.0])

h2(doc, 'C.3  UART 阻塞把控制环拖慢到 50 Hz')
add_tbl(doc, ['项', '内容'], [
    ['现象', '电机剧烈震动，转速不稳'],
    ['根因', 'HAL_UART_Transmit 每行阻塞 9.5 ms（115200 波特率下 110 字符），'
             '遥测每 200ms 发一次，把 1 kHz 控制环拖到 50 Hz'],
    ['修复', '改成环形缓冲 + TXE 中断的非阻塞发送'],
    ['教训', '**这个 bug 不看波形根本发现不了**——代码逻辑完全正确，问题是时序'],
], widths=[1.6, 15.0])

h2(doc, 'C.4  ADC 采样落在高边导通窗口')
add_tbl(doc, ['项', '内容'], [
    ['现象', '电流读数恒为零（或极小值），电流环疯转'],
    ['根因', '低侧采样电阻只在低边 MOSFET 导通时有电流，随便采样会采到 0'],
    ['修复', '加 wait_low_side_window()，等 TIM1 计数进入低边窗口'],
], widths=[1.6, 15.0])

h2(doc, 'C.5  CS1 通道读数无效')
add_tbl(doc, ['项', '内容'], [
    ['现象', '开环时 Ia=+1369, Ib=−5, Ic=−1364（KCL 违反），CS1 读数系统性偏低 0.18V'],
    ['根因', '该通道硬件特性（可能是运放或走线问题）'],
    ['修复', '改用两相重构：Ia = −(Ib+Ic)，放弃 CS1'],
], widths=[1.6, 15.0])

h2(doc, 'C.6  ENC_DIR_SIGN 符号错误')
add_tbl(doc, ['项', '内容'], [
    ['现象', '闭环时电机狂转或只抖不动；电流很大但不产生力矩'],
    ['根因', '编码器计数方向与电机相序方向的相对符号错了。'
             'Park 变换的旋转方向反了，电流全跑到 d 轴'],
    ['修复', '把 ENC_DIR_SIGN 从 +1 改成 −1'],
    ['教训', '**电机重新安装后这个符号必须重新实测**'],
], widths=[1.6, 15.0])

h2(doc, 'C.7  sscanf("%f") 在 newlib-nano 下不支持')
add_tbl(doc, ['项', '内容'], [
    ['现象', 'G/K 命令（改 PI 参数）发了没反应，参数不变'],
    ['根因', 'newlib-nano 默认不支持浮点格式化（%f），sscanf 直接失败'],
    ['修复', '改用 atoi + strchr 解析，参数用「毫单位」整数传递（G3000,400 表示 3.0/0.4）'],
], widths=[1.6, 15.0])

h2(doc, 'C.8  开环角度增量用除号导致溢出')
add_tbl(doc, ['项', '内容'], [
    ['现象', '开环模式下 th（电角度）打印出 2.9e9 这种天文数字'],
    ['根因', '角度累加写成了 s_theta_ol += (2π·f) / dt，应该是 × dt'],
    ['修复', '改成 × dt'],
], widths=[1.6, 15.0])

h2(doc, 'C.9  两个「试过但失败」的功能')
add_tbl(doc, ['功能', '思路', '为什么失败', '正确解法'], [
    ['积分分离', '误差大时冻结积分器，防超调',
     '位置环的积分器是唯一能消除稳态误差的机制，冻结后轴停不到目标',
     '梯形速度规划'],
    ['摩擦补偿', '误差大时强制给最低速度 0.8 rad/s，跳过静摩擦死区',
     '强制最低速度与 PI 的 P 项冲突，形成正反馈，电机狂转 57 圈',
     '梯形速度规划'],
], widths=[2.4, 4.4, 5.6, 4.2])

doc.add_paragraph()
para(doc, '⚠️ **这两个功能的代码保留在文件里并带完整注释**，而不是直接删掉。'
          '原因是它们记录了「设计边界」——下一个接手的人（或者半年后的自己）'
          '不需要再踩一遍同样的坑。')

# ----------------------------------------------------------------------
doc.add_page_break()
h1(doc, '文档说明')

para(doc, '本文档由项目的实际源码生成，代码段落与源文件行号一一对应。')
para(doc, '对应代码版本：2026-11-29')
para(doc, '项目地址：https://github.com/cloudsea-yunhong/foc-servo-driver')
doc.add_paragraph()
para(doc, '如果代码有改动，行号会偏移，以源文件为准。', size=9.5)

# 保存
doc.save(OUT)
print()
print('=' * 60)
print('文档已生成:', OUT)
print('段落数:', len(doc.paragraphs), ' 表格数:', len(doc.tables))
print('=' * 60)
