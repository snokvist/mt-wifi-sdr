# mt-wifi-sdr evidence: UDP over the MT7922's own 5 MHz Wi-Fi frames, one way. One UDP packet = one frame; no repeats, no error correction.
#   link.py tx IF RATE [PORT]        UDP on 127.0.0.1:PORT (5200) -> frames on the monitor interface IF (root). RATE: 12, 24, 48 = 1.5, 3, 6 Mb/s on air. TRANSMITS: owner's OK each time.
#   link.py rx OUTPORT [CMD...]      frames from devourer's rxdemo in $DEVOURER_BUILD (or CMD, which prints the same lines) -> UDP to 127.0.0.1:OUTPORT
#   link.py test                     both ends without radio, with frames lost, damaged and repeated on purpose
import json, math, os, random, socket, struct, subprocess, sys, threading, time
SA = bytes.fromhex('025605050505'); HEAD = bytes.fromhex('08000000') + b'\xff' * 6 + SA + SA; LLC = bytes.fromhex('aaaa0300000088b5'); BITS = {12: 24, 24: 48, 48: 96}; MAX = 1400
DEV = os.environ.get('DEVOURER_BUILD', '.') + '/rxdemo'
def frame(n, d, rate):
    """radiotap (no ACK, the rate), header, number, length, data, zeros. The card cuts the last symbol short, so (16 + 8 size) has to be a whole number of symbols: only tail bits are left for it."""
    size = 24 + 8 + 6 + len(d) + 4
    while (16 + 8 * size) % BITS[rate]: size += 1
    f = HEAD + struct.pack('<H', (n & 0xfff) << 4) + LLC + struct.pack('<IH', n & 0xffffffff, len(d)) + d
    return struct.pack('<BBHIBxH', 0, 0, 12, 1 << 2 | 1 << 15, rate, 8) + f + bytes(size - 4 - len(f)), size
def air(size, rate): return 4e-6 * (20 + 4 * math.ceil((22 + 8 * size) / BITS[rate]))                 # s
def tx(send, rate, port, stop, stat):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 20); s.bind(('127.0.0.1', port)); s.settimeout(.1); n = 0; free = 0
    while not stop.is_set():
        try: d = s.recv(65535)
        except socket.timeout: continue
        if len(d) > MAX: stat['too_long'] = stat.get('too_long', 0) + 1; continue
        f, size = frame(n, d, rate); now = time.monotonic(); free = max(now, free) + air(size, rate) + 450e-6      # with the pause the MAC keeps at a quarter clock
        if free - now > .015: time.sleep(free - now - .015)                                          # at most 15 ms wait in the card
        send(f); n += 1; stat['sent'] = n
def rx(lines, out, stat):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); last = []
    for l in lines:
        if not l.startswith('{"ev":"rx.frame"'): continue
        try: e = json.loads(l); b = bytes.fromhex(e['body'])
        except (ValueError, KeyError): continue
        if e.get('crc') or len(b) < 14 or b[:8] != LLC: stat['bad'] = stat.get('bad', 0) + 1; continue
        n, k = struct.unpack('<IH', b[8:14])
        if 14 + k > len(b) or n in last: stat['bad'] = stat.get('bad', 0) + 1; continue
        last = (last + [n])[-64:]; s.sendto(b[14:14 + k], ('127.0.0.1', out)); stat['got'] = stat.get('got', 0) + 1
def rxdemo(bus): return subprocess.Popen([DEV], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=dict(os.environ, DEVOURER_PID='0xb812', DEVOURER_USB_BUS=bus, DEVOURER_USB_PORT='1', DEVOURER_CHANNEL='161', DEVOURER_NB_BW='5', DEVOURER_STREAM_OUT='1', DEVOURER_RX_AGG_SA='02:56:05:05:05:05'))
def raw(IF): s = socket.socket(socket.AF_PACKET, socket.SOCK_RAW); s.bind((IF, 0)); return s.send
def test():
    r = random.Random(1); stop = threading.Event(); st, sr = {}, {}; a, b = os.pipe(); w = os.fdopen(b, 'w'); sink = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); sink.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 22); sink.bind(('127.0.0.1', 5311)); sink.settimeout(.5); lost, want, rate = set(), [], 48; i = [0]
    def send(f):
        assert f[2] == 12 and (len(f) - 12 + 4 + 2) * 8 % BITS[rate] == 0; body = f[36:] + b'CRC!'; k = i[0]; i[0] += 1; line = lambda crc, x: w.write(json.dumps(dict(ev='rx.frame', crc=crc, body=x.hex()), separators=(',', ':')) + '\n')
        if k % 10 == 3: lost.add(k); return
        if k % 10 == 5: lost.add(k); line(1, body[:20] + b'\0' + body[21:]); return
        line(0, body); k % 10 == 7 and line(0, body); k % 50 == 0 and w.write('devourer [I] something\n{"ev":"rx.frame","cr\n'); w.flush()
    T = [threading.Thread(target=tx, args=(send, rate, 5310, stop, st)), threading.Thread(target=rx, args=(os.fdopen(a), 5311, sr))]; [t.start() for t in T]; time.sleep(.2); s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); got = []
    def collect():
        while True:
            try: got.append(sink.recv(65535))
            except socket.timeout:
                if stop.is_set(): return
    c = threading.Thread(target=collect); c.start()
    for k in range(600): d = r.randbytes([0, 1, 7, 1400][k] if k < 4 else r.randrange(1401)); want.append(d); s.sendto(d, ('127.0.0.1', 5310)); time.sleep(air(len(d) + 60, rate) * 1.1 + .0005)
    s.sendto(bytes(1401), ('127.0.0.1', 5310)); time.sleep(.3); stop.set(); T[0].join(); w.close(); T[1].join(); c.join(); exp = [d for k, d in enumerate(want) if k not in lost]
    print('sent', st, 'received', sr, '| expected', len(exp), 'got', len(got), '| same, in order:', got == exp); return got == exp and st == dict(sent=600, too_long=1)
if __name__ == '__main__':
    m = sys.argv[1]
    if m == 'test': sys.exit(not test())
    if m == 'tx': tx(raw(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]) if len(sys.argv) > 4 else 5200, threading.Event(), {})
    if m == 'rx': rx((subprocess.Popen(sys.argv[3:], stdout=subprocess.PIPE, text=True) if len(sys.argv) > 3 else rxdemo('1')).stdout, int(sys.argv[2]), {})
