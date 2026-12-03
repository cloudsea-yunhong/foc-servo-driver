# -*- coding: utf-8 -*-
"""
生成《FOC 项目代码函数详解》docx
格式参考：CAN项目代码函数详解.docx
"""
import os
import re
from docx import Document
from docx.shared import Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

BASE = r'C:\Users\lenovo\Desktop\FOC\01_固件\foc_selftest'
OUT  = r'C:\Users\lenovo\Desktop\FOC\02_文档\FOC项目代码函数详解.docx'

# ----------------------------------------------------------------------
# 工具
# ----------------------------------------------------------------------
def set_font(run, name='宋体', size=10.5, bold=False, color=None):
    run.font.name = name
    run.font.size = Pt(size)
    run.font.bold = bold
    if color:
        run.font.color.rgb = color
    rpr = run._element.get_or_add_rPr()
    rf = rpr.find(qn('w:rFonts'))
    if rf is None:
        rf = OxmlElement('w:rFonts'); rpr.append(rf)
    rf.set(qn('w:eastAsia'), name)
    rf.set(qn('w:ascii'), name)
    rf.set(qn('w:hAnsi'), name)

def shade(par, fill='F2F2F2'):
    ppr = par._p.get_or_add_pPr()
    shd = OxmlElement('w:shd')
    shd.set(qn('w:val'), 'clear'); shd.set(qn('w:color'), 'auto'); shd.set(qn('w:fill'), fill)
    ppr.append(shd)

def add_body(doc, text, size=10.5, bold=False, space_after=4, indent=0):
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(space_after)
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.line_spacing = 1.25
    if indent:
        p.paragraph_format.left_indent = Cm(indent)
    r = p.add_run(text)
    set_font(r, '宋体', size, bold)
    return p

def add_code(doc, lines, start_no):
    """一段代码：整体放进一个单元格，等宽字体 + 浅灰底（宽度整齐、可跨页）"""
    t = doc.add_table(rows=1, cols=1)
    t.style = 'Table Grid'
    t.autofit = False
    t.columns[0].width = Cm(16.4)
    cell = t.cell(0, 0)
    cell.width = Cm(16.4)
    tcpr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement('w:shd')
    shd.set(qn('w:val'), 'clear'); shd.set(qn('w:color'), 'auto'); shd.set(qn('w:fill'), 'F7F7F7')
    tcpr.append(shd)
    mar = OxmlElement('w:tcMar')
    for side in ('top', 'start', 'bottom', 'end'):
        e = OxmlElement('w:' + side)
        e.set(qn('w:w'), '70'); e.set(qn('w:type'), 'dxa')
        mar.append(e)
    tcpr.append(mar)

    first = True
    for i, ln in enumerate(lines):
        p = cell.paragraphs[0] if first else cell.add_paragraph()
        first = False
        pf = p.paragraph_format
        pf.space_after = Pt(0); pf.space_before = Pt(0); pf.line_spacing = 1.0
        r = p.add_run('%5d  %s' % (start_no + i, ln.replace('\t', '    ')))
        set_font(r, 'Consolas', 8)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)

def add_table(doc, rows, widths=None, header_fill='D9E2F3'):
    t = doc.add_table(rows=len(rows), cols=len(rows[0]))
    t.style = 'Table Grid'
    t.alignment = WD_TABLE_ALIGNMENT.LEFT
    t.autofit = False
    # 列宽必须同时设到 column 和每个 cell 上，LibreOffice/Word 才会照做
    if widths:
        for ci, w in enumerate(widths):
            t.columns[ci].width = Cm(w)
    for ri, row in enumerate(rows):
        for ci, val in enumerate(row):
            cell = t.cell(ri, ci)
            cell.text = ''
            if widths:
                cell.width = Cm(widths[ci])
            p = cell.paragraphs[0]
            p.paragraph_format.space_after = Pt(1)
            p.paragraph_format.space_before = Pt(1)
            r = p.add_run(str(val))
            set_font(r, '宋体', 9, bold=(ri == 0))
            if ri == 0:
                tcpr = cell._tc.get_or_add_tcPr()
                shd = OxmlElement('w:shd')
                shd.set(qn('w:val'), 'clear'); shd.set(qn('w:fill'), header_fill)
                tcpr.append(shd)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)
    return t

def h1(doc, text):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(16); p.paragraph_format.space_after = Pt(6)
    r = p.add_run(text); set_font(r, '微软雅黑', 16, bold=True, color=RGBColor(0x1F, 0x3B, 0x63))
    p.style = doc.styles['Heading 1']
    return p

def h2(doc, text):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(12); p.paragraph_format.space_after = Pt(4)
    r = p.add_run(text); set_font(r, '微软雅黑', 13, bold=True, color=RGBColor(0x2E, 0x54, 0x8C))
    p.style = doc.styles['Heading 2']
    return p

def h3(doc, text):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(9); p.paragraph_format.space_after = Pt(3)
    r = p.add_run(text); set_font(r, '微软雅黑', 11, bold=True)
    p.style = doc.styles['Heading 3']
    return p

def kv(doc, key, val):
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(2)
    p.paragraph_format.line_spacing = 1.2
    r1 = p.add_run(key); set_font(r1, '宋体', 10, bold=True)
    r2 = p.add_run(val); set_font(r2, '宋体', 10)
    return p

# ----------------------------------------------------------------------
# 源码读取
# ----------------------------------------------------------------------
_cache = {}
def src(rel):
    if rel not in _cache:
        p = os.path.join(BASE, rel)
        with open(p, encoding='utf-8', errors='replace') as f:
            _cache[rel] = f.read().split('\n')
    return _cache[rel]

def lines_of(rel, a, b):
    """取 [a,b] 行（1-based，含两端）"""
    L = src(rel)
    return L[a-1:b]

# --- 注释精简后，旧行号需要映射到新文件 -------------------------------
_OLD = {
    'Board/foc_core.c':  os.path.join(os.environ.get('TEMP', '.'), 'bak_foc_core.c'),
    'Board/foc_ctrl.c':  os.path.join(os.environ.get('TEMP', '.'), 'bak_foc_ctrl.c'),
    'Board/focapp.c':    os.path.join(os.environ.get('TEMP', '.'), 'bak_focapp.c'),
    'Board/hw_config.h': os.path.join(os.environ.get('TEMP', '.'), 'bak_hw_config.h'),
}
_oldcache = {}
def old_src(rel):
    if rel not in _oldcache:
        p = _OLD.get(rel)
        if p and os.path.exists(p):
            with open(p, encoding='utf-8', errors='replace') as f:
                _oldcache[rel] = f.read().split('\n')
        else:
            _oldcache[rel] = None
    return _oldcache[rel]

def _code_of(line):
    s = re.sub(r'/\*.*?\*/', '', line)
    s = re.sub(r'//.*$', '', s).rstrip()
    return s if s.strip() else None

def remap(rel, a, b):
    """旧行号范围 a..b -> 精简后的新范围"""
    old = old_src(rel)
    if old is None:
        return a, b
    new = src(rel)
    anchors = [x for x in (_code_of(l) for l in old[a-1:b]) if x]
    if not anchors:
        return a, b
    first, last = anchors[0], anchors[-1]

    na = None
    for i, l in enumerate(new):
        if _code_of(l) == first:
            na = i + 1
            break
    if na is None:
        return a, b
    if first == last:
        return na, na
    for i in range(na, len(new)):
        if _code_of(new[i]) == last:
            return na, i + 1
    return na, b

def find_func(rel, name):
    """按名字在新文件里定位函数体 (起, 止)"""
    L = src(rel)
    pat = re.compile(r'\b' + re.escape(name) + r'\s*\(')
    for i, ln in enumerate(L):
        s = ln.strip()
        if s.startswith(('/*', '*', '//')):
            continue
        if pat.search(s) and not s.endswith(';'):
            j = i
            while j < len(L) and '{' not in L[j]:
                j += 1
            if j >= len(L):
                continue
            depth = 0
            k = j
            while k < len(L):
                depth += L[k].count('{') - L[k].count('}')
                if depth == 0 and k > i:
                    return i + 1, k + 1
                k += 1
    return None, None

def remap_in(rel, ra, rb, lo, hi):
    """把旧范围映射到新文件的 [lo, hi] 之内（避免重复代码匹配到别的函数）"""
    old = old_src(rel)
    if old is None:
        return ra, rb
    new = src(rel)
    anchors = [x for x in (_code_of(l) for l in old[ra-1:rb]) if x]
    if not anchors:
        return ra, rb
    first, last = anchors[0], anchors[-1]

    na = None
    for i in range(lo - 1, min(hi, len(new))):
        if _code_of(new[i]) == first:
            na = i + 1
            break
    if na is None:
        return ra, rb
    if first == last:
        return na, na
    for i in range(na, min(hi, len(new))):
        if _code_of(new[i]) == last:
            return na, i + 1
    return na, rb

def func_block(doc, rel, name, a, b, role, proto, source, blocks):
    fa, fb = find_func(rel, name)
    if fa is None:
        fa, fb = remap(rel, a, b)
    h3(doc, '%s()' % name)
    kv(doc, '作用：', role)
    kv(doc, '原型：', proto)
    kv(doc, '位置：', '%s  L%d–L%d（%d 行）' % (rel, fa, fb, fb - fa + 1))
    kv(doc, '来源：', source)
    add_body(doc, '代码：', 10, bold=True, space_after=2)
    add_code(doc, lines_of(rel, fa, fb), fa)
    add_body(doc, '代码段说明：', 10, bold=True, space_after=2)
    rows = [['行范围', '这段代码在做什么']]
    for (ra, rb, txt) in blocks:
        na, nb = remap_in(rel, ra, rb, fa, fb)
        rows.append(['L%d–L%d' % (na, nb), txt])
    add_table(doc, rows, [2.6, 13.4])

# ----------------------------------------------------------------------
# 文档
# ----------------------------------------------------------------------
doc = Document()
sec = doc.sections[0]
sec.page_width = Cm(21.0); sec.page_height = Cm(29.7)
sec.left_margin = Cm(2.2); sec.right_margin = Cm(2.2)
sec.top_margin = Cm(2.2); sec.bottom_margin = Cm(2.2)

# ============ 封面 ============
for _ in range(5):
    doc.add_paragraph()
p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
r = p.add_run('无刷电机 FOC 三环伺服驱动器'); set_font(r, '微软雅黑', 26, bold=True, color=RGBColor(0x1F, 0x3B, 0x63))
p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
r = p.add_run('代码函数详解'); set_font(r, '微软雅黑', 26, bold=True, color=RGBColor(0x1F, 0x3B, 0x63))
doc.add_paragraph()
p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
r = p.add_run('按函数讲作用，再讲函数里的代码段'); set_font(r, '宋体', 12, color=RGBColor(0x60, 0x60, 0x60))
for _ in range(6):
    doc.add_paragraph()

