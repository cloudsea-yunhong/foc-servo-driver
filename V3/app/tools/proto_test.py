"""二进制串口协议测试（项目二主站协议验证）

帧格式: AA 55 | CMD | LEN | PAYLOAD | CRC16(LE)
应答  : AA 55 | CMD|0x80 | LEN | STATUS + PAYLOAD | CRC16(LE)
"""
import io
import struct
import sys
import time

import serial

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

PORT = 'COM9'
BAUD = 115200


def crc16(data: bytes) -> int:
    crc = 0xFFFF
    for b in data:
        crc ^= b << 8
        crc &= 0xFFFF
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return crc


def build(cmd: int, payload: bytes = b'') -> bytes:
    body = bytes([cmd, len(payload)]) + payload
    c = crc16(body)
    return b'\xAA\x55' + body + bytes([c & 0xFF, c >> 8])


def read_frame(ser, timeout=1.0):
    """读一帧应答，返回 (cmd, status, payload)"""
    buf = b''
    t0 = time.time()
    while time.time() - t0 < timeout:
        b = ser.read(1)
        if not b:
            continue
        buf += b
        if len(buf) > 200:
            buf = buf[-2:]
        if len(buf) >= 2 and buf[-2:] == b'\xAA\x55':
            # 找到帧头，开始读 CMD LEN
            rest = ser.read(2)
            if len(rest) < 2:
                return None
            cmd, ln = rest[0], rest[1]
            data = ser.read(ln + 2)
            if len(data) < ln + 2:
                return None
            payload = data[:ln]
            crc_rx = data[ln] | (data[ln + 1] << 8)
            crc_calc = crc16(rest + payload)
            if crc_rx != crc_calc:
                print(f'   [CRC 不符] rx=0x{crc_rx:04X} calc=0x{crc_calc:04X}')
                return None
            return cmd, payload[0] if payload else 0xFF, payload[1:]
    return None


def main():
    print('=' * 60)
    print('二进制串口协议测试')
    print('=' * 60)

    try:
        ser = serial.Serial(PORT, BAUD, timeout=0.1)
    except Exception as e:
        print(f'[ERR] 打开 {PORT} 失败: {e}')
        return 1

    print(f'[OK] {PORT} @ {BAUD}')
    ser.reset_input_buffer()
    time.sleep(0.2)

    # 1. PING
    print('\n--- 1. PING ---')
    ser.write(build(0x01))
    r = read_frame(ser)
    if r:
        cmd, st, pl = r
        print(f'   [OK] cmd=0x{cmd:02X} status={st} payload={pl.hex()}')
        if len(pl) >= 2:
            print(f'        固件版本 {pl[0]}.{pl[1]}')
    else:
        print('   [ERR] 无应答')
        ser.close()
        return 1

    # 2. GET_STATUS
    print('\n--- 2. GET_STATUS ---')
    ser.write(build(0x02))
    r = read_frame(ser)
    if r:
        cmd, st, pl = r
        print(f'   [OK] status={st} len={len(pl)}')
        if len(pl) >= 24:
            pos, vel, iq, idd, state, flags, isr = struct.unpack('<ffffHHI', pl[:24])
            print(f'        pos={pos:.4f} rad  vel={vel:.3f} rad/s')
            print(f'        iq={iq*1000:.1f} mA  id={idd*1000:.1f} mA')
            print(f'        state={state}  flags=0x{flags:04X}  isr={isr}')
    else:
        print('   [ERR] 无应答')

    # 3. ALIGN
    print('\n--- 3. ALIGN ---')
    ser.write(build(0x14))
    r = read_frame(ser)
    print(f'   {"[OK]" if r and r[1] == 0 else "[ERR]"} align')
    time.sleep(1.6)

    # 4. SET_POS 0.5 rad
    print('\n--- 4. SET_POS 0.5 rad ---')
    ser.write(build(0x10, struct.pack('<f', 0.5)))
    r = read_frame(ser)
    print(f'   {"[OK]" if r and r[1] == 0 else "[ERR]"} 已下发目标 0.5 rad')
    time.sleep(1.8)

    # 5. 回读位置
    print('\n--- 5. 回读位置 ---')
    ser.write(build(0x02))
    r = read_frame(ser)
    if r and len(r[2]) >= 24:
        pos = struct.unpack('<f', r[2][0:4])[0]
        err = abs(pos - 0.5)
        print(f'   [OK] pos={pos:.4f} rad  误差={err*1000:.1f} mrad')
        if err < 0.15:
            print('        [PASS] 位置闭环到位')
        else:
            print('        [WARN] 误差偏大')

    # 6. STOP
    print('\n--- 6. STOP ---')
    ser.write(build(0x13))
    r = read_frame(ser)
    print(f'   {"[OK]" if r and r[1] == 0 else "[ERR]"} 已停机')

    ser.close()
    print('\n' + '=' * 60)
    print('测试完成')
    print('=' * 60)
    return 0


if __name__ == '__main__':
    sys.exit(main())
