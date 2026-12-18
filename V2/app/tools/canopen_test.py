"""CANopen 从站测试脚本

测试项：
  1. 扫描节点（SDO 读 0x1000 设备类型）
  2. NMT Pre-op -> Op
  3. 读状态字 0x6041
  4. 走 CiA402 状态机：Shutdown -> Switch on -> Enable
  5. 读实际位置 0x6064
  6. 写目标位置 0x607A（CSP 模式）
  7. 发 SYNC，收 TPDO
  8. 小结

用法：
  python canopen_test.py
"""
import sys
import io
import time

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

import can

BUSTYPE = 'pcan'
CHANNEL = 'PCAN_USBBUS1'
BITRATE = 500000
NODE_ID = 1

def hexs(data):
    return ' '.join(f'{b:02X}' for b in data)

def main():
    print('=' * 62)
    print('CANopen 从站测试')
    print('=' * 62)

    try:
        bus = can.interface.Bus(interface=BUSTYPE, channel=CHANNEL, bitrate=BITRATE)
    except Exception as e:
        print(f'[ERR] 打开 PCAN 失败: {e}')
        return 1

    print(f'[OK] 已打开 {CHANNEL} @ {BITRATE}')

    # ---------------- 1. SDO 上传：读设备类型 ----------------
    print('\n--- 1. SDO 读 0x1000 设备类型 ---')
    req = can.Message(
        arbitration_id=0x600 + NODE_ID,
        data=[0x40, 0x00, 0x10, 0x00, 0, 0, 0, 0],
        is_extended_id=False,
    )
    bus.send(req)
    resp = bus.recv(timeout=1.0)
    if resp is None:
        print('[ERR] 无响应 —— 检查 CAN 接线 / 波特率 / 节点 ID')
        bus.shutdown()
        return 1
    print(f'   响应: id=0x{resp.arbitration_id:03X}  {hexs(resp.data)}')
    if resp.data[0] == 0x43:
        dev = int.from_bytes(resp.data[4:8], 'little')
        print(f'   [OK] 设备类型 = 0x{dev:08X}')
    else:
        print(f'   [WARN] 意外响应码 0x{resp.data[0]:02X}')

    # ---------------- 2. SDO 读状态字 ----------------
    print('\n--- 2. SDO 读 0x6041 状态字 ---')
    req.data = [0x40, 0x41, 0x60, 0x00, 0, 0, 0, 0]
    bus.send(req)
    resp = bus.recv(timeout=1.0)
    if resp and (resp.data[0] & 0xE0) == 0x40:
        sw = int.from_bytes(resp.data[4:6], 'little')
        print(f'   [OK] 状态字 = 0x{sw:04X}  (CiA402 state bits: 0x{sw & 0x7F:02X})')
    else:
        print(f'   [WARN] {hexs(resp.data) if resp else "无响应"}')

    # ---------------- 3. NMT Pre-op -> Op ----------------
    print('\n--- 3. NMT 启动 (Pre-op -> Op) ---')
    bus.send(can.Message(arbitration_id=0x000, data=[0x01, NODE_ID], is_extended_id=False))
    time.sleep(0.1)
    print('   [OK] 已发送 NMT Start')

    # ---------------- 4. CiA402 使能序列 ----------------
    print('\n--- 4. CiA402 状态机使能 ---')
    seq = [
        ('Shutdown',    0x0006),
        ('Switch on',   0x0007),
        ('Enable op',   0x000F),
    ]
    for name, cw in seq:
        req.data = [0x2B, 0x40, 0x60, 0x00, cw & 0xFF, (cw >> 8) & 0xFF, 0, 0]
        bus.send(req)
        r = bus.recv(timeout=0.5)
        time.sleep(0.05)

        # 读状态字
        req.data = [0x40, 0x41, 0x60, 0x00, 0, 0, 0, 0]
        bus.send(req)
        r2 = bus.recv(timeout=0.5)
        sw = int.from_bytes(r2.data[4:6], 'little') if (r2 and r2.data[0] == 0x43) else 0
        print(f'   {name:12s} cw=0x{cw:04X} -> sw=0x{sw:04X}  (state 0x{sw & 0x7F:02X})')

    # ---------------- 5. 设置 CSP 模式 ----------------
    print('\n--- 5. 设工作模式 CSP (0x6060 = 8) ---')
    req.data = [0x2F, 0x60, 0x60, 0x00, 0x08, 0, 0, 0]
    bus.send(req)
    r = bus.recv(timeout=0.5)
    print(f'   {"[OK] 写入成功" if (r and r.data[0] == 0x60) else "[WARN] " + (hexs(r.data) if r else "无响应")}')

    # ---------------- 6. 读实际位置 ----------------
    print('\n--- 6. 读实际位置 0x6064 ---')
    req.data = [0x40, 0x64, 0x60, 0x00, 0, 0, 0, 0]
    bus.send(req)
    r = bus.recv(timeout=0.5)
    if r and (r.data[0] & 0xE0) == 0x40:
        p = int.from_bytes(r.data[4:8], 'little', signed=True)
        print(f'   [OK] 位置 = {p} 计数 ({p / 2607.0:.3f} rad)')
    else:
        print(f'   [WARN] {hexs(r.data) if r else "无响应"}')

    # ---------------- 7. 写目标位置并观察 TPDO ----------------
    print('\n--- 7. 写目标位置 0x607A = 500 计数，发 SYNC 观察 TPDO ---')
    tgt = 500
    req.data = [0x23, 0x7A, 0x60, 0x00,
                tgt & 0xFF, (tgt >> 8) & 0xFF, (tgt >> 16) & 0xFF, (tgt >> 24) & 0xFF]
    bus.send(req)
    r = bus.recv(timeout=0.5)
    print(f'   写目标: {"✅" if (r and r.data[0] == 0x60) else "⚠️"}')

    # 发 10 次 SYNC，收 TPDO
    print('   发送 SYNC 并接收 TPDO：')
    for i in range(10):
        bus.send(can.Message(arbitration_id=0x080, data=[], is_extended_id=False))
        tp = bus.recv(timeout=0.3)
        if tp and tp.arbitration_id == 0x180 + NODE_ID:
            sw = int.from_bytes(tp.data[0:2], 'little')
            p = int.from_bytes(tp.data[2:4], 'little', signed=True)
            v = int.from_bytes(tp.data[4:6], 'little', signed=True)
            tq = int.from_bytes(tp.data[6:8], 'little', signed=True)
            print(f'      [{i:2d}] TPDO sw=0x{sw:04X} pos={p:6d} vel={v:6d} iq={tq:5d}')
        else:
            print(f'      [{i:2d}] 没有 TPDO')
        time.sleep(0.1)

    # ---------------- 8. 收尾 ----------------
    print('\n--- 8. 回读状态字 ---')
    req.data = [0x40, 0x41, 0x60, 0x00, 0, 0, 0, 0]
    bus.send(req)
    r = bus.recv(timeout=0.5)
    if r and (r.data[0] & 0xE0) == 0x40:
        sw = int.from_bytes(r.data[4:6], 'little')
        print(f'   [OK] 最终状态字 = 0x{sw:04X}')

    bus.send(can.Message(arbitration_id=0x000, data=[0x02, NODE_ID], is_extended_id=False))
    bus.shutdown()
    print('\n' + '=' * 62)
    print('测试完成')
    print('=' * 62)
    return 0


if __name__ == '__main__':
    sys.exit(main())