info = [
    ['文档', 'FOC 项目代码函数详解'],
    ['硬件', 'STM32F407VET6 + SimpleFOC mini V2.0（DRV8316）+ MT6701 编码器 + 2804 电机'],
    ['控制结构', '位置环 → 速度环 → 电流环 三级串级（1 kHz）＋ 20 kHz PWM 载波'],
    ['代码版本', '2026-12-01（GitHub: cloudsea-yunhong/foc-servo-driver @ main）'],
    ['项目路径', '01_固件/foc_selftest/'],
    ['文档范围', '项目自写代码（Board/ 目录）；Core/ 下 CubeMX 生成部分只做说明'],
    ['函数总数', '自写代码 52 个函数（4 个文件）'],
]
add_table(doc, [['项目', '内容']] + info, [3.0, 13.0])
doc.add_page_break()

# ============ 阅读说明 ============
h1(doc, '阅读说明')
add_body(doc, '这份文档以“函数”为单位：每个函数先讲它是干什么的，再列出函数体代码（带原始行号），'
              '最后用表格解释函数里的每一段代码。')
add_body(doc, '和逐行版相比，它不会把括号、空行单独列成一行，读起来更像一份代码讲解，而不是代码清单。')
add_body(doc, '代码块里的行号是源文件中的真实行号，可以直接跳过去对照。表格里的“行范围”同样用这个行号。')

h2(doc, '读代码的建议顺序')
add_body(doc, '不要从 main.c 开始读。这个项目的正确顺序是：')
add_table(doc, [
    ['顺序', '文件', '为什么先读它'],
    ['1', 'hw_config.h', '所有引脚、限幅、电机参数的唯一出处，先建立“这块板子怎么接线”的概念'],
    ['2', 'foc_core.c', '纯数学，没有硬件依赖——Clarke/Park/SVPWM 看懂了这个项目就懂一半'],
    ['3', 'foc_ctrl.c', 'PI 控制器怎么写、三环怎么串起来、限幅放在哪一层'],
    ['4', 'focapp.c', '把上面两部分接到真实外设上：定时器、ADC、编码器、串口'],
    ['5', 'Core/Src/*.c', 'CubeMX 生成的初始化，只看不改'],
], [1.6, 3.4, 11.0])

h2(doc, '函数来源标记')
add_body(doc, '每个函数标题后面不一定带标记，来源统一写在函数头部的“来源”一行。对照关系如下：')
add_table(doc, [
    ['标记', '含义', '要自己写'],
    ['[手写]', '项目自己写，是理解这个项目的核心', '是'],
    ['[生成框架+手写]', 'CubeMX/Keil 生成框架，里面加了业务代码', '是（业务部分）'],
    ['[自动生成]', 'CubeMX/Keil/ST HAL 生成，不需要改', '否'],
], [3.4, 10.0, 3.0])

doc.add_page_break()

# ============ 目录 ============
h1(doc, '目录')
toc = [
    '第 0 章  项目总览',
    '第 1 章  硬件配置 hw_config.h',
    '第 2 章  数学核心 foc_core.c',
    '第 3 章  级联控制 foc_ctrl.c',
    '第 4 章  应用层 focapp.c',
    '第 5 章  CubeMX 生成部分（Core/）',
    '第 6 章  串口协议与遥测速查',
    '第 7 章  未使用的旧文件',
    '附录 A  一句话总结每个函数',
]
for t in toc:
    add_body(doc, t, 11, indent=0.4)

doc.add_page_break()

# ============ 第 0 章 项目总览 ============
h1(doc, '第 0 章  项目总览')

h2(doc, '0.1  这个项目在做什么')
add_body(doc, '一块 STM32F407 最小系统板，通过 10 针排线接一块 DRV8316 三相驱动板，'
              '驱动一个 2804 云台电机，电机尾部装一颗 MT6701 磁编码器做位置反馈。')
add_body(doc, '固件把三相电流采样回来，用 Clarke/Park 变换投影到转子的 dq 坐标系，'
              '再用两个 PI 把 Id 压到 0、把 Iq 调到目标值，输出 Vd/Vq，'
              '经反 Park 和 SVPWM 变成三路占空比，送进 TIM1。'
              '外面再套速度环和位置环，构成三级串级。')

h2(doc, '0.2  文件清单与职责')
add_table(doc, [
    ['文件', '行数', '职责', '来源'],
    ['Board/hw_config.h', '272', '引脚映射、限幅、电机参数、板级说明', '[手写]'],
    ['Board/foc_core.c/.h', '266 / 136', 'Clarke/Park/反Park/SVPWM、sin-cos 查表、数学自检', '[手写]'],
    ['Board/foc_ctrl.c/.h', '296 / 117', 'PI 控制器、三环串级、限幅与抗饱和', '[手写]'],
    ['Board/focapp.c/.h', '1048 / 7', '外设初始化、20 kHz ISR、1 kHz 控制步、状态机、串口协议', '[手写]'],
    ['Core/Src/main.c', '225', '入口：HAL_Init → SystemClock_Config → FocApp_Init → while(1) FocApp_Loop', '[生成框架+手写]'],
    ['Core/Src/tim.c', '225', 'TIM2/TIM3 的 CubeMX 初始化（本工程未使用）', '[自动生成]'],
    ['Core/Src/usart.c', '124', 'USART1 的 CubeMX 初始化（本工程未使用，实际用 USART2）', '[自动生成]'],
    ['Core/Src/stm32f4xx_it.c', '195', '异常与 TIM2/TIM4 中断入口', '[自动生成]'],
], [3.6, 2.2, 8.4, 2.6])

h2(doc, '0.3  一份数据从采样到输出的完整路径')
add_body(doc, '下面这条链是 1 kHz 控制步（foc_step_1khz）里发生的事情，理解它就理解了这个项目：')
add_table(doc, [
    ['步骤', '做什么', '在哪个函数'],
    ['①', '等 TIM1 计数器进入低边导通窗口，再启动 ADC 采三路电流', 'wait_low_side_window + adc1_read_injected'],
    ['②', '电流原始值减零点、乘系数，变成安培', 'cs_raw_to_amp'],
    ['③', '坏掉的一路用基尔霍夫定律重构（Ia = -(Ib+Ic)）', 'foc_step_1khz 内'],
    ['④', '机械角 × 7 极对 − 对齐偏置 = 电角度', 'foc_step_1khz 内'],
    ['⑤', '三相电流 → αβ（Clarke）→ dq（Park）', 'foc_clarke + foc_park_sc'],
    ['⑥', '两个 PI 分别把 Id 调到 0、把 Iq 调到目标', 'foc_ctrl_current_loop'],
    ['⑦', 'Vd/Vq → αβ（反 Park）→ 三路占空比（SVPWM）', 'foc_inv_park_sc + foc_svpwm'],
    ['⑧', '占空比 × ARR 写进比较寄存器，20 kHz 中断负责真正输出', 'apply_duty + TIM1 ISR'],
], [1.2, 10.4, 5.4])

h2(doc, '0.4  两个中断，两种频率')
add_table(doc, [
    ['中断', '频率', '优先级', '干什么', '耗时预算'],
    ['TIM1_UP_TIM10_IRQHandler', '20 kHz', '4', '镜像编码器电平、把 s_ccr 推到比较寄存器、每 20 次置 1 kHz 标志', '约 2 µs / 50 µs'],
    ['USART2_IRQHandler', '按字节', '6', '收发环形缓冲各推进一个字节', '小于 1 µs'],
], [5.4, 2.0, 1.8, 6.4, 3.2])
add_body(doc, '注意：ADC 采样和全部控制运算都不在 20 kHz 中断里，而是在主循环的 1 kHz 步里。'
              '原因写在代码注释里——在 20 kHz 中断里采 ADC 实测不可靠，而且会超过 50 µs 预算。')

h2(doc, '0.5  状态机')
add_table(doc, [
    ['状态', '进入方式', '在做什么'],
    ['ST_IDLE', '上电 / 发 S', '三相 50%，电压输出 0'],
    ['ST_ALIGN', '发 A', '强制电角度 0，只给 Vd=1.0 V，把转子拉到已知位置，持续 1 s'],
    ['ST_OPENLOOP', '发 O', '不用编码器，自己造电角度，频率从 0.5 Hz 斜坡到 3 Hz，Vq=5 V'],
    ['ST_TORQUE', '发 T<A>', 'Iq 直接给目标值，电流环闭环'],
    ['ST_VELOCITY', '发 V<rad/s>', '速度环 → 电流环'],
    ['ST_POSITION', '发 P<rad> / R<圈>', '位置环 → 速度环 → 电流环'],
    ['ST_FAULT', '上电零点校准失败', '拒绝一切运动命令，只允许 H/Q/S'],
], [3.0, 4.6, 9.4])

doc.add_page_break()

# ============ 第 1 章 hw_config.h ============
h1(doc, '第 1 章  硬件配置 hw_config.h')
add_body(doc, '这个文件没有函数，全是宏定义。但它是整个项目的“接线图 + 参数表”，'
              '改动任何一项都必须重新验证对齐、方向和增益。')
add_body(doc, '来源：[手写]    位置：Board/hw_config.h  L1–L272')

h2(doc, '1.1  电流采样')
add_table(doc, [
    ['宏', '值', '含义'],
    ['CS_GAIN_V_PER_A', '0.15', 'DRV8316 电流采样增益 [V/A]，RGAIN 接 AGND'],
    ['CS_ZERO_VOLT', '1.66', '零电流时采样输出 [V]，实测值（AVDD/2）'],
    ['CS_CAL_SAMPLES', '64', '上电零点校准的平均次数'],
    ['ADC_VREF_V', '3.30', 'F407 自己的 VDDA，不是驱动板的 AVDD'],
    ['ADC_MAX_COUNT', '4095', '12 位 ADC 满量程'],
    ['CS_COUNT_TO_AMP(c)', '—', '把 ADC 计数换算成安培的宏（未在 focapp 中使用，实际用 cs_raw_to_amp）'],
], [4.6, 2.2, 10.2])
add_body(doc, '这里有一个容易踩的坑：1.66 V 和标称的 1.65 V 只差 10 mV，'
              '但 10 mV ÷ 0.15 V/A = 67 mA，占了这台电机 0.5 A 额定值的 13%。'
              '所以固件必须跑上电零点校准，不能用这个宏当零点。')

h2(doc, '1.2  电机参数')
add_table(doc, [
    ['宏', '值', '含义'],
    ['MOTOR_POLE_PAIRS', '7', '12N14P → 7 极对，机械角 × 7 = 电角度'],
    ['MOTOR_PHASE_R', '2.55', '相电阻 [Ω]'],
    ['MOTOR_PHASE_L', '0.00086', '相电感 [H]'],
    ['MOTOR_KT', '0.0434', '转矩常数 [N·m/A]，力矩 = Kt × Iq'],
    ['MOTOR_KE', '0.0434', '反电动势常数 [V/(rad/s)]'],
    ['MOTOR_I_RATED', '0.50', '额定电流 [A]，正常运行的上限'],
    ['MOTOR_I_MAX', '2.00', '极限电流 [A]'],
    ['MOTOR_V_RATED', '12.0', '额定电压 [V]，SVPWM 的母线电压参数'],
], [4.6, 2.2, 10.2])

