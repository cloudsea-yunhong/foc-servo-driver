# -*- coding: utf-8 -*-
"""FOC-CAN OTA 刷写工具

流程：
    10 03 -> 22 FF02 -> 27 01 -> 27 02 <key>
    -> 31 01 FF00 <addr4> <len4>        擦除
    -> 34 00 44 <addr4> <len4>          请求下载
    -> 36 <bsc> <data...>               传输（bsc 为 1 字节序号）
    -> 37                               结束传输
    -> 31 01 FF01 <addr4> <len4> <crc4> CRC 校验
    -> 31 01 FF02 <slot>                切换启动区
    -> 11 01                            复位

用法：
    python ota_flash.py <固件.bin> [--area b] [--block 640] [--verbose]
"""
import argparse
import ctypes
import io
import os
import sys
import time

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

PCAN_USBBUS1 = 0x51
PCAN_BAUD_500K = 0x001C
REQ_ID = 0x7E0
RESP_ID = 0x7E8

NRC_TEXT = {
    0x11: '服务不支持', 0x12: '子功能不支持', 0x13: '长度错误',
    0x22: '条件不满足', 0x24: '请求序列错误', 0x31: '请求超范围',
    0x33: '安全访问被拒', 0x35: '密钥无效', 0x36: '尝试次数超限',
    0x72: '编程失败', 0x73: '块序号错误', 0x78: '响应挂起',
}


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

VERBOSE = False


def _tx_frame(data):
    m = TPCANMsg()
    m.ID = REQ_ID
    m.MSGTYPE = 0
    m.LEN = len(data)
    for i, b in enumerate(data):
        m.DATA[i] = b
    dll.CAN_Write(PCAN_USBBUS1, ctypes.byref(m))


def _rx_frame(timeout_ms):
    m = TPCANMsg()
    ts = TPCANTimestamp()
    end = time.time() + timeout_ms / 1000.0
    while time.time() < end:
        if dll.CAN_Read(PCAN_USBBUS1, ctypes.byref(m), ctypes.byref(ts)) == 0:
            if m.ID == RESP_ID:
                return [m.DATA[i] for i in range(m.LEN)]
        time.sleep(0.002)
    return None


def isotp_send(payload):
    """<=7 字节用单帧，否则首帧 + 等流控 + 连续帧"""
    n = len(payload)
    if n <= 7:
        _tx_frame([n] + list(payload))
        if VERBOSE:
            print('      [tx] ' + ' '.join('%02X' % b for b in payload))
        return

    _tx_frame([0x10 | ((n >> 8) & 0x0F), n & 0xFF] + list(payload[:6]))
    if VERBOSE:
        print('      [tx FF] len=%d' % n)

    fc = _rx_frame(2000)
    if not fc or (fc[0] & 0xF0) != 0x30:
        raise RuntimeError('没收到流控帧: %s' % (fc,))
    bs = fc[1]
    stmin = fc[2]
    stmin_s = max(stmin / 1000.0, 0.005)   # 保守地板 5 ms，防止丢继续帧

    pos = 6
    sn = 1
    cnt = 0
    while pos < n:
        chunk = list(payload[pos:pos + 7])
        _tx_frame([0x20 | (sn & 0x0F)] + chunk)
        if VERBOSE:
            print('      [tx CF%X] %d 字节' % (sn & 0x0F, len(chunk)))
        pos += 7
        sn = (sn + 1) & 0x0F
        cnt += 1
        if bs and (cnt % bs) == 0:
            fc2 = _rx_frame(2000)
            if fc2 and (fc2[0] & 0xF0) == 0x30:
                bs = fc2[1]
        else:
            time.sleep(stmin_s)


def isotp_recv(timeout_ms=2500):
    f = _rx_frame(timeout_ms)
    if not f:
        if VERBOSE:
            print('      [rx] TIMEOUT')
        return None

    pci = f[0]

    if (pci & 0xF0) == 0x00:
        r = f[1:1 + (pci & 0x0F)]
        if VERBOSE:
            print('      [rx SF] ' + ' '.join('%02X' % b for b in r))
        return r

    if (pci & 0xF0) == 0x10:
        total = ((pci & 0x0F) << 8) | f[1]
        buf = list(f[2:])
        _tx_frame([0x30, 0x00, 0x00])
        sn = 1
        while len(buf) < total:
            g = _rx_frame(timeout_ms)
            if not g:
                break
            if (g[0] & 0xF0) != 0x20:
                continue
            if (g[0] & 0x0F) != sn:
                continue
            buf.extend(g[1:])
            sn = (sn + 1) & 0x0F
        r = buf[:total]
        if VERBOSE:
            print('      [rx MF] %d 字节' % len(r))
        return r

    return f


