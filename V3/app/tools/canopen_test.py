"""CANopen 从站测试脚本（PCAN-USB）

修复：所有 SDO/PDO 接收都按 COB-ID 过滤（之前心跳 0x701 会被当成 SDO 响应）。

测试项：
  1. SDO 读 0x1000 设备类型
  2. NMT Start (Pre-op -> Op)，看心跳
  3. CiA402 状态机使能：0x06 -> 0x07 -> 0x0F
  4. 设 CSP 模式 0x6060 = 8
  5. 读实际位置 0x6064
  6. 写目标位置 0x607A = 500 计数，发 SYNC 收 TPDO
  7. 回读状态字
"""
import io
import sys
import time

import can

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

BUSTYPE = 'pcan'
CHANNEL = 'PCAN_USBBUS1'
BITRATE = 500000
NODE_ID = 1


def hexs(d):
    return ' '.join('%02X' % b for b in d)


class CoBus:
    def __init__(self):
        self.bus = can.Bus(interface=BUSTYPE, channel=CHANNEL, bitrate=BITRATE)

    def send(self, arb, data):
        self.bus.send(can.Message(arbitration_id=arb, data=data, is_extended_id=False))

    def wait(self, arb, timeout=0.5):
        t0 = time.time()
        while time.time() - t0 < timeout:
            m = self.bus.recv(timeout=0.05)
            if m is not None and m.arbitration_id == arb:
                return m
        return None

    def close(self):
        self.bus.shutdown()


def sdo_read(co, idx, sub=0):
    co.send(0x600 + NODE_ID, [0x40, idx & 0xFF, idx >> 8, sub, 0, 0, 0, 0])
    r = co.wait(0x580 + NODE_ID, 0.6)
    if r is None:
        return None, '无响应'
    cmd = r.data[0]
    if (cmd & 0xE0) == 0x80:
        return None, 'ABORT %s' % hexs(r.data)
    n = 4 - ((cmd >> 2) & 0x03)     # 1..4 字节
    if n == 4:
        v = int.from_bytes(r.data[4:8], 'little')
    elif n == 2:
        v = int.from_bytes(r.data[4:6], 'little')
    elif n == 1:
        v = r.data[4]
    else:
        v = 0
    return v, hexs(r.data)


def sdo_write(co, idx, sub, val, n):
    cmd = {1: 0x2F, 2: 0x2B, 4: 0x23}[n]
    data = [cmd, idx & 0xFF, idx >> 8, sub,
            val & 0xFF, (val >> 8) & 0xFF, (val >> 16) & 0xFF, (val >> 24) & 0xFF]
    co.send(0x600 + NODE_ID, data)
    r = co.wait(0x580 + NODE_ID, 0.6)
    if r is None:
        return False, '无响应'
    if (r.data[0] & 0xE0) == 0x80:
        return False, 'ABORT %s' % hexs(r.data)
    return True, hexs(r.data)


def main():
    print('=' * 62)
    print('CANopen 从站测试')
    print('=' * 62)

    try:
        co = CoBus()
    except Exception as e:
        print('[ERR] 打开 PCAN 失败: %s' % e)
        return 1

    print('[OK] 已打开 %s @ %d' % (CHANNEL, BITRATE))

    # 1. 设备类型
    print('\n--- 1. SDO 读 0x1000 设备类型 ---')
    v, raw = sdo_read(co, 0x1000)
    if v is not None:
        print('   [OK] 设备类型 = 0x%08X   (%s)' % (v, raw))
    else:
        print('   [FAIL] %s' % raw)

    # 2. NMT Start
    print('\n--- 2. NMT Start (Pre-op -> Op) ---')
    co.send(0x000, [0x01, NODE_ID])
    time.sleep(0.2)
    hb = co.wait(0x700 + NODE_ID, 1.5)
    if hb:
        print('   [OK] 心跳 0x%03X 状态=0x%02X' % (hb.arbitration_id, hb.data[0]))
    else:
        print('   [WARN] 没收到心跳')

    # 3. CiA402 使能
    print('\n--- 3. CiA402 状态机使能 ---')
    for name, cw in (('Shutdown', 0x0006), ('Switch on', 0x0007), ('Enable op', 0x000F)):
        okw, _ = sdo_write(co, 0x6040, 0, cw, 2)
        time.sleep(0.05)
        sw, _ = sdo_read(co, 0x6041)
        if sw is None:
            print('   %-10s cw=0x%04X  [FAIL] 读状态字失败' % (name, cw))
        else:
            print('   %-10s cw=0x%04X  ->  sw=0x%04X  (state 0x%02X)' %
                  (name, cw, sw, sw & 0x7F))

    # 4. CSP 模式
    print('\n--- 4. 设工作模式 CSP (0x6060 = 8) ---')
    okw, raw = sdo_write(co, 0x6060, 0, 8, 1)
    print('   %s  (%s)' % ('[OK] 写入成功' if okw else '[FAIL]', raw))

    # 5. 实际位置
    print('\n--- 5. 读实际位置 0x6064 ---')
    p, raw = sdo_read(co, 0x6064)
    if p is not None:
        if p & 0x80000000:
            p -= 0x100000000
        print('   [OK] 位置 = %d 计数 (%.3f rad)' % (p, p / 2607.0))
    else:
        print('   [FAIL] %s' % raw)

    # 6. 写目标位置 + SYNC + TPDO
    print('\n--- 6. 写目标位置 0x607A = 500 计数，发 SYNC 收 TPDO ---')
    okw, raw = sdo_write(co, 0x607A, 0, 500, 4)
    print('   写目标: %s' % ('OK' if okw else 'FAIL ' + raw))

    print('   SYNC -> TPDO:')
    got = 0
    for i in range(12):
        co.send(0x080, [])
        tp = co.wait(0x180 + NODE_ID, 0.3)
        if tp:
            sw = int.from_bytes(tp.data[0:2], 'little')
            pp = int.from_bytes(tp.data[2:4], 'little', signed=True)
            vv = int.from_bytes(tp.data[4:6], 'little', signed=True)
            tq = int.from_bytes(tp.data[6:8], 'little', signed=True)
            print('      [%2d] TPDO sw=0x%04X pos=%6d vel=%6d iq=%5d' % (i, sw, pp, vv, tq))
            got += 1
        else:
            print('      [%2d] 没有 TPDO' % i)
        time.sleep(0.1)

    # 7. 回读
    print('\n--- 7. 回读状态字 / 实际位置 ---')
    sw, raw = sdo_read(co, 0x6041)
    print('   状态字: %s' % ('0x%04X' % sw if sw is not None else raw))
    p, raw = sdo_read(co, 0x6064)
    if p is not None:
        if p & 0x80000000:
            p -= 0x100000000
        print('   位置: %d 计数 (%.3f rad)' % (p, p / 2607.0))

    # 停掉（NMT Pre-Op），不要让驱动器一直使能
    sdo_write(co, 0x6040, 0, 0x0006, 2)
    co.send(0x000, [0x80, NODE_ID])
    time.sleep(0.1)
    co.close()

    print('\n' + '=' * 62)
    print('测试完成  收到 TPDO %d 帧' % got)
    print('=' * 62)
    return 0


if __name__ == '__main__':
    sys.exit(main())