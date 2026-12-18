# -*- coding: utf-8 -*-
"""FOC-CAN 合并项目的 OTA 握手测试

流程：10 03 -> 22 FF02 -> 27 01 -> 27 02 <key> -> 10 02 -> Bootloader 接管

注意：ISO-TP 单帧格式是 [PCI][UDS 数据...]，解析时必须先剥掉 PCI 字节，本脚本的帧全部 <= 7 字节，不需要多帧重组
"""
import ctypes
import io
import sys
import time

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

PCAN_USBBUS1 = 0x51
PCAN_BAUD_500K = 0x001C
REQ_ID = 0x7E0
RESP_ID = 0x7E8


class TPCANMsg(ctypes.Structure):
    _fields_ = [("ID", ctypes.c_uint32), ("MSGTYPE", ctypes.c_uint8),
                ("LEN", ctypes.c_uint8), ("DATA", ctypes.c_uint8 * 8),
                ("RESERVED", ctypes.c_uint8 * 4)]


class TPCANTimestamp(ctypes.Structure):
    _fields_ = [("millis", ctypes.c_uint32), ("millis_overflow", ctypes.c_uint16),
                ("micros", ctypes.c_uint16)]


dll = ctypes.WinDLL('PCANBasic.dll')
dll.CAN_Initialize.argtypes = [ctypes.c_uint16, ctypes.c_uint16, ctypes.c_uint32,
                               ctypes.c_uint32, ctypes.c_uint32]
dll.CAN_Write.argtypes = [ctypes.c_uint16, ctypes.POINTER(TPCANMsg)]
dll.CAN_Read.argtypes = [ctypes.c_uint16, ctypes.POINTER(TPCANMsg),
                         ctypes.POINTER(TPCANTimestamp)]
dll.CAN_Uninitialize.argtypes = [ctypes.c_uint16]


def teaching_key(seed, uid_fold=0):
    k = (seed ^ uid_fold) & 0xFFFFFFFF
    k ^= 0xA5A5A5A5
    k = ((k << 3) | (k >> 29)) & 0xFFFFFFFF
    k = (~k) & 0xFFFFFFFF
    return (k ^ 0x5A5A5A5A) & 0xFFFFFFFF


def init_bus():
    return dll.CAN_Initialize(PCAN_USBBUS1, PCAN_BAUD_500K, 0, 0, 0) == 0


def send(data):
    m = TPCANMsg()
    m.ID = REQ_ID
    m.MSGTYPE = 0
    m.LEN = len(data)
    for i, b in enumerate(data):
        m.DATA[i] = b
    return dll.CAN_Write(PCAN_USBBUS1, ctypes.byref(m)) == 0


def recv_raw(timeout_ms=800):
    """返回原始 CAN 数据（含 ISO-TP 头）"""
    m = TPCANMsg()
    ts = TPCANTimestamp()
    end = time.time() + timeout_ms / 1000.0
    while time.time() < end:
        if dll.CAN_Read(PCAN_USBBUS1, ctypes.byref(m), ctypes.byref(ts)) == 0:
            if m.ID == RESP_ID:
                return [m.DATA[i] for i in range(m.LEN)]
        time.sleep(0.003)
    return None


def uds(req):
    """发送 UDS 请求，返回**剥掉 PCI 后**的 UDS 响应载荷"""
    # 请求侧：加单帧 PCI
    frame = [len(req)] + req
    send(frame)
    raw = recv_raw()
    if not raw:
        return None
    pci = raw[0]
    if (pci & 0xF0) == 0x00:          # 单帧
        return raw[1:1 + (pci & 0x0F)]
    return raw                         # 多帧暂不处理


def hx(data):
    return ' '.join('%02X' % b for b in data) if data else '(无响应)'


def log(msg):
    print(msg, flush=True)


def main():
    if not init_bus():
        log('  PCAN 初始化失败')
        return 1

    log('=' * 60)
    log(' FOC-CAN OTA 握手测试')
    log('=' * 60)

    # ① 扩展会话
    log('\n① 10 03 进入扩展会话')
    r = uds([0x10, 0x03])
    log('   响应: ' + hx(r))
    if not r or r[0] != 0x50:
        log('   ❌ 失败')
        return 1
    log('   ✅ 成功')

    # ② 读 UID 折叠值
    log('\n② 22 FF02 读取 UID 折叠值')
    r = uds([0x22, 0xFF, 0x02])
    log('   响应: ' + hx(r))
    if not r or r[0] != 0x62 or len(r) < 7:
        log('   ❌ 读不到 UID')
        return 1
    uid_fold = int.from_bytes(bytes(r[3:7]), 'big')
    log('   ✅ uid_fold = 0x%08X' % uid_fold)

    # ③ 请求种子
    log('\n③ 27 01 请求种子')
    r = uds([0x27, 0x01])
    log('   响应: ' + hx(r))
    if not r or r[0] != 0x67 or len(r) < 6:
        log('   ❌ 拿不到种子')
        return 1
    seed = int.from_bytes(bytes(r[2:6]), 'big')
    log('   ✅ seed = 0x%08X' % seed)

    # ④ 计算并发送密钥
    key = teaching_key(seed, uid_fold)
    log('\n④ 27 02 发送密钥')
    log('   key = 0x%08X' % key)
    r = uds([0x27, 0x02] + list(key.to_bytes(4, 'big')))
    log('   响应: ' + hx(r))
    if not r or r[0] != 0x67 or r[1] != 0x02:
        log('   ❌ 解锁失败')
        return 1
    log('   ✅ 解锁成功')

    # ⑤ 交权给 Bootloader
    log('\n⑤ 10 02 进入编程会话 → App 交权给 Bootloader')
    frame = [0x02, 0x10, 0x02]
    send(frame)
    raw = recv_raw(800)
    log('   响应: ' + hx(raw))
    log('   ⚠️ App 即将复位')

    time.sleep(3.0)

    # ⑥ 验证 Bootloader 接管
    log('\n⑥ 验证 Bootloader 是否接管')

    log('   试探 0x34 请求下载（只有 Bootloader 支持）')
    # 0x34: dataFormatId=0x00, addrLenFormatId=0x44, addr=0x08040000, len=0x00010000
    r = uds([0x34, 0x00, 0x44,
             0x08, 0x04, 0x00, 0x00,
             0x00, 0x00, 0x10, 0x00])
    log('   响应: ' + hx(r))

    if r and r[0] == 0x74:
        log('   ✅✅ Bootloader 已接管（0x74 正响应）')
        log('   → OTA 握手链路完全打通')
        ok = True
    elif r and r[0] == 0x7F:
        log('   🟡 否定响应：SID=0x%02X NRC=0x%02X' % (r[1], r[2]))
        log('   → 说明还在 App（App 不实现 0x34）')
        ok = False
    else:
        log('   ⚠️ 无响应')
        ok = False

    dll.CAN_Uninitialize(PCAN_USBBUS1)
    return 0 if ok else 2


if __name__ == '__main__':
    sys.exit(main())