h2(doc, '1.3  编码器')
add_table(doc, [
    ['宏', '值', '含义'],
    ['ENC_PPR', '1024', '每转脉冲数（A 相或 B 相单相计数）'],
    ['ENC_CPR', '4096', 'PPR × 4，四倍频后的每转计数'],
    ['ENC_ANGLE_PER_COUNT', '2π/4096', '每个计数对应的机械角 [rad]，约 0.0879°'],
    ['ENC_DIR_SIGN', '−1', '方向符号。实测正转时计数递减，所以取 −1'],
    ['ENC_INPUT_FILTER', '15', 'TIM3 输入滤波器等级（最大，抗毛刺）'],
], [4.6, 2.2, 10.2])
add_body(doc, 'ENC_DIR_SIGN = −1 是这个项目里最容易出事的一个宏。'
              '它改成 +1 时闭环会完全失效（角度反了，Park 变换投影到错误的坐标系），'
              '但开环照样能转，所以现象非常有迷惑性。')

h2(doc, '1.4  PWM 与控制频率')
add_table(doc, [
    ['宏', '值', '含义'],
    ['PWM_FREQ_HZ', '20000', '载波频率 20 kHz'],
    ['PWM_ARR', '4199', '中心对齐时 168 MHz ÷ (2 × 4200) = 20 kHz'],
    ['PWM_CENTER', '2099', '50% 占空比对应的比较值'],
    ['CURRENT_LOOP_HZ', '20000', '标称电流环频率（实际在 1 kHz 主循环里跑）'],
    ['VELOCITY_LOOP_HZ', '1000', '速度环频率'],
    ['POSITION_LOOP_HZ', '1000', '位置环频率'],
], [4.6, 2.2, 10.2])

h2(doc, '1.5  限幅')
add_table(doc, [
    ['宏', '值', '含义'],
    ['LIMIT_I_DEBUG', '0.30 A', '调试用电流上限'],
    ['LIMIT_I_RUN', '0.50 A', '正常运行电流上限（= 额定值）'],
    ['LIMIT_V_DUTY_PCT', '60 %', '电压上限 = 额定电压 × 60% = 7.2 V'],
    ['LIMIT_SPEED_RAD_S', '300', '速度上限 [rad/s]'],
    ['LIMIT_POS_ERR_RAD', '2π', '位置误差钳位 [rad]'],
], [4.6, 2.2, 10.2])

h2(doc, '1.6  引脚映射')
add_table(doc, [
    ['功能', 'MCU 引脚', '外设', '接到驱动板'],
    ['PWM U', 'PA8', 'TIM1_CH1', 'IN1'],
    ['PWM V', 'PA9', 'TIM1_CH2', 'IN2'],
    ['PWM W', 'PA10', 'TIM1_CH3', 'IN3'],
    ['驱动使能', 'PC4', 'GPIO 输出', 'EN'],
    ['编码器 A', 'PC6', 'TIM3_CH1', 'MT6701 A'],
    ['编码器 B', 'PC7', 'TIM3_CH2', 'MT6701 B'],
    ['电流 CS1', 'PC0', 'ADC1_IN10', 'CS1（本工程未使用）'],
    ['电流 CS2', 'PC1', 'ADC1_IN11', 'CS2'],
    ['电流 CS3', 'PC2', 'ADC1_IN12', 'CS3'],
    ['串口 TX', 'PA2', 'USART2_TX', 'CH340 RXD'],
    ['串口 RX', 'PA3', 'USART2_RX', 'CH340 TXD'],
    ['ADC 采样标记', 'PB0', 'GPIO 输出', '逻辑分析仪探头'],
    ['编码器镜像 A', 'PB1', 'GPIO 输出', '逻辑分析仪探头'],
    ['编码器镜像 B', 'PB12', 'GPIO 输出', '逻辑分析仪探头'],
], [3.4, 2.8, 3.4, 7.4])

h2(doc, '1.7  板级说明')
add_body(doc, '文件末尾有一段注释，记录台架上验证通过的配置：接线、ENC_DIR_SIGN、'
              'CS_GAIN、零点计数，以及两相重构的原因。这段注释没有代码，'
              '但它是排查问题的第一手依据——改任何一项之前先读一遍。')

doc.add_page_break()
print('第 0、1 章完成')

# ============ 第 2 章 foc_core.c ============
h1(doc, '第 2 章  数学核心 foc_core.c')
add_body(doc, '这个文件是纯数学，不碰任何外设寄存器。这样做的两个好处写在文件头：'
              '① 可以在 PC 上做单元测试（foc_core_selftest）；② 20 kHz 中断里调用的部分足够短、足够干净。')
add_body(doc, '来源：[手写]    位置：Board/foc_core.c  L1–L266')

h2(doc, '2.1  函数清单')
add_table(doc, [
    ['函数', '作用', '来源'],
    ['foc_clarke', '三相电流 → 静止两相 αβ', '[手写]'],
    ['foc_park', 'αβ → 旋转 dq（内部自己算 sin/cos）', '[手写]'],
    ['foc_inv_park', 'dq → αβ（内部自己算 sin/cos）', '[手写]'],
    ['foc_svpwm', 'αβ → 三路占空比（min-max 中点注入）', '[手写]'],
    ['near', '浮点近似比较（静态，仅供自检用）', '[手写]'],
    ['foc_core_selftest', '六组数学自检，返回失败数', '[手写]'],
    ['sc_build_table', '生成 257 点正弦表（静态）', '[手写]'],
    ['foc_sincos', '查表 + 线性插值算 sin/cos', '[手写]'],
    ['foc_park_sc', 'Park（外部传入 sin/cos）', '[手写]'],
    ['foc_inv_park_sc', '反 Park（外部传入 sin/cos）', '[手写]'],
], [4.4, 9.0, 3.0])
add_body(doc, '注意 foc_park / foc_inv_park 和 foc_park_sc / foc_inv_park_sc 是两套：'
              '前者内部调用 sinf/cosf，后者要求调用者先把 sin/cos 算好。'
              '主控制路径用的是 _sc 版本，因为一次 foc_sincos 就能同时喂给 Park 和反 Park。')

# ---- 各函数 ----
func_block(doc, 'Board/foc_core.c', 'foc_clarke', 17, 23,
    '把三相电流 (ia, ib, ic) 变换到静止两相坐标系 (α, β)。采用幅值不变形式，'
    '所以 (α,β) 的模长等于原三相电流的幅值。',
    'void foc_clarke(float ia, float ib, float ic, foc_ab_t *out)',
    '[手写]；需要自己写：是',
    [(18, 19, '(void)ic —— 明确告诉编译器 C 相输入不参与计算。因为三相无中线，ia+ib+ic≡0，C 相是冗余的，用两相就能确定全部信息'),
     (21, 21, 'Ialpha 直接等于 A 相电流，这是 Clarke 变换的定义'),
     (22, 22, 'Ibeta = (Ialpha + 2×Ib) / √3。写成乘法 FOC_1_SQRT3 而不是除法，省一次除法运算')])

func_block(doc, 'Board/foc_core.c', 'foc_park', 25, 32,
    '把静止坐标系 (α,β) 投影到随转子旋转的 (d,q) 坐标系。输入需要电角度 theta。'
    '这个版本内部自己调 sinf/cosf，主控制路径不用它。',
    'void foc_park(const foc_ab_t *in, float theta, foc_dq_t *out)',
    '[手写]；需要自己写：是',
    [(27, 28, '调 sinf/cosf 算出电角度的正弦余弦。两次三角函数调用在 20 kHz 中断里太慢，这正是后面要做查表版本的原因'),
     (30, 31, '标准 Park 变换：d = αcosθ + βsinθ，q = −αsinθ + βcosθ。物理含义是把坐标轴转到磁极方向上')])

func_block(doc, 'Board/foc_core.c', 'foc_inv_park', 34, 41,
    '反 Park：把旋转坐标系 (d,q) 的电压指令变换回静止坐标系 (α,β)，'
    '交给 SVPWM 去生成占空比。',
    'void foc_inv_park(const foc_dq_t *in, float theta, foc_ab_t *out)',
    '[手写]；需要自己写：是',
    [(36, 37, '同上，调 sinf/cosf'),
     (39, 40, '标准反 Park：α = d·cosθ − q·sinθ，β = d·sinθ + q·cosθ。是 Park 的逆运算')])

func_block(doc, 'Board/foc_core.c', 'foc_svpwm', 47, 85,
    '把静止坐标系电压指令 (Vα, Vβ) 变成三路占空比。用的是 min-max 中点注入法，'
    '数学上等价于对称七段式 SVPWM，但不需要判断扇区。',
    'void foc_svpwm(float alpha, float beta, float vdc, float duty[3])',
    '[手写]；需要自己写：是',
    [(49, 51, '局部变量：三相电压、最大最小、共模偏移、母线倒数'),
     (53, 57, '母线电压低于 1 V 时直接输出三相 50%（平均相电压为零），避免除零和占空比乱跳。这是驱动板没上 12 V 时的安全行为'),
     (58, 58, '预先算 1/vdc，后面要乘三次，省两次除法'),
     (61, 63, '反 Clarke 变换：把 αβ 还原成三相电压。0.866 是 √3/2'),
     (66, 72, '求三相电压中的最大值与最小值。这两行就是这个算法替代“判扇区”的关键'),
     (65, 65, '注释点题：中点注入就是 SVPWM 的零矢量分配'),
     (74, 74, '共模偏移 = −(最大+最小)/2。加上它之后，最大最小关于零对称，三相占空比正好铺满 0~1'),
     (77, 79, '加偏移、除以母线、再 +0.5 居中，得到 0~1 的占空比。0.5 对应零电压输出'),
     (82, 84, '硬钳位到 0~1。注释说明原因：占空比饱和会导致上下桥臂直通')])

func_block(doc, 'Board/foc_core.c', 'near', 91, 96,
    '浮点近似相等判断，只在自检函数里用。（小工具，不是控制路径的一部分）',
    'static int near(float a, float b, float tol)',
    '[手写]；需要自己写：是',
    [(93, 94, '算差值并取绝对值'),
     (95, 95, '差值在容差内则返回 1')])

func_block(doc, 'Board/foc_core.c', 'foc_core_selftest', 98, 197,
    '数学自检：不接任何硬件，只验证变换和调制在数学上是否正确。返回 0 表示全通过，'
    '否则返回失败的项目数。这函数目前没有在上电流程里调用，是给台架调试用的。',
    'int foc_core_selftest(void)',
    '[手写]；需要自己写：是',
    [(100, 103, '失败计数器与临时结构体'),
     (107, 123, '自检 1：构造一组平衡三相电流（相位差 120°），验证 Clarke 后 (α,β) 的模长等于原幅值，且三相之和为零'),
     (126, 139, '自检 2：任取一组 (d,q)，做反 Park 再 Park，验证能原样返回——这是变换可逆性的检查'),
     (142, 145, '自检 3：零电压矢量输入 SVPWM，三相都应该是 50%'),
     (148, 160, '自检 4：输入最大线性矢量 Vdc/√3，验证最高相占空比约 0.933、最低约 0.067。这验证了 SVPWM 的线性范围确实是 Vdc/√3（比正弦调制高 15%）'),
     (163, 176, '自检 5：让矢量转一整圈，每一步都检查三相占空比没有越出 0~1'),
     (179, 193, '自检 6：构造纯 q 轴电流，做反 Park 再 Park，验证结果仍落在 q 轴、d 分量为零——这是“Id 只发热不产生力矩”的数学体现'),
     (195, 196, '返回失败计数，0 表示全部通过')])