def teaching_key(seed, uid_fold=0):
    k = (seed ^ uid_fold) & 0xFFFFFFFF
    k ^= 0xA5A5A5A5
    k = ((k << 3) | (k >> 29)) & 0xFFFFFFFF
    k = (~k) & 0xFFFFFFFF
    return (k ^ 0x5A5A5A5A) & 0xFFFFFFFF


def crc32_stm32(data):
    """STM32F407 硬件 CRC32：poly 0x04C11DB7、init 0xFFFFFFFF、无最终异或、
    以 32 位字为单位且字内字节反序"""
    poly = 0x04C11DB7
    table = []
    for i in range(256):
        c = i << 24
        for _ in range(8):
            c = ((c << 1) ^ poly) & 0xFFFFFFFF if c & 0x80000000 else (c << 1) & 0xFFFFFFFF
        table.append(c)
    crc = 0xFFFFFFFF
    for i in range(0, len(data), 4):
        for byte in data[i:i + 4][::-1]:
            crc = ((crc << 8) & 0xFFFFFFFF) ^ table[((crc >> 24) ^ byte) & 0xFF]
    return crc


def pad_to_word(data):
    rem = len(data) % 4
    return data + bytes([0xFF] * (4 - rem)) if rem else data


def hx(x):
    return ' '.join('%02X' % b for b in x) if x else '(无响应)'


def flush():
    while _rx_frame(60):
        pass


def req(payload, timeout_ms=2500, pending_ms=8000):
    isotp_send(payload)
    r = isotp_recv(timeout_ms)
    for _ in range(8):
        if r and len(r) >= 3 and r[0] == 0x7F and r[2] == 0x78:
            r = isotp_recv(pending_ms)
        else:
            break
    return r


def check(r, sid, what):
    if r is None:
        raise RuntimeError('%s: 无响应' % what)
    if r[0] == 0x7F:
        nrc = r[2] if len(r) > 2 else 0
        raise RuntimeError('%s: 否定响应 NRC=0x%02X (%s)'
                           % (what, nrc, NRC_TEXT.get(nrc, '未知')))
    if r[0] != (sid + 0x40):
        raise RuntimeError('%s: 意外响应 %s' % (what, hx(r)))
    return r


def svc_session(s):
    return check(req([0x10, s]), 0x10, '会话控制')


def svc_read_uid():
    r = check(req([0x22, 0xFF, 0x02]), 0x22, '读 UID')
    return int.from_bytes(bytes(r[3:7]), 'big') if len(r) >= 7 else 0


def svc_unlock():
    svc_session(0x03)
    uid = svc_read_uid()
    r = req([0x27, 0x01])
    check(r, 0x27, '请求种子')
    seed = int.from_bytes(bytes(r[2:6]), 'big')
    k = teaching_key(seed, uid)
    check(req([0x27, 0x02] + list(k.to_bytes(4, 'big'))), 0x27, '发送密钥')
    return seed, uid, k


def svc_erase(addr, size):
    return check(req([0x31, 0x01, 0xFF, 0x00] +
                     list(addr.to_bytes(4, 'big')) +
                     list(size.to_bytes(4, 'big'))), 0x31, '擦除')


def svc_download(addr, size):
    return check(req([0x34, 0x00, 0x44] +
                     list(addr.to_bytes(4, 'big')) +
                     list(size.to_bytes(4, 'big'))), 0x34, '请求下载')


def svc_transfer(bsc, chunk):
    return check(req([0x36, bsc & 0xFF] + list(chunk)), 0x36, '传输数据')


def svc_transfer_exit():
    return check(req([0x37]), 0x37, '结束传输')


def svc_check_crc(addr, size, crc):
    return check(req([0x31, 0x01, 0xFF, 0x01] +
                     list(addr.to_bytes(4, 'big')) +
                     list(size.to_bytes(4, 'big')) +
                     list(crc.to_bytes(4, 'big'))), 0x31, 'CRC 校验')


def svc_switch_area(slot):
    return check(req([0x31, 0x01, 0xFF, 0x02, 0x01 if slot else 0x00]),
                 0x31, '切换启动区')


