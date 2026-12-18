/* bsp_proto.c 二进制串口协议：组帧、CRC、状态机解析
 *
 * 与文本命令行共存：
 *   proto_poll() 独占 USART2 的接收环，逐字节推进状态机。
 *   · 遇到 0xAA 0x55 开头 → 按二进制帧解析
 *   · 其它字节 → 通过回调交给文本命令解析器（focapp.c 里的 line parser）
 *   这样两种协议共用同一个串口，互不干扰。
 */
#include "bsp_proto.h"
#include "bsp_uart.h"
#include <string.h>

#define MAX_PAYLOAD 64

typedef enum {
    PS_TEXT = 0,    /* 普通字节，转发给文本解析器 */
    PS_H1,          /* 收到 0xAA，等 0x55 */
    PS_CMD,
    PS_LEN,
    PS_DATA,
    PS_CRC1,
    PS_CRC2
} parse_state_t;

static parse_state_t s_ps;
static uint8_t  s_cmd;
static uint8_t  s_len;
static uint8_t  s_buf[MAX_PAYLOAD];
static uint8_t  s_idx;
static uint16_t s_crc_rx;
static uint16_t s_crc_calc;

static uint32_t s_rx_frames, s_tx_frames, s_crc_err;

/* 由 focapp.c 实现 */
extern uint8_t proto_handle_cmd(uint8_t cmd, const uint8_t *in, uint8_t in_len,
                                uint8_t *out, uint8_t *out_len);
/* 由 focapp.c 实现：把非二进制帧的字节喂给文本命令行解析器 */
extern void proto_text_byte(uint8_t b);

/* ---- CRC16 CCITT-FALSE ---- */
static uint16_t crc16_update(uint16_t crc, uint8_t b)
{
    crc ^= (uint16_t)b << 8;
    for (uint8_t i = 0; i < 8; i++) {
        if (crc & 0x8000u) {
            crc = (uint16_t)((crc << 1) ^ 0x1021u);
        } else {
            crc = (uint16_t)(crc << 1);
        }
    }
    return crc;
}

static void proto_send(uint8_t cmd, const uint8_t *payload, uint8_t len)
{
    uint8_t  hdr[4];
    uint16_t crc = 0xFFFFu;

    if (len > MAX_PAYLOAD) {
        len = MAX_PAYLOAD;
    }

    hdr[0] = 0xAA;
    hdr[1] = 0x55;
    hdr[2] = cmd;
    hdr[3] = len;
    bsp_uart_write(hdr, 4);

    crc = crc16_update(crc, cmd);
    crc = crc16_update(crc, len);
    if (len > 0u) {
        bsp_uart_write(payload, len);
        for (uint8_t i = 0; i < len; i++) {
            crc = crc16_update(crc, payload[i]);
        }
    }

    uint8_t c[2];
    c[0] = (uint8_t)(crc & 0xFF);
    c[1] = (uint8_t)(crc >> 8);
    bsp_uart_write(c, 2);

    s_tx_frames++;
}

static void proto_dispatch(void)
{
    uint8_t resp[MAX_PAYLOAD];
    uint8_t out[MAX_PAYLOAD];
    uint8_t rlen = 0;
    uint8_t n = 0;
    uint8_t st;

    s_rx_frames++;

    st = proto_handle_cmd(s_cmd, s_buf, s_len, resp, &rlen);

    out[n++] = st;
    for (uint8_t i = 0; i < rlen && n < MAX_PAYLOAD; i++) {
        out[n++] = resp[i];
    }
    proto_send((uint8_t)(s_cmd | 0x80), out, n);
}

void proto_init(void)
{
    s_ps = PS_TEXT;
    s_idx = 0;
    s_crc_rx = 0;
    s_crc_calc = 0xFFFFu;
    s_rx_frames = s_tx_frames = s_crc_err = 0;
}

void proto_poll(void)
{
    uint8_t b;

    while (bsp_uart_read_byte(&b) == 0) {
        switch (s_ps) {

        case PS_TEXT:
            if (b == 0xAA) {
                s_ps = PS_H1;               /* 可能是二进制帧头 */
            } else {
                proto_text_byte(b);         /* 普通字符，交给文本解析器 */
            }
            break;

        case PS_H1:
            if (b == 0x55) {
                s_ps = PS_CMD;              /* 确认是二进制帧 */
            } else {
                /* 不是帧头：把 0xAA 和当前字节都还给文本解析器 */
                proto_text_byte(0xAA);
                if (b == 0xAA) {
                    s_ps = PS_H1;           /* 连续的 0xAA，继续等 0x55 */
                } else {
                    proto_text_byte(b);
                    s_ps = PS_TEXT;
                }
            }
            break;

        case PS_CMD:
            s_cmd = b;
            s_crc_calc = 0xFFFFu;
            s_crc_calc = crc16_update(s_crc_calc, b);
            s_ps = PS_LEN;
            break;

        case PS_LEN:
            s_len = b;
            s_crc_calc = crc16_update(s_crc_calc, b);
            if (s_len > MAX_PAYLOAD) {
                s_ps = PS_TEXT;             /* 长度非法，丢帧 */
            } else {
                s_idx = 0;
                s_ps = (s_len == 0u) ? PS_CRC1 : PS_DATA;
            }
            break;

        case PS_DATA:
            s_buf[s_idx++] = b;
            s_crc_calc = crc16_update(s_crc_calc, b);
            if (s_idx >= s_len) {
                s_ps = PS_CRC1;
            }
            break;

        case PS_CRC1:
            s_crc_rx = b;
            s_ps = PS_CRC2;
            break;

        case PS_CRC2:
            s_crc_rx |= (uint16_t)b << 8;
            if (s_crc_rx == s_crc_calc) {
                proto_dispatch();
            } else {
                s_crc_err++;
            }
            s_ps = PS_TEXT;
            break;

        default:
            s_ps = PS_TEXT;
            break;
        }
    }
}

uint32_t proto_rx_frames(void)   { return s_rx_frames; }
uint32_t proto_tx_frames(void)   { return s_tx_frames; }
uint32_t proto_crc_errors(void)  { return s_crc_err; }