func_block(doc, 'Board/foc_core.c', 'sc_build_table', 211, 218,
    '生成 257 点正弦查找表。第一次调用 foc_sincos 时懒加载，之后不再生成。',
    'static void sc_build_table(void)',
    '[手写]；需要自己写：是',
    [(213, 216, '循环 0..256 共 257 个点，每点存 sin(i × 2π/256)。比表长多一个点是给线性插值留的“右邻居”，省掉下标回绕判断'),
     (217, 217, '置就绪标志，避免重复生成')])

func_block(doc, 'Board/foc_core.c', 'foc_sincos', 220, 254,
    '用查表 + 线性插值算出一个角度的正弦和余弦。替代 sinf/cosf，'
    '因为这个函数会被 20 kHz/1 kHz 控制路径反复调用，三角函数调用实测会把 CPU 占满。',
    'void foc_sincos(float theta, float *s, float *c)',
    '[手写]；需要自己写：是',
    [(222, 223, '局部变量：折算后的小数索引、两个插值端点、结果'),
     (225, 227, '第一次调用时生成查找表（懒加载）'),
     (229, 230, '把角度归一化到 [0, 2π)。两个 while 处理正负两个方向'),
     (232, 237, '角度 × (256/2π) 变成表索引坐标；整数部分做下标，小数部分留给插值；下标越界则夹到最后一个'),
     (239, 241, '线性插值：sin = s[i] + frac × (s[i+1] − s[i])'),
     (243, 247, 'cos 不另建表——利用 cos(x) = sin(x + 90°)，把下标平移 1/4 表长（64 个点）即可'),
     (248, 250, '对 cos 再做一次同样的线性插值；右端点越界时回到 0 号点'),
     (252, 253, '通过指针返回结果')])

func_block(doc, 'Board/foc_core.c', 'foc_park_sc', 256, 260,
    'Park 变换，但 sin/cos 由调用者传入。主控制路径用的就是这个版本——'
    '一次 foc_sincos 同时喂给 Park 和反 Park，省掉一次三角函数。',
    'void foc_park_sc(const foc_ab_t *in, float s, float c, foc_dq_t *out)',
    '[手写]；需要自己写：是',
    [(258, 259, '和 foc_park 完全一样的公式，只是把 sinf/cosf 换成入参 s/c')])

func_block(doc, 'Board/foc_core.c', 'foc_inv_park_sc', 262, 266,
    '反 Park，sin/cos 由调用者传入。',
    'void foc_inv_park_sc(const foc_dq_t *in, float s, float c, foc_ab_t *out)',
    '[手写]；需要自己写：是',
    [(264, 265, '和 foc_inv_park 一样的公式，用入参 s/c 代替三角函数调用')])

doc.add_page_break()
print('第 2 章完成')

# ============ 第 3 章 foc_ctrl.c ============
h1(doc, '第 3 章  级联控制 foc_ctrl.c')
add_body(doc, '这个文件只做控制算法，不碰任何外设。三个环通过 foc_ctrl_t 这一个结构体串起来：'
              '外环的输出写进内环的目标值。')
add_body(doc, '来源：[手写]    位置：Board/foc_ctrl.c  L1–L296')
add_body(doc, '文件头的注释值得一读：PI 初始增益来自参考固件，只能当起点；'
              '整定顺序是电流环 → 速度环 → 位置环；'
              '经验法则是外环要比内环慢 5~20 倍，否则串级会振荡。')

h2(doc, '3.1  三环的数据流')
add_table(doc, [
    ['层', '频率', '输入', '输出', '输出限幅到'],
    ['位置环 pi_pos', '1 kHz', '位置误差 [rad]', '速度指令 [rad/s]', 'speed_limit = 300 rad/s'],
    ['速度环 pi_vel', '1 kHz', '速度误差 [rad/s]', '电流指令 [A]', 'i_limit = 0.5 A'],
    ['电流环 pi_id', '1 kHz', 'Id 误差 [A]', 'Vd [V]', 'v_limit = 7.2 V'],
    ['电流环 pi_iq', '1 kHz', 'Iq 误差 [A]', 'Vq [V]', 'v_limit = 7.2 V'],
], [3.6, 2.0, 3.6, 4.0, 4.0])
add_body(doc, '三级限幅是有意设计的保护链：位置误差限幅保护速度不过高，'
              '速度环输出限幅保护电流不过大，电流环输出限幅保护电压不越界。')

h2(doc, '3.2  函数清单')
add_table(doc, [
    ['函数', '作用', '来源'],
    ['foc_pi_init', '初始化一个 PI（增益、限幅、清积分）', '[手写]'],
    ['foc_pi_reset', '只清积分项', '[手写]'],
    ['foc_pi_step', 'PI 单步：P + I、积分钳位、条件积分抗饱和', '[手写]'],
    ['foc_ctrl_init', '初始化整个控制器（四个 PI + 限幅 + 模式）', '[手写]'],
    ['foc_ctrl_reset_integrators', '四个 PI 积分一起清零', '[手写]'],
    ['foc_ctrl_set_mode', '切模式并清积分、清电压输出', '[手写]'],
    ['foc_ctrl_current_loop', '电流环：Id/Iq 两个 PI + 圆形电压限幅', '[手写]'],
    ['foc_ctrl_outer_loops', '外环：按模式决定 Iq 目标（速度环/位置环）', '[手写]'],
    ['foc_ctrl_torque_estimate', '由 Iq 估算力矩 [N·m]', '[手写]'],
], [5.4, 8.0, 3.0])

func_block(doc, 'Board/foc_ctrl.c', 'foc_pi_init', 29, 40,
    '初始化一个 PI 控制器：写增益、清积分、设输出限幅，'
    '并把积分限幅默认设成与输出限幅相同。',
    'void foc_pi_init(foc_pi_t *pi, float kp, float ki, float out_min, float out_max)',
    '[手写]；需要自己写：是',
    [(31, 32, '写比例增益和积分增益'),
     (33, 33, '积分项清零——切模式或重新初始化时必须清，否则会把上一次的积分带过来'),
     (34, 35, '写输出限幅上下界'),
     (36, 37, '积分项自身的限幅默认等于输出限幅。抗饱和的第一道防线'),
     (39, 39, '积分分离阈值默认 0，即关闭。这个特性试过但被否决了，见 foc_pi_step 里的注释')])

func_block(doc, 'Board/foc_ctrl.c', 'foc_pi_reset', 42, 45,
    '只把积分清零。切模式时调用，防止上一次残留的积分造成突跳。',
    'void foc_pi_reset(foc_pi_t *pi)',
    '[手写]；需要自己写：是',
    [(44, 44, '积分项清零；增益和限幅保持不变')])

func_block(doc, 'Board/foc_ctrl.c', 'foc_pi_step', 47, 93,
    'PI 控制器单步计算：输出 = Kp×误差 + 积分项，带两层抗积分饱和。'
    '这是整个项目里被调用最频繁的函数（四个 PI 都走它）。',
    'float foc_pi_step(foc_pi_t *pi, float error, float dt)',
    '[手写]；需要自己写：是',
    [(49, 51, '先算 P 项；声明新的积分值和输出值'),
     (53, 64, '一整段注释，记录“积分分离”这个特性的来龙去脉：想法是误差大时冻结积分避免过冲；台架实测后被否决，因为位置环冻结积分后失去了唯一能消除残差的机制，轴会停在目标之前；结论是正确做法是梯形速度规划而不是在这里打补丁'),
     (65, 70, '积分分离的实际实现。由于 i_sep_thresh 处处初始化为 0，这个分支实际是死代码，保留下来作为文档'),
     (73, 73, '对积分项本身做钳位——抗饱和第 1 部分。防止积分无限累积'),
     (75, 75, '输出 = P 项 + 积分项'),
     (79, 89, '条件积分——抗饱和第 2 部分。如果输出已经饱和且误差方向与饱和方向相同，就冻结积分（不让它继续往饱和方向累），这样退出饱和时能快速恢复'),
     (91, 92, '把（可能被冻结的）积分写回结构体，返回输出值')])

func_block(doc, 'Board/foc_ctrl.c', 'foc_ctrl_init', 99, 137,
    '初始化整个三环控制器：清零所有目标与反馈、设置保守限幅、'
    '按“电流环最内最宽 → 速度环 → 位置环最慢”的顺序初始化四个 PI。',
    'void foc_ctrl_init(foc_ctrl_t *c)',
    '[手写]；需要自己写：是',
    [(101, 104, '四个目标值清零：Id、Iq、速度、位置'),
     (106, 109, '四个反馈量清零'),
     (111, 113, '电压输出与电角度清零'),
     (116, 118, '三个限幅：电流用调试值 0.3 A（保守），电压 = 12 V × 60% = 7.2 V，速度 300 rad/s'),
     (123, 124, '电流环两个 PI：Id 用 kp=0.50/ki=10，Iq 用 kp=0.20/ki=10。注释解释了为什么 Id 给更硬的增益——它的目标恒为 0，不需要跟随动态'),
     (129, 129, '速度环 PI：kp=0.80/ki=8.00，输出限幅到 i_limit（即输出的是电流指令）'),
     (134, 134, '位置环 PI：kp=3.0/ki=0.40，输出限幅到 speed_limit（即输出的是速度指令）'),
     (136, 136, '初始模式设为 STOP')])

func_block(doc, 'Board/foc_ctrl.c', 'foc_ctrl_reset_integrators', 139, 145,
    '把四个 PI 的积分一起清零。切模式时统一调用。',
    'void foc_ctrl_reset_integrators(foc_ctrl_t *c)',
    '[手写]；需要自己写：是',
    [(141, 144, '依次清 Id / Iq / 速度 / 位置四个 PI 的积分项')])

func_block(doc, 'Board/foc_ctrl.c', 'foc_ctrl_set_mode', 147, 156,
    '切换控制模式。如果模式真的变了，先清积分、清电压输出，再记录新模式。',
    'void foc_ctrl_set_mode(foc_ctrl_t *c, foc_mode_t mode)',
    '[手写]；需要自己写：是',
    [(149, 154, '只在模式发生变化时做清理，避免重复调用时的无谓开销。清积分防止跨模式残留；电压清零；电角度刻意保留（注释：角度绝对不能跳，否则转子会瞬间失步）'),
     (155, 155, '记录新模式')])

func_block(doc, 'Board/foc_ctrl.c', 'foc_ctrl_current_loop', 162, 189,
    '电流环：两个 PI 分别把 Id 调到 0、把 Iq 调到目标，'
    '然后对 (Vd,Vq) 整体做圆形限幅，保证不超出 SVPWM 的线性范围。',
    'void foc_ctrl_current_loop(foc_ctrl_t *c, float dt)',
    '[手写]；需要自己写：是',
    [(164, 164, '局部变量：两个电压指令、矢量长度、缩放系数'),
     (167, 170, '每次进来先把 PI 的输出限幅同步到当前的 v_limit。这样改 v_limit 立刻生效，不用重新 init'),
     (173, 173, 'd 轴 PI：目标是 c->target_id（正常情况恒为 0），反馈是 id_meas。输出 Vd'),
     (175, 175, 'q 轴 PI：目标是 target_iq，反馈是 iq_meas。输出 Vq。注释点明 T = Kt × Iq'),
     (180, 185, '圆形电压限幅。关键点：不是分别钳位 Vd 和 Vq，而是把整个矢量按比例缩放，这样矢量的角度不变——角度是电流环唯一在乎的东西，单独钳位会扭曲角度'),
     (187, 188, '把结果写回结构体，供反 Park 使用')])

