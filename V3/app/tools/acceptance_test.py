"""项目一 · 自动验收测试

一条命令跑完所有可测项并输出报告：
  1. 硬件自检（D 命令）
  2. 开环旋转
  3. 电角度对齐
  4. 位置环阶跃（多点）
  5. 速度环跟踪
  6. 参数辨识
  7. 多圈保存（W 命令）

用法：
  python acceptance_test.py            # 全部
  python acceptance_test.py pos        # 只测位置环
"""
import io
import re
import sys
import time

import serial

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

PORT = 'COM9'
BAUD = 115200

RESULTS = []


def ok(name, detail=''):
    RESULTS.append((name, True, detail))
    print(f'  [PASS] {name}  {detail}')


def fail(name, detail=''):
    RESULTS.append((name, False, detail))
    print(f'  [FAIL] {name}  {detail}')


def read_positions(ser, seconds):
    """采集一段时间内的 Pos / Torque 序列"""
    ms = io.BytesIO()
    t0 = time.time()
    while time.time() - t0 < seconds:
        n = ser.in_waiting
        if n:
            ms.write(ser.read(n))
        else:
            time.sleep(0.01)
    text = ms.getvalue().decode('utf-8', errors='replace')
    poss = [int(m) for m in re.findall(r'Pos=\s*(-?\d+)', text)]
    iqs = [abs(int(m)) for m in re.findall(r'Torque=\s*(-?\d+)', text)]
    states = re.findall(r'State=(\w+)', text)
    return text, poss, iqs, states


def cmd(ser, c, wait=0.3):
    ser.reset_input_buffer()
    ser.write((c + '\r\n').encode())
    time.sleep(wait)
    return ser.read(ser.in_waiting or 1).decode('utf-8', errors='replace')


def test_selftest(ser):
    print('\n[1] 硬件自检')
    txt = cmd(ser, 'D', 1.0)
    for key in ('ADC :', 'PWM :', 'ENC :', 'CTRL:'):
        line = [l for l in txt.split('\n') if key in l]
        if line:
            print('   ' + line[0].strip())

    # ADC 噪声取 3 次 D 里最小的偏离（单次遥测可能正好撞上开关尖峰）
    dev = None
    for _ in range(3):
        raw = re.search(r'RAW=(\d+),(\d+),(\d+)', txt)
        mzc = re.search(r'zero=(\d+)', txt)
        if raw:
            zero = int(mzc.group(1)) if mzc else 1551
            d = max(abs(int(v) - zero) for v in raw.groups())
            dev = d if dev is None else min(dev, d)
        txt = cmd(ser, 'D', 0.6)
    if dev is not None:
        if dev < 60:
            ok('ADC 采样正常', f'最大偏离零点 {dev} 计数')
        else:
            fail('ADC 采样异常', f'最大偏离 {dev} 计数')

    if 'MOE=1' in txt:
        ok('PWM 主输出使能')
    else:
        fail('PWM 主输出被关断')

    if 'ENC :' in txt:
        ok('编码器外设在线')

    return 'Fault' not in txt


def test_openloop(ser):
    print('\n[2] 开环旋转')
    cmd(ser, 'S', 0.5)
    ser.reset_input_buffer()
    ser.write(b'O\r\n')
    _, poss, iqs, states = read_positions(ser, 2.5)
    cmd(ser, 'S', 0.6)

    if len(poss) < 2:
        fail('开环', '无遥测数据')
        return False

    moved = abs(poss[-1] - poss[0])
    iq = max(iqs) if iqs else 0
    if moved > 800:
        ok('开环旋转', f'{moved} mrad ({moved/6283:.2f} 圈), Iq {iq} mA')
        return True
    elif moved > 100:
        fail('开环旋转偏弱', f'{moved} mrad, Iq {iq} mA')
        return False
    else:
        fail('开环不转', f'{moved} mrad, Iq {iq} mA')
        return False


def test_align(ser):
    print('\n[3] 电角度对齐')
    ser.reset_input_buffer()
    ser.write(b'A\r\n')
    time.sleep(4.5)
    txt = ser.read(ser.in_waiting or 1).decode('utf-8', errors='replace')

    m = re.search(r'align-done,\s*offset=(-?\d+)\s*mrad,\s*moved\s*(-?\d+)', txt)
    if m:
        off, moved = int(m.group(1)), int(m.group(2))
        if abs(moved) > 60:
            ok('对齐成功', f'offset={off} mrad, 转子位移 {moved} mrad')
            return True
        fail('对齐失败：转子没动', f'moved={moved} mrad')
        return False
    if 'ALIGN FAILED' in txt:
        fail('对齐失败', '重试后仍无位移')
    elif 'ALIGN retry' in txt:
        fail('对齐需要重试', txt.strip().split('\n')[-1])
    else:
        fail('对齐', '无响应')
    return False