def main():
    global VERBOSE
    ap = argparse.ArgumentParser()
    ap.add_argument('bin', help='要刷写的 .bin 文件')
    ap.add_argument('--area', default='b', choices=['a', 'b'])
    ap.add_argument('--block', type=int, default=0, help='每块字节数（4 的倍数，<=640）')
    ap.add_argument('--verbose', action='store_true')
    args = ap.parse_args()
    VERBOSE = args.verbose

    if not os.path.exists(args.bin):
        print('  固件不存在: %s' % args.bin)
        return 1
    if dll.CAN_Initialize(PCAN_USBBUS1, PCAN_BAUD_500K, 0, 0, 0) != 0:
        print('  PCAN 初始化失败')
        return 1

    data = pad_to_word(open(args.bin, 'rb').read())
    app_addr = 0x08040000 if args.area == 'b' else 0x08010000
    block = args.block or 640
    if block % 4:
        print('  块大小必须是 4 的倍数')
        return 1
    if block > 640:
        print('  块大小不能超过 640（板端 UDS_BLOCK_LENGTH）')
        return 1

    print('=' * 62)
    print(' FOC-CAN OTA 刷写工具')
    print('=' * 62)
    print('\n  固件: %s  (%d 字节)' % (os.path.basename(args.bin), len(data)))
    print('  目标: %s 区 @ 0x%08X' % (args.area.upper(), app_addr))
    print('  块长: %d 字节' % block)

    ok = False
    try:
        print('\n  [0/7] 检查当前固件')
        flush()
        svc_session(0x03)
        probe = req([0x31, 0x01, 0xFF, 0x01])
        in_bl = (probe is not None and len(probe) >= 3
                 and probe[0] == 0x7F and probe[2] in (0x13, 0x33))
        if in_bl:
            print('        ✅ 已在 Bootloader')
        else:
            print('        当前在 App 里 -> 先交权')
            svc_session(0x03)
            uid = svc_read_uid()
            r = req([0x27, 0x01])
            check(r, 0x27, 'App 侧请求种子')
            k = teaching_key(int.from_bytes(bytes(r[2:6]), 'big'), uid)
            check(req([0x27, 0x02] + list(k.to_bytes(4, 'big'))), 0x27, 'App 侧发送密钥')
            isotp_send([0x10, 0x02])
            time.sleep(3.0)
            flush()
            print('        ✅ Bootloader 应已接管')

        print('\n  [1/7] 安全解锁')
        seed, uid, k = svc_unlock()
        print('        seed=0x%08X uid=0x%08X key=0x%08X' % (seed, uid, k))
        print('        ✅ 已解锁')

        print('\n  [2/7] 擦除目标区')
        print('        ' + hx(svc_erase(app_addr, len(data))))
        print('        ✅ 已擦除')

        print('\n  [3/7] 请求下载')
        print('        ' + hx(svc_download(app_addr, len(data))))
        print('        ✅ 已受理')

        print('\n  [4/7] 传输数据（每块 %d 字节）' % block)
        off = 0
        bsc = 1
        t0 = time.time()
        while off < len(data):
            chunk = data[off:off + block]
            svc_transfer(bsc, chunk)
            off += len(chunk)
            bsc = (bsc + 1) & 0xFF
            sys.stdout.write('\r        进度 %6.1f%%  (%d/%d)'
                             % (100.0 * off / len(data), off, len(data)))
            sys.stdout.flush()
        dt = time.time() - t0
        print('\n        ✅ 传输完成 %.2f s（%.1f KB/s）'
              % (dt, len(data) / 1024.0 / max(dt, 0.001)))

        print('\n  [5/7] 结束传输')
        svc_transfer_exit()
        print('        ✅')

        print('\n  [6/7] CRC 校验')
        c = crc32_stm32(data)
        print('        本地 CRC32 = 0x%08X' % c)
        print('        ' + hx(svc_check_crc(app_addr, len(data), c)))
        print('        ✅ 校验通过')

        print('\n  [7/7] 切换启动区到 %s' % args.area.upper())
        svc_switch_area(1 if args.area == 'b' else 0)
        print('        ✅')

        print('\n  [复位] 11 01')
        isotp_send([0x11, 0x01])
        time.sleep(0.5)
        ok = True
    except Exception as e:
        print('\n  ❌ 中止: %s' % e)

    dll.CAN_Uninitialize(PCAN_USBBUS1)
    print('\n  ✅ 刷写完成' if ok else '\n  ❌ 刷写未完成')
    return 0 if ok else 2


if __name__ == '__main__':
    sys.exit(main())