func_block(doc, 'Board/foc_ctrl.c', 'foc_ctrl_outer_loops', 195, 287,
    '外环调度：按当前模式决定 Iq 目标值。'
    'STOP 归零、TORQUE 直接用指令、VELOCITY 走速度环、POSITION 走位置环串速度环。',
    'void foc_ctrl_outer_loops(foc_ctrl_t *c, float dt)',
    '[手写]；需要自己写：是',
    [(197, 197, '按模式分支——这是“三环”在代码里唯一体现层数的地方'),
     (199, 202, 'STOP：目标速度和目标电流都归零'),
     (204, 224, 'TORQUE：力矩模式。注释解释了一个重要现象——空载电机给恒定力矩会一直加速，直到反电动势把电流压住（这台电机约 2600 rpm）。物理上正常，但台架上看着像失控且线圈会热'),
     (212, 221, '所以加了一个“超速折叠”：速度超过 120 rad/s（约 1146 rpm）后，按 (v_knee/|v|) 的比例衰减电流指令，最低衰减到 5%'),
     (222, 222, '衰减后再钳位到 i_limit，防止异常值'),
     (226, 230, 'VELOCITY：速度环。把速度 PI 的输出限幅同步到 i_limit，然后算 Iq = PI(目标速度 − 实测速度)'),
     (232, 278, 'POSITION：位置模式，分两级“stage 1 → stage 2”'),
     (238, 239, 'stage 1 之前：先把位置误差钳位到 ±2π，防止一开始误差巨大导致速度指令爆表'),
     (241, 243, 'stage 1：位置 PI 把位置误差变成速度指令，输出限幅到 speed_limit'),
     (254, 266, '一整段注释，记录“摩擦补偿”这个特性的想法与结果：小电机的静摩擦阈值约 0.8 rad/s，误差变小后 PI 要的速度落进死区，轴会走走停停（粘滑蠕动）；想法是“不要命令 0~阈值之间的速度，直接跳到阈值”；台架实测被否决——强制最小速度和 PI 项互相打架，要求转 1 rad 结果转了 57 圈；结论同样是该用梯形速度规划'),
     (267, 271, '上面那段补偿的代码已被替换成空操作；积分分离阈值显式设为 0（关闭），并指向 foc_pi_step 里的注释'),
     (274, 276, 'stage 2：速度 PI 把（位置环给出的）速度指令跟踪成 Iq 目标'),
     (285, 286, '无论哪个模式，Id 目标恒为 0——表贴式 PMSM 的 d 轴电流只发热不产生力矩')])

func_block(doc, 'Board/foc_ctrl.c', 'foc_ctrl_torque_estimate', 293, 296,
    '用实测 Iq 估算输出力矩。纯诊断用，控制路径不依赖它。',
    'float foc_ctrl_torque_estimate(const foc_ctrl_t *c)',
    '[手写]；需要自己写：是',
    [(295, 295, '力矩 = Kt × Iq。Kt 来自 hw_config.h 的 MOTOR_KT = 0.0434 N·m/A')])

doc.add_page_break()
print('第 3 章完成')

# ============ 第 4 章 focapp.c ============
h1(doc, '第 4 章  应用层 focapp.c')
add_body(doc, '这是最大的一个文件（1048 行、32 个函数），把 foc_core 的数学和 foc_ctrl 的控制'
              '接到真实的定时器、ADC、编码器和串口上。')
add_body(doc, '来源：[手写]    位置：Board/focapp.c  L1–L1048')
add_body(doc, '文件头有一段非常重要的时序说明：所有控制周期都来自 TIM1 更新中断，'
              '没有任何一处依赖 HAL_GetTick()——因为它的时基在这块板上被证明不可靠。')

h2(doc, '4.1  文件内的分组')
add_table(doc, [
    ['组', '函数', '干什么'],
    ['文件头常量', '—', '两相重构开关、1 kHz 分频、对齐/开环参数'],
    ['全局状态', '—', '定时器句柄、控制器、状态机、ISR 域变量、编码器、校准值'],
    ['串口收发', 'USART2_IRQHandler、rx_get、uart2_init、state_name、log_printf、log_f2', '环形缓冲收发、格式化输出'],
    ['外设初始化', 'en_init、en_off、enc_mirror_init、mark_init、tim1_pwm_init、tim3_encoder_init、adc1_init', 'GPIO / TIM1 PWM / TIM3 编码器 / ADC1'],
    ['电流采样', 'adc_read_ch、wait_low_side_window、adc1_read_injected、cs_calibrate、cs_raw_to_amp', '窗口同步采样、零点校准、换算'],
    ['反馈与输出', 'encoder_update、apply_duty、output_zero', '测速、写占空比'],
    ['实时控制', 'TIM1_UP_TIM10_IRQHandler、foc_step_1khz', '20 kHz 中断 + 1 kHz 控制步'],
    ['状态切换', 'enter_idle / align / openloop / torque / velocity / position', '六个 enter_* 函数'],
    ['命令解析', 'handle_command、poll_uart', '串口协议'],
    ['公开入口', 'FocApp_Init、FocApp_Loop', '被 main.c 调用'],
], [2.6, 8.2, 6.0])

h2(doc, '4.2  串口收发')
func_block(doc, 'Board/focapp.c', 'USART2_IRQHandler', 127, 150,
    'USART2 中断：发送方向从环形缓冲取字节写进数据寄存器，接收方向把字节存进环形缓冲。'
    '收发共用一个中断。',
    'void USART2_IRQHandler(void)',
    '[手写]；需要自己写：是',
    [(130, 137, '发送方向：如果 TXE（发送寄存器空）置位且缓冲非空，就取一个字节写 DR、尾指针前移；缓冲空了就关掉 TXEIE——这样空闲时不产生中断'),
     (139, 146, '接收方向：如果 RXNE 置位，读出字节；缓冲区没满就存进去（满则静默丢弃，不覆盖旧数据）'),
     (147, 149, '清溢出/帧错误/噪声错误标志。读一次 DR 即可清除，防止错误标志卡住中断')])

func_block(doc, 'Board/focapp.c', 'rx_get', 152, 160,
    '从接收环形缓冲取出一个字节。非阻塞。',
    'static int rx_get(uint8_t *out)',
    '[手写]；需要自己写：是',
    [(154, 156, '头尾指针相等说明缓冲区空，返回 0'),
     (157, 159, '取出字节、尾指针前移、返回 1')])

func_block(doc, 'Board/focapp.c', 'uart2_init', 164, 194,
    '初始化 USART2（115200 8N1）并打开接收中断。'
    '注释记录了一个真实 bug：原来的阻塞式发送会让到达的字节被丢掉，导致命令随机失效。',
    'static void uart2_init(void)',
    '[手写]；需要自己写：是',
    [(168, 169, '开 USART2 和 GPIOA 时钟'),
     (171, 176, 'PA2/PA3 配成复用推挽 + 上拉，AF7'),
     (178, 186, '115200、8 位、1 停止位、无校验、收发模式、无硬件流控、16 倍过采样'),
     (188, 193, '开 RXNE 中断，NVIC 优先级 6——比控制环的 4 低，保证控制环优先。'
                '上面那行注释解释了为什么必须用中断：原来的 100 ms 遥测在 HAL_UART_Transmit 里阻塞约 17 ms，'
                '这期间到达的命令字节会被丢掉')])

func_block(doc, 'Board/focapp.c', 'state_name', 198, 209,
    '把状态编号翻译成 6 字符以内的 ASCII 标签，用于遥测。'
    '刻意不用中文：AC6 不能在字符串字面量里塞多字节字符。',
    'static const char *state_name(unsigned st)',
    '[手写]；需要自己写：是',
    [(200, 208, 'switch 把 0~5 映射到 STOP/ALIGN/OPEN/TORQUE/SPEED/POS，其他一律 FAULT。'
                '用最短的形式，保证遥测一行不超宽')])

func_block(doc, 'Board/focapp.c', 'log_printf', 213, 237,
    '格式化输出到串口发送环形缓冲。非阻塞：只往缓冲里塞，实际发送交给中断。'
    '这是替代 HAL_UART_Transmit 的关键函数。',
    'static void log_printf(const char *fmt, ...)',
    '[手写]；需要自己写：是',
    [(218, 220, '用 vsnprintf 格式化到静态缓冲 s_txbuf（230 字节）'),
     (222, 225, '返回值是“本应写入的长度”，可能超过缓冲，这里裁剪到 sizeof−1'),
     (226, 235, '逐字节往 TX 环形缓冲里塞；缓冲满就 break（丢弃剩余部分，绝不阻塞调用者）'),
     (234, 234, '打开 TXEIE，让中断开始往外发。这一步是“惰性启动”——没有数据时不产生发送中断')])

func_block(doc, 'Board/focapp.c', 'log_f2', 240, 246,
    '打印带两位小数的浮点数。newlib-nano 没有浮点 printf，所以手工拆整数和小数部分。',
    'static void log_f2(const char *tag, float v)',
    '[手写]；需要自己写：是',
    [(242, 244, '取整数部分；小数部分 ×100 取整；负数的符号已被整数部分吸收，所以取绝对值'),
     (245, 245, '按 “tag=整数.两位小数 ” 的格式输出')])

h2(doc, '4.3  外设初始化')
func_block(doc, 'Board/focapp.c', 'en_init', 251, 262,
    '把驱动板 EN 脚（PC4）配成推挽输出，并初始化为高电平（使能驱动）。',
    'static void en_init(void)',
    '[手写]；需要自己写：是',
    [(255, 260, '开 GPIOC 时钟，PC4 配推挽输出、无上下拉、低速'),
     (261, 261, '初始拉高，让 DRV8316 处于使能状态')])

func_block(doc, 'Board/focapp.c', 'en_off', 264, 267,
    '拉低 EN，关断驱动输出。留作紧急关断用。',
    'static void en_off(void)',
    '[手写]；需要自己写：是',
    [(266, 266, 'PC4 拉低')])

func_block(doc, 'Board/focapp.c', 'enc_mirror_init', 274, 283,
    '把 PB1/PB12 配成推挽输出，作为编码器 A/B 电平的“镜像口”，'
    '好让逻辑分析仪在不干扰真实编码器的情况下观察正交波形。',
    'static void enc_mirror_init(void)',
    '[手写]；需要自己写：是',
    [(278, 282, 'PB1/PB12 推挽输出、无上下拉、超高速（要在 20 kHz 内跟上翻转）')])

func_block(doc, 'Board/focapp.c', 'mark_init', 285, 296,
    '把 PB0 配成推挽输出，用作 ADC 采样窗口的标记信号——'
    '逻辑分析仪看到它高电平，就知道此刻正在采样。',
    'static void mark_init(void)',
    '[手写]；需要自己写：是',
    [(289, 294, '开 GPIOB 时钟，PB0 推挽输出、超高速'),
     (295, 295, '初始为低')])

