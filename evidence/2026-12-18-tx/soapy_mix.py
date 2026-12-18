# mt-wifi-sdr evidence (FINDINGS "TX"): one SoapySDR device (wifi-sdr) sending and receiving in turn, and what it must refuse. Sends 16 ms of zeros at 5805 MHz.
import sys, numpy as np, SoapySDR
from SoapySDR import *
d = SoapySDR.Device('driver=wsdr,pid=0x0616'); bad = 0
def ok(n, c, x=''):
    global bad; bad += not c; print('ok  ' if c else 'FAIL', n, x, flush=True)
def refused(f):
    try: f(); return False
    except Exception as e: return str(e)
ok('channels', (d.getNumChannels(SOAPY_SDR_RX), d.getNumChannels(SOAPY_SDR_TX)) == (2, 1)); ok('TX ranges', True, [str(r) for r in d.getFrequencyRange(SOAPY_SDR_TX, 0)] + list(d.listSampleRates(SOAPY_SDR_TX, 0)))
e = refused(lambda: d.setFrequency(SOAPY_SDR_TX, 0, 5180e6)); ok('TX at 5180 refused', bool(e), e); e = refused(lambda: d.setSampleRate(SOAPY_SDR_TX, 0, 10e6)); ok('TX at 10 MS/s refused', bool(e), e)
d.setSampleRate(SOAPY_SDR_RX, 0, 40e6); d.setFrequency(SOAPY_SDR_RX, 0, 5180e6); d.setGain(SOAPY_SDR_RX, 0, 30); d.setSampleRate(SOAPY_SDR_TX, 0, 4e6); d.setFrequency(SOAPY_SDR_TX, 0, 5805e6)
ok('TX settings leave RX alone', (d.getFrequency(SOAPY_SDR_RX, 0), d.getSampleRate(SOAPY_SDR_RX, 0)) == (5180e6, 40e6) and d.getGain(SOAPY_SDR_RX, 0) == 30)
tx = d.setupStream(SOAPY_SDR_TX, SOAPY_SDR_CS16, [0]); rx = d.setupStream(SOAPY_SDR_RX, SOAPY_SDR_CS16, [0]); z = np.zeros(2 * 65536, np.int16); b = np.zeros(2 * 65536, np.int16)
def send(how='flag'):
    d.activateStream(tx); r = d.writeStream(tx, [z], 65536, SOAPY_SDR_END_BURST if how == 'flag' else 0).ret
    if how == 'flag': return r, d.readStreamStatus(tx, timeoutUs=0).ret
    return r, d.deactivateStream(tx)
def recv():
    d.activateStream(rx); n = 0
    while n < 80e6:                                 # 2 s at 40 MS/s
        r = d.readStream(rx, [b], 65536, timeoutUs=500000); n += max(r.ret, 0)
        if r.ret < 0: return n, r.ret
    return n, 0
ok('TX first', send() == (65536, 0)); d.deactivateStream(tx); ok('TX sent by deactivate', send('off') == (65536, 0))
n, e = recv(); ok('RX after TX', e == 0 and n >= 80e6, n); ok('TX while RX runs refused', send()[0] < 0); d.deactivateStream(rx)
ok('TX after RX', send() == (65536, 0)); n, e = recv(); ok('RX again', e == 0 and n >= 80e6, n); d.deactivateStream(rx)
d.activateStream(tx); big = [d.writeStream(tx, [z], 65536, 0).ret for _ in range(490)]; ok('over 8 s refused', big[0] == 65536 and min(big) < 0, f'after {sum(x for x in big[:big.index(min(big))]) / 4e6:.2f} s'); d.closeStream(tx); d.closeStream(rx); sys.exit(bad > 0)