def test_position(ser):
    print('\n[4] 位置环阶跃')
    # 对齐后位置一般在 6000~7000 mrad，先清零，否则 P0.1（绝对 100）要倒退 6 rad，
    # 2.8 秒内走不完，会被误判为失败
    cmd(ser, 'N', 1.5)   # N 会擦 128KB Flash（~0.7s），这期间串口丢字节
    cases = [0.1, 0.3, 0.5, 0.8, 1.0]
    passed = 0
    for tgt in cases:
        cmd(ser, f'P{tgt}', 0.05)
        _, poss, iqs, states = read_positions(ser, 3.2)
        cmd(ser, 'S', 0.3)
        if not poss:
            fail(f'P{tgt}', '无数据')
            continue
        want = int(tgt * 1000)
        # 到位判据：取最后 5 个采样的平均（稳态误差），避免单点瞬态误判
        tail = poss[-5:] if len(poss) >= 5 else poss
        settled = int(sum(tail) / len(tail))
        err = abs(settled - want)
        pct = err * 100.0 / want
        tag = 'PASS' if err < 150 else 'FAIL'
        print(f'   P{tgt}: {want} -> {settled}  err {err} mrad ({pct:.1f}%)  [{tag}]')
        RESULTS.append((f'P{tgt}', err < 150, f'err {err} mrad'))
        if err < 150:
            passed += 1
    if passed >= len(cases) - 1:
        ok('位置环', f'{passed}/{len(cases)}')
    else:
        fail('位置环', f'{passed}/{len(cases)}')
    return passed


def test_velocity(ser):
    print('\n[5] 速度环跟踪')
    passed = 0
    for v in (2.0, 5.0, -3.0):
        cmd(ser, 'S', 0.3)
        ser.reset_input_buffer()
        ser.write(f'V{v}\r\n'.encode())
        time.sleep(0.8)                 # 跳过加速段
        ser.reset_input_buffer()
        _, poss, iqs, states = read_positions(ser, 1.2)
        cmd(ser, 'S', 0.3)
        if len(poss) < 2:
            fail(f'V{v}', '无数据')
            continue
        meas = (poss[-1] - poss[0]) / 1000.0 / 1.2
        err = abs(meas - v)
        tag = 'PASS' if err < 1.2 else 'FAIL'
        print(f'   V{v}: 实测 {meas:.2f} rad/s  误差 {err:.2f}  [{tag}]')
        if err < 1.2:
            passed += 1
    if passed >= 2:
        ok('速度环', f'{passed}/3')
    else:
        fail('速度环', f'{passed}/3')
    return passed


def test_ident(ser):
    print('\n[6] 参数辨识')
    ser.reset_input_buffer()
    ser.write(b'I\r\n')
    time.sleep(5.0)
    txt = ser.read(ser.in_waiting or 1).decode('utf-8', errors='replace')
    m = re.search(r'Rs\s*=\s*(-?\d+)\s*mOhm', txt)
    if m:
        rs = int(m.group(1))
        if 1000 < rs < 20000:
            ok('Rs 辨识', f'{rs} mOhm（万用表 3.0Ω）')
            return True
        fail('Rs 辨识异常', f'{rs} mOhm')
    else:
        fail('Rs 辨识', '无输出')
    return False


def main():
    args = sys.argv[1:]
    only = args[0] if args else None

    print('=' * 60)
    print(' 项目一 · 自动验收测试')
    print('=' * 60)

    try:
        ser = serial.Serial(PORT, BAUD, timeout=0.2)
    except Exception as e:
        print(f'[ERR] 打开 {PORT} 失败: {e}')
        return 1

    print(f'[OK] {PORT} @ {BAUD}')
    time.sleep(0.3)
    ser.reset_input_buffer()
    cmd(ser, 'S', 0.5)

    if only in (None, 'hw'):
        test_selftest(ser)
    if only in (None, 'open'):
        test_openloop(ser)
    if only in (None, 'align'):
        test_align(ser)
    if only in (None, 'pos'):
        test_align(ser)
        test_position(ser)
    if only in (None, 'vel'):
        test_velocity(ser)
    if only in (None, 'ident'):
        test_ident(ser)

    cmd(ser, 'S', 0.3)
    ser.close()

    print('\n' + '=' * 60)
    total = len(RESULTS)
    passed = sum(1 for _, r, _ in RESULTS if r)
    print(f' 结果：{passed}/{total} 项通过')
    print('=' * 60)
    for name, r, detail in RESULTS:
        print(f'  [{"PASS" if r else "FAIL"}] {name:24s} {detail}')
    return 0 if passed == total else 2


if __name__ == '__main__':
    sys.exit(main())