func_block(doc, 'Board/focapp.c', 'tim1_pwm_init', 301, 350,
    '配置 TIM1 输出 20 kHz 中心对齐三相互补 PWM，并使能更新中断。'
    '这是整个固件的心跳：控制周期、dt 计算、遥测时基全部来自它。',
    'static void tim1_pwm_init(void)',
    '[手写]；需要自己写：是',
    [(308, 309, '开 TIM1 和 GPIOA 时钟'),
     (311, 316, 'PA8/PA9/PA10 配复用推挽、超高速、AF1'),
     (318, 325, '中心对齐模式 1、PSC=0、ARR=4199、时钟不分频、重复计数器=1（保证每个 PWM 周期只产生一次更新事件）、ARR 预装载使能'),
     (327, 328, '时钟源设为内部'),
     (330, 338, '三个通道都配成 PWM1 模式，初始比较值 PWM_CENTER = 2099（即 50%）'),
     (342, 344, 'TRGO 设为 update 事件，供将来用硬件触发 ADC（当前是软件触发）'),
     (346, 349, '清更新标志、开更新中断、NVIC 优先级 4（比串口的 6 高）、使能')])

func_block(doc, 'Board/focapp.c', 'tim3_encoder_init', 355, 392,
    '配置 TIM3 为编码器接口模式（四倍频），读 MT6701 的 A/B 正交信号。',
    'static void tim3_encoder_init(void)',
    '[手写]；需要自己写：是',
    [(361, 362, '开 TIM3 和 GPIOC 时钟'),
     (364, 369, 'PC6/PC7 配复用推挽 + 上拉（MT6701 可能是开漏输出，必须上拉）、AF2'),
     (371, 376, '向上计数、ARR=65535（满量程，靠软件做差处理回绕）、ARR 不预装载'),
     (378, 387, '编码器模式 TI12（两通道都计数，即四倍频）；两通道都不过滤极性、直接输入、不分频、输入滤波 15 级'),
     (389, 391, 'TRGO 设为复位，这里没用上')])

func_block(doc, 'Board/focapp.c', 'adc1_init', 410, 438,
    '初始化 ADC1 为“一次转一个通道、软件触发”的模式。'
    '文件里有一大段注释说明为什么不用注入组：这是这块板上唯一实测能读到真实值的配置。',
    'static void adc1_init(void)',
    '[手写]；需要自己写：是',
    [(414, 415, '开 ADC1 和 GPIOC 时钟'),
     (417, 420, 'PC0/PC1/PC2 配模拟输入、无上下拉'),
     (422, 422, 'ADC 预分频设为 PCLK2/4（84 MHz/4 = 21 MHz）'),
     (424, 430, '清 CR1/CR2，采样时间设为 15 周期（约 1.3 µs），规则序列首位指向通道 10'),
     (432, 433, '开 ADC，空等约 30000 次循环让模拟部分稳定'),
     (434, 435, '启动校准，并等校准完成（带超时保护）'),
     (436, 437, '再次使能 ADC（校准后需要重新 ADON）')])

h2(doc, '4.4  电流采样')
func_block(doc, 'Board/focapp.c', 'adc_read_ch', 440, 453,
    '软件触发一次单通道转换并轮询等待结果。返回 12 位原始计数。',
    'static uint16_t adc_read_ch(uint32_t ch)',
    '[手写]；需要自己写：是',
    [(444, 445, '写要转换的通道号到规则序列寄存器，然后软件启动'),
     (447, 451, '轮询 EOC（转换结束）标志，最多等 30 万次；读到就返回 12 位结果（DR 的低 12 位）'),
     (452, 452, '超时返回 0xFFFF——调用者把它当作“本通道无效”的信号')])

func_block(doc, 'Board/focapp.c', 'wait_low_side_window', 461, 474,
    '等 TIM1 计数器进入低边导通窗口再返回。'
    '这是“低侧采样”这个硬件特性在软件上的对应动作。',
    'static void wait_low_side_window(void)',
    '[手写]；需要自己写：是',
    [(463, 463, 'guard 计数器，防止 PWM 没跑起来时死等在这里'),
     (466, 468, '先等计数器退到 ARR/4 以下——确保后面的等待一定是从窗口“之前”开始的，而不是在窗口内直接返回'),
     (471, 473, '再等计数器爬到 5×ARR/8。中心对齐模式下计数器接近峰值时输出为低，正是低边 MOSFET 导通、采样电阻有电流的窗口')])
add_body(doc, '函数头注释解释得很清楚：DRV8316 用的是低侧采样电阻，相电流只有在低边 MOSFET 导通时才看得见。'
              '所以采样点必须落在计数器峰值附近。')

func_block(doc, 'Board/focapp.c', 'adc1_read_injected', 476, 495,
    '在低边窗口内采三路电流，同时用 PB0 输出一个脉冲标记，'
    '供逻辑分析仪验证采样时刻。',
    'static int adc1_read_injected(uint16_t out[3])',
    '[手写]；需要自己写：是',
    [(478, 478, '先等到低边导通窗口'),
     (483, 483, 'PB0 拉高——标记从这里开始'),
     (485, 487, '依次采通道 10/11/12（对应 CS1/CS2/CS3）'),
     (489, 489, 'PB0 拉低——标记结束。整个脉冲的宽度就是三次采样的总耗时'),
     (491, 493, '任一通道超时则返回 −1，调用者会跳过本次的电流更新')])

func_block(doc, 'Board/focapp.c', 'cs_calibrate', 499, 521,
    '上电零点校准：连续采 64 次求平均，得到三路采样通道的零电流计数。',
    'static int cs_calibrate(void)',
    '[手写]；需要自己写：是',
    [(501, 504, '三个累加器、循环变量、异常计数、临时原始值'),
     (506, 513, '采 CS_CAL_SAMPLES（64）次，累加。任何一次采样失败就立刻返回 −1'),
     (514, 519, '求平均写入 s_zero；同时检查是否落在 1500~2600 的合理区间，超出就记一次异常'),
     (520, 520, '返回异常通道数，0 表示三路都正常')])
add_body(doc, '合理区间 1500~2600 的依据：零电流时采样输出约 1.66 V，'
              '对应计数 1.66/3.3×4095 ≈ 2060，留出 ±25% 的容差。'
              '如果 12 V 没上电，DRV8316 没有 AVDD，采样输出接近 0 V，计数会远小于 1500，'
              '校准就会失败——这正是重试机制要处理的情况。')

func_block(doc, 'Board/focapp.c', 'cs_raw_to_amp', 523, 527,
    '把 ADC 原始计数换算成安培。',
    'static float cs_raw_to_amp(uint16_t raw, int ch)',
    '[手写]；需要自己写：是',
    [(525, 526, '先减本通道零点得到有符号差值，再乘 (Vref/4095) 变成电压，最后除以增益 (0.15 V/A) 变成电流')])

h2(doc, '4.5  反馈与输出')
func_block(doc, 'Board/focapp.c', 'encoder_update', 532, 549,
    '读 TIM3 计数、算角度增量和速度。1 kHz 调用一次。',
    'static void encoder_update(float dt)',
    '[手写]；需要自己写：是',
    [(534, 535, '读当前计数；与上次做差。用 int16_t 强转是为了让 16 位定时器的回绕自动变成正确的有符号增量'),
     (538, 539, '记录本次计数，累加到总计数（可跨多圈）'),
     (541, 542, '增量 × 每计数角度 × 方向符号 = 机械角增量，累加到 s_mech_angle'),
     (545, 548, '速度 = 角增量 / dt，再做一阶低通（系数 0.12）滤掉量化噪声。dt 是精确的 1 ms，因为来自中断计数')])

func_block(doc, 'Board/focapp.c', 'apply_duty', 554, 571,
    '把三个 0~1 的占空比写进 TIM1 的三个比较寄存器。',
    'static inline void apply_duty(float du, float dv, float dw)',
    '[手写]；需要自己写：是',
    [(556, 558, '占空比 × ARR 转成比较值'),
     (560, 562, '钳位到 ARR，防止浮点误差导致越界'),
     (564, 566, '存到 s_ccr 数组——20 kHz 中断会从这里取值更新'),
     (568, 570, '同时直接写一次比较寄存器，让本周期立刻生效')])
add_body(doc, '为什么既存 s_ccr 又直接写？因为控制步在 1 kHz 主循环里跑，'
              '而比较寄存器必须在每个 20 kHz 周期被刷新。'
              's_ccr 是两块代码之间的交接点。')

func_block(doc, 'Board/focapp.c', 'output_zero', 573, 576,
    '输出三相 50% 占空比，即平均相电压为零（电机不产生力矩）。',
    'static void output_zero(void)',
    '[手写]；需要自己写：是',
    [(575, 575, '三相都设 0.5。没有电流流过，电机自由状态')])

h2(doc, '4.6  实时控制')
func_block(doc, 'Board/focapp.c', 'TIM1_UP_TIM10_IRQHandler', 584, 612,
    'TIM1 更新中断，20 kHz。只做三件事：镜像编码器电平、把占空比推到比较寄存器、'
    '每 20 次置 1 kHz 标志。刻意保持极短。',
    'void TIM1_UP_TIM10_IRQHandler(void)',
    '[手写]；需要自己写；是',
    [(587, 594, '把 PC6/PC7 的编码器电平复制到 PB1/PB12。用 BSRR 一次写两个引脚，比两次 HAL_GPIO_WritePin 快得多'),
     (595, 597, '更新标志没置位就立刻返回——SPI/其他源共享这个向量时避免误处理'),
     (598, 599, '清标志、中断计数加一'),
     (601, 607, '把 s_ccr 推到三个比较寄存器。这是 20 kHz 唯一真正“输出”的动作'),
     (609, 611, '每 20 次中断置一次 s_tick_1khz，通知主循环该跑 1 kHz 那一步了')])
add_body(doc, '注释明确写了为什么不在这里做 ADC 和算法：'
              '实测在 20 kHz 中断里采 ADC 不可靠，而且会超过 50 µs 的时间预算。'
              '所以算法放在 1 kHz 主循环步里，20 kHz 中断只负责“把上次算好的占空比按时打出去”。')

func_block(doc, 'Board/focapp.c', 'foc_step_1khz', 617, 711,
    '控制主步，1 kHz：采样电流 → Clarke/Park → 按状态决定电压 → 反 Park → SVPWM → 写占空比。'
    '这是整个固件最核心的函数。',
    'static void foc_step_1khz(float dt)',
    '[手写]；需要自己写：是',
    [(619, 623, '局部变量：原始采样、αβ、dq、sin/cos、占空比'),
     (625, 626, '采样三路电流；失败则沿用上一次的值（不更新）'),
     (628, 636, '两相重构模式（当前生效）：只信 B、C 两路，用基尔霍夫 Ia = −(Ib+Ic) 反推 A 相。注释说明 CS1 在这块板上读数一直接近零点，不可信'),
     (637, 641, '三相模式（USE_TWO_SHUNT=0 时）：三路都直接换算'),
     (644, 644, '机械角 × 极对数 − 对齐偏置 = 电角度，再归一化到 [0,2π)'),
     (646, 650, 'Clarke 得到 αβ；算一次 sincos；Park 得到 Id/Iq 并保存供遥测和控制器使用'),
     (652, 652, '按状态机分派——这是六种运行模式在控制路径上的分岔点'),
     (654, 663, 'ALIGN：强制把电角度设为 0、只给 Vd（q 轴给 0），转子被拉到 d 轴对齐位置。计满 1 s 后记录此时的机械角，并算出电角度偏置 s_elec_offset，然后回到 IDLE'),
     (666, 683, 'OPENLOOP：不用编码器。自己造一个电角度 s_theta_ol，频率从 0.5 Hz 线性斜坡到 3 Hz（约 1 s），Vq 固定给 5 V。这是验证功率级和相序的最基本测试'),
     (685, 691, 'TORQUE / VELOCITY / POSITION：三种闭环模式统一走电流环，取出 vd/vq'),
     (693, 698, 'IDLE / FAULT：电压给零'),
     (702, 706, '重新算一次 sincos——这一行是修复一个真实 bug 留下的。注释说明：上面的状态机可能改过 s_theta_e（开环模式自己驱动角度），如果沿用函数开头算的旧角度，SVPWM 会完全冻结'),
     (708, 710, '反 Park 变回 αβ，SVPWM 算占空比，写进比较寄存器')])

h2(doc, '4.7  状态切换')
for name, a, b, role, proto, blocks in [
    ('enter_idle', 716, 722, '回到停止状态：输出 50%、清积分。', 'static void enter_idle(void)',
     [(718, 721, '置 IDLE；输出三相 50%；清四个 PI 的积分；打印状态')]),
    ('enter_align', 724, 730, '进入对齐状态：准备用 Vd=1.0 V 把转子拉到已知位置。', 'static void enter_align(void)',
     [(726, 729, '清对齐计数；设对齐电压 1.0 V；置 ALIGN；打印（用 %d 打毫伏，避免浮点 printf）')]),
    ('enter_openloop', 732, 739, '进入开环：复位开环角度和计数器。', 'static void enter_openloop(void)',
     [(734, 738, '清计数器；开环角度归零；置 OPENLOOP；打印起始/目标频率和电压')]),
    ('enter_torque', 741, 748, '进入力矩模式：把电流限幅提到正常运行值，写入 Iq 目标。', 'static void enter_torque(float iq)',
     [(743, 744, '限幅切到 LIMIT_I_RUN（0.5 A），目标电流钳位后写入'),
      (745, 747, '切控制模式、置状态、打印目标电流（毫安）')]),
    ('enter_velocity', 750, 760, '进入速度模式：设置限幅并写入速度目标。', 'static void enter_velocity(float vel)',
     [(752, 754, '电流限幅切到运行值，速度限幅设为 300 rad/s，目标速度钳位后写入'),
      (755, 759, '切模式、置状态、打印目标速度（手工拆整数和小数两位）')]),
    ('enter_position', 762, 770, '进入位置模式：写入绝对位置目标。', 'static void enter_position(float pos)',
     [(764, 766, '电流和速度限幅切到运行值，写位置目标'),
      (767, 769, '切模式、置状态、打印目标位置（毫弧度）')]),
]:
    func_block(doc, 'Board/focapp.c', name, a, b, role, proto, '[手写]；需要自己写：是', blocks)

add_body(doc, '六个 enter_* 函数有一个共同点：切换模式时都会调用 foc_ctrl_set_mode，'
              '而这个函数会清积分、清电压输出。这样从速度模式直接跳到位置模式时，'
              '不会带着旧的积分值突然发力。')

h2(doc, '4.8  串口命令解析')
func_block(doc, 'Board/focapp.c', 'handle_command', 778, 869,
    '串口命令解析：是一个 switch 分派器。'
    '每条命令一个字符 + 可选数字参数。',
    'static void handle_command(const char *cmd)',
    '[手写]；需要自己写：是',
    [(781, 791, '故障互锁：如果状态是 FAULT，只放行 H/Q/S 三个只读或停止命令，其余一律拒绝并提示检查 12 V。'
                '这条逻辑防止在电流反馈失效的情况下强行闭环把电机烧了'),
     (792, 793, '取首字符做分派键；用 atof 取出后面的数值'),
     (795, 801, '六个单字符命令：A 对齐、O 开环、S 停止、T 力矩、V 速度、P 绝对位置'),
     (802, 816, 'R 命令：相对位置，单位“圈”。先钳位到 ±50 圈，再把“当前角度 + N×2π”作为绝对目标传进去。'
                '注释说明这是为了省掉“读遥测、手动换算、再发绝对角度”的麻烦'),
     (817, 831, 'G 命令：用千分之一单位设置位置环 kp/ki，例如 G3000,400 → kp=3.0、ki=0.4'),
     (832, 845, 'K 命令：同样的格式设置速度环 kp/ki'),
     (846, 856, 'F 命令：设置遥测周期，钳位到 10~2000 ms。调阶跃响应时很有用'),
     (857, 861, 'Q 命令：打印四个 PI 参数的千分之一值'),
     (862, 864, 'H 命令：打印命令列表'),
     (865, 867, '未知字符：报错并回显该字符')])

func_block(doc, 'Board/focapp.c', 'poll_uart', 871, 886,
    '把环形缓冲里的字节逐条拼成命令行并交给 handle_command。',
    'static void poll_uart(void)',
    '[手写]；需要自己写：是',
    [(875, 885, '循环取字节：遇到回车或换行且缓冲非空就结束一条命令、补字符串结束符、解析、长度清零；'
                '否则累积到 32 字节的命令缓冲（超长直接丢弃多余字符）')])

h2(doc, '4.9  公开入口')
func_block(doc, 'Board/focapp.c', 'FocApp_Init', 890, 979,
    '应用初始化：按依赖顺序初始化所有外设，启动 PWM 和编码器，然后做上电零点校准（带重试），'
    '最后打印就绪信息。',
    'void FocApp_Init(void)',
    '[手写]；需要自己写：是',
    [(892, 893, '校准结果、循环变量'),
     (895, 898, 'EN、采样标记、编码器镜像、串口——先初始化串口，后面才能打印'),
     (900, 903, '打印启动横幅'),
     (905, 908, 'TIM1 PWM、TIM3 编码器、ADC1、控制器初始化'),
     (910, 914, '先把占空比设成 50%，再启动三路 PWM 和主输出使能（MOE）。顺序很重要：先定值再开放输出，避免上电瞬间打出一个窄脉冲'),
     (916, 916, '启动编码器接口'),
     (918, 921, '打印外设配置信息'),
     (923, 923, '延时 200 ms，等驱动板稳定'),
     (932, 960, '上电零点校准，最多重试 12 次、每次间隔 500 ms。注释解释原因：驱动板可能比 MCU 后上电（先插 USB 再上 12 V），没 12 V 时 DRV8316 没有 AVDD，采样输出接近 0 V，校准必然失败。与其第一次失败就锁死 FAULT，不如等 12 V 上来后自动恢复'),
     (947, 951, '12 次都失败才真的置 FAULT 并返回'),
     (953, 959, '如果重试过，打印恢复信息；然后打印三路零点的实测值'),
     (962, 967, '编码器与状态的初值设置'),
     (969, 978, '打印就绪信息和命令提示')])

func_block(doc, 'Board/focapp.c', 'FocApp_Loop', 981, 1048,
    '主循环：每圈都处理串口；1 kHz 标志置位时跑一步控制；'
    '到遥测周期时打一行数据。被 main.c 的 while(1) 无限调用。',
    'void FocApp_Loop(void)',
    '[手写]；需要自己写：是',
    [(987, 987, '先处理串口命令，保证响应及时'),
     (990, 994, '只有 20 kHz 中断置了 1 kHz 标志才往下走——这样控制步严格由 PWM 载波驱动，不受主循环快慢影响'),
     (1000, 1006, '用中断计数的差值算真实 dt，而不是假设固定 1 ms。注释说明：载波标志可能比标称分频跑得快，用实测间隔能让电角度和所有积分器都正确。dt 异常时回退到默认值'),
     (1008, 1008, '更新编码器（角度、速度）'),
     (1010, 1010, '跑一步控制（采样 → 变换 → 环 → SVPWM → 占空比）'),
     (1013, 1017, '把刚才算出的反馈量写进控制器结构体，供外环使用'),
     (1019, 1022, '只有三种闭环模式才跑外环。ALIGN/OPENLOOP/IDLE 不需要'),
     (1026, 1030, '遥测时基：把中断计数除以 20 得到毫秒数——同样不依赖 HAL_GetTick。没到周期就直接返回'),
     (1038, 1043, '输出一行紧凑遥测：力矩、电角度、位置、状态、三相电流')])

doc.add_page_break()
print('第 4 章完成')

# ============ 第 5 章 Core ============
h1(doc, '第 5 章  CubeMX 生成部分（Core/）')
add_body(doc, '这一章的文件都是 CubeMX/Keil 生成的，本工程只做了两处改动（都在 main.c）。'
              '读的时候重点看“调用了什么”，不用逐行啃 HAL 的样板代码。')

h2(doc, '5.1  Core/Src/main.c（生成框架+手写）')
add_table(doc, [
    ['行范围', '函数', '作用', '来源'],
    ['L72–L123', 'main', '入口：HAL_Init → 时钟 → GPIO → FocApp_Init → while(1) 调 FocApp_Loop', '[生成框架+手写]'],
    ['L129–L168', 'SystemClock_Config', 'HSE 8 MHz × PLL(N=168, M=4, P=2) → 168 MHz', '[自动生成]'],
    ['L182–L194', 'HAL_TIM_PeriodElapsedCallback', 'HAL 时基回调（本工程用 TIM 做时基）', '[自动生成]'],
    ['L200–L209', 'Error_Handler', '关中断死循环', '[自动生成]'],
], [2.4, 6.4, 8.6, 2.6])

h3(doc, 'main() 里被改动的两处')
add_table(doc, [
    ['行', '内容', '说明'],
    ['L76', '*(volatile unsigned int*)0x20010000u = 0xA5A5A5A5u;', '调试标记：在 RAM 固定地址写一个魔数，用调试器看它就知道 main 有没有进来'],
    ['L98–L99', '注释掉 USART1/I2C1/TIM3-PWM/TIM2，改为调 FocApp_Init()', 'CubeMX 生成的初始化在这里被跳过，因为本工程真正用的是 USART2、TIM1、TIM3 编码器、ADC1，全部在 focapp.c 里自己配'],
], [1.6, 8.4, 8.8])

h2(doc, '5.2  Core/Src/tim.c / usart.c / stm32f4xx_it.c')
add_table(doc, [
    ['文件', '函数', '说明'],
    ['tim.c', 'MX_TIM2_Init / MX_TIM3_Init / HAL_TIM_Base_MspInit / HAL_TIM_MspPostInit / HAL_TIM_Base_MspDeInit', 'CubeMX 生成的 TIM2/TIM3 初始化。本工程未在主流程中使用（TIM3 由 focapp.c 自己配成编码器模式）'],
    ['usart.c', 'MX_USART1_UART_Init / HAL_UART_MspInit / HAL_UART_MspDeInit', 'CubeMX 生成的 USART1 初始化。本工程实际用 USART2（在 focapp.c 里配）'],
    ['stm32f4xx_it.c', 'NMI/HardFault/MemManage/BusFault/UsageFault/DebugMon/TIM2_IRQHandler/TIM4_IRQHandler', '异常入口。默认实现是死循环，调试时打断点用'],
], [2.6, 8.0, 8.0])

h2(doc, '5.3  哪些中断真正在用')
add_table(doc, [
    ['中断向量', '在哪个文件定义', '本工程是否使用'],
    ['TIM1_UP_TIM10_IRQn', 'Board/focapp.c', '是——20 kHz 控制节拍'],
    ['USART2_IRQn', 'Board/focapp.c', '是——串口收发'],
    ['SysTick', 'HAL / startup', '用来做 HAL_Delay，但不参与控制'],
    ['TIM2 / TIM4', 'Core/Src/stm32f4xx_it.c', '否'],
], [5.2, 5.4, 8.0])

doc.add_page_break()

# ============ 第 6 章 协议速查 ============
h1(doc, '第 6 章  串口协议与遥测速查')
add_body(doc, '串口参数：115200 bps，8 数据位，1 停止位，无校验，无流控。'
              '串口助手必须用“文本模式”并勾选“发送新行”（CR 或 LF 都可以，两者都接受）。')

h2(doc, '6.1  命令表')
add_table(doc, [
    ['命令', '参数', '作用', '示例'],
    ['A', '无', '对齐：用 Vd=1.0 V 把转子拉到已知电角度，持续 1 s', 'A'],
    ['O', '无', '开环：不用编码器，频率 0.5→3 Hz 斜坡，Vq=5 V', 'O'],
    ['S', '无', '停止：三相 50%，清积分', 'S'],
    ['T', '安培', '力矩模式，Iq 直接给指令（钳位到 ±0.5 A）', 'T0.1'],
    ['V', 'rad/s', '速度模式（钳位到 ±300 rad/s）', 'V10'],
    ['P', '弧度（绝对）', '位置模式，目标是从编码器原点算起的角度', 'P6.283'],
    ['R', '圈数（相对）', '位置模式，从当前位置再走 N 圈，钳位 ±50', 'R1 / R-0.5'],
    ['G', 'kp,ki（千分之一）', '设置位置环增益', 'G3000,400'],
    ['K', 'kp,ki（千分之一）', '设置速度环增益', 'K800,8000'],
    ['F', '毫秒（10~2000）', '设置遥测周期', 'F10'],
    ['Q', '无', '查询四个 PI 参数', 'Q'],
    ['H', '无', '打印命令列表', 'H'],
], [1.6, 4.0, 8.0, 3.4])

h2(doc, '6.2  遥测格式')
add_body(doc, '默认 250 ms 一行，最长约 70 字符：')
add_code(doc, ['Torque= 200mA Ang= 47 Pos=   1002 State=TORQUE Cur= 104,  -5,  -5mA'], 1)
add_table(doc, [
    ['字段', '含义', '单位'],
    ['Torque', 'Iq 实测值（≈ 力矩）', 'mA'],
    ['Ang', '电角度（转子磁场方向）', '度'],
    ['Pos', '机械位置（从对齐点累计，可跨多圈）', 'mrad'],
    ['State', '状态机当前状态', 'STOP/ALIGN/OPEN/TORQUE/SPEED/POS/FAULT'],
    ['Cur', '三相电流 Ia, Ib, Ic', 'mA'],
], [2.4, 10.0, 4.6])

h2(doc, '6.3  典型操作序列')
add_table(doc, [
    ['目的', '发送顺序'],
    ['第一次上电验证', 'A → O（看电机是否连续转） → S'],
    ['电流环检查', 'A → T0.1 → 读 Torque 是否接近 100 mA → S'],
    ['速度阶跃', 'A → F10 → V10 → 观察上升时间 → S'],
    ['位置阶跃', 'A → F100 → R1 → 观察超调与到位时间 → S'],
    ['调位置环', 'A → G1500,100 → R1 → 对比曲线 → 重复'],
    ['故障恢复', '检查 12 V → 断电重上电（零点校准只在初始化时做）'],
], [4.0, 13.0])

doc.add_page_break()

# ============ 第 7 章 未使用文件 ============
h1(doc, '第 7 章  未使用的旧文件')
add_body(doc, 'Board/ 目录下还有 5 个 .c 文件没有参与编译（不在 Keil 工程的文件列表里），'
              '它们来自项目早期的不同方案。列在这里是为了避免读代码时被误导。')
add_table(doc, [
    ['文件', '行数', '是什么', '为什么没在用'],
    ['as5600.c/.h', '182 / 62', 'AS5600 磁编码器 I2C 驱动', '实际用的是 MT6701（ABZ 输出，走 TIM3 编码器接口），不是 I2C'],
    ['motor.c/.h', '276 / 38', '早期的电机抽象层', '功能已被 foc_ctrl.c + focapp.c 覆盖'],
    ['openloop.c/.h', '528 / 7', '早期独立的开环测试程序', '开环功能已合并进 focapp.c 的 ST_OPENLOOP 状态'],
    ['selftest.c/.h', '362 / 7', '早期外设自检（逐个点灯/读 ADC）', '已被 FocApp_Init 里的打印与零点校准取代'],
    ['selftest2.c/.h', '398 / 7', '第二版自检', '同上'],
], [3.2, 2.0, 5.4, 7.6])
add_body(doc, '如果要精简仓库，这 5 个文件（连同 5 个 .h）可以整组删除，不影响编译。'
              '保留它们的好处是能看到方案的演进过程。')

# ============ 附录 ============
doc.add_page_break()
h1(doc, '附录 A  一句话总结每个函数')
add_body(doc, '按调用链顺序排列，方便快速查阅。')

appendix = [
    ['文件', '函数', '一句话'],
    ['foc_core.c', 'foc_clarke', '三相电流 → αβ（幅值不变形式，C 相冗余）'],
    ['foc_core.c', 'foc_park', 'αβ → dq，内部调 sinf/cosf'],
    ['foc_core.c', 'foc_inv_park', 'dq → αβ，内部调 sinf/cosf'],
    ['foc_core.c', 'foc_svpwm', 'αβ → 三路占空比，min-max 中点注入，不判扇区'],
    ['foc_core.c', 'near', '浮点近似比较（自检专用）'],
    ['foc_core.c', 'foc_core_selftest', '六组数学自检，返回失败数'],
    ['foc_core.c', 'sc_build_table', '生成 257 点正弦表'],
    ['foc_core.c', 'foc_sincos', '查表 + 线性插值算 sin/cos，替代 sinf'],
    ['foc_core.c', 'foc_park_sc', 'Park，sin/cos 由调用者传入'],
    ['foc_core.c', 'foc_inv_park_sc', '反 Park，sin/cos 由调用者传入'],
    ['foc_ctrl.c', 'foc_pi_init', '初始化 PI：增益、限幅、清积分'],
    ['foc_ctrl.c', 'foc_pi_reset', '只清积分'],
    ['foc_ctrl.c', 'foc_pi_step', 'PI 单步，两层抗积分饱和'],
    ['foc_ctrl.c', 'foc_ctrl_init', '初始化四个 PI 与三档限幅'],
    ['foc_ctrl.c', 'foc_ctrl_reset_integrators', '四个 PI 积分一起清'],
    ['foc_ctrl.c', 'foc_ctrl_set_mode', '切模式并清积分、清电压，保留角度'],
    ['foc_ctrl.c', 'foc_ctrl_current_loop', 'Id/Iq 两个 PI + 圆形电压限幅'],
    ['foc_ctrl.c', 'foc_ctrl_outer_loops', '按模式决定 Iq 目标（速度环/位置环）'],
    ['foc_ctrl.c', 'foc_ctrl_torque_estimate', 'T = Kt × Iq'],
    ['focapp.c', 'USART2_IRQHandler', '串口收发环形缓冲各推进一字节'],
    ['focapp.c', 'rx_get', '从接收缓冲取一字节'],
    ['focapp.c', 'uart2_init', 'USART2 115200 8N1 + 接收中断'],
    ['focapp.c', 'state_name', '状态号 → 短 ASCII 标签'],
    ['focapp.c', 'log_printf', '格式化写进发送环形缓冲，非阻塞'],
    ['focapp.c', 'log_f2', '手工两位小数打印（无浮点 printf）'],
    ['focapp.c', 'en_init', 'PC4 推挽输出，拉高使能驱动'],
    ['focapp.c', 'en_off', '拉低 EN 关断'],
    ['focapp.c', 'enc_mirror_init', 'PB1/PB12 作编码器电平镜像'],
    ['focapp.c', 'mark_init', 'PB0 作 ADC 采样标记'],
    ['focapp.c', 'tim1_pwm_init', 'TIM1 中心对齐 20 kHz 三路 PWM + 更新中断'],
    ['focapp.c', 'tim3_encoder_init', 'TIM3 编码器接口四倍频'],
    ['focapp.c', 'adc1_init', 'ADC1 单通道软件触发，15 周期采样'],
    ['focapp.c', 'adc_read_ch', '软件触发一次转换并轮询结果'],
    ['focapp.c', 'wait_low_side_window', '等计数器进入低边导通窗口'],
    ['focapp.c', 'adc1_read_injected', '窗口内采三路，PB0 打标记'],
    ['focapp.c', 'cs_calibrate', '64 次平均求三路零点'],
    ['focapp.c', 'cs_raw_to_amp', '原始计数 → 安培'],
    ['focapp.c', 'encoder_update', '算角度增量与低通速度'],
    ['focapp.c', 'apply_duty', '占空比 → 比较寄存器'],
    ['focapp.c', 'output_zero', '三相 50%'],
    ['focapp.c', 'TIM1_UP_TIM10_IRQHandler', '20 kHz：推占空比 + 每 20 次置 1 kHz 标志'],
    ['focapp.c', 'foc_step_1khz', '控制主步：采样→变换→环→SVPWM→输出'],
    ['focapp.c', 'enter_idle', '进停止态'],
    ['focapp.c', 'enter_align', '进对齐态'],
    ['focapp.c', 'enter_openloop', '进开环态'],
    ['focapp.c', 'enter_torque', '进力矩态'],
    ['focapp.c', 'enter_velocity', '进速度态'],
    ['focapp.c', 'enter_position', '进位置态'],
    ['focapp.c', 'handle_command', '串口命令解析与分派'],
    ['focapp.c', 'poll_uart', '把字节流拼成命令'],
    ['focapp.c', 'FocApp_Init', '全外设初始化 + 零点校准（带重试）'],
    ['focapp.c', 'FocApp_Loop', '主循环：串口 + 1 kHz 控制 + 遥测'],
    ['main.c', 'main', '入口，调 FocApp_Init 后死循环调 FocApp_Loop'],
    ['main.c', 'SystemClock_Config', 'HSE 8 MHz → 168 MHz'],
]
add_table(doc, appendix, [2.8, 6.4, 7.8])

doc.add_paragraph()
add_body(doc, '— 文档结束 —', 10, space_after=0).alignment = WD_ALIGN_PARAGRAPH.CENTER

doc.save(OUT)
print('已保存:', OUT)
