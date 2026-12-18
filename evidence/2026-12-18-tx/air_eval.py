# mt-wifi-sdr evidence (FINDINGS "TX"): evaluate an air_sweep.py recording.   air_eval.py OUTDIR
# tone: delay of the output against its own 100 us median, in 1 us steps (the tone's phase), and the largest spur;
# qpsk: qpsk.py's demodulator. Bursts are evaluated in parallel, bus 1 and bus 8 separately.
import json, os, subprocess, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
OUT = sys.argv[1]; HERE = os.path.dirname(os.path.abspath(__file__)); XO = {'bus1': -41, 'bus8': 22}
def tone(job):
    c, bus = job; pre = f'{OUT}/{bus}'; m = json.load(open(pre + '.json')); nb, fs = m['bank_samples'], m['sample_rate']
    ix = np.fromfile(pre + '.banks', dtype=[('seq', '<u8'), ('t', '<f8'), ('gen', '<u4'), ('g', '<f4'), ('fl', '<u4'), ('z', '<u4')])
    w = np.memmap(pre + '.u64', '<u8', mode='r'); nk = min(len(ix), len(w) // nb); N = 10
    s12 = lambda x: np.where((x & 0xfff) >= 2048, (x & 0xfff).astype(np.int64) - 4096, (x & 0xfff).astype(np.int64))
    dl, spur = [], []
    for st in np.linspace(c['t1'] - c['us'] / 1e6 + 0.1, c['t1'] - 0.1, 30):
        k = int(np.searchsorted(ix['t'][:nk], st)); b = ix[k:k + N]
        if len(b) < N or np.any(np.diff(b['seq'].astype(np.int64)) != 1) or np.any(b['fl']): continue
        x = np.asarray(w[k * nb:(k + N) * nb]); z = s12(x) + 1j * s12(x >> 12); z = z - z.mean(); n = len(z)
        F = np.abs(np.fft.fft(z * np.hanning(n))); fr = np.fft.fftfreq(n, 1 / fs) - (5805e6 - m['centre_hz'] + XO[bus] * 1e3)
        near = np.abs(fr - c['ftone']) < 60e3; f = fr[near][np.argmax(F[near])]; d = fr - f
        far = (np.abs(d) > 20e3) & (np.abs(d) < 900e3); spur.append(20 * np.log10(F[far].max() / F[near].max()))
        D = int(fs // 1e6); y = (z * np.exp(-2j * np.pi * (f + 5805e6 - m['centre_hz'] + XO[bus] * 1e3) * np.arange(n) / fs))[:n // D * D].reshape(-1, D).mean(1)
        p = -np.unwrap(np.angle(y)) / 2 / np.pi / c['ftone'] * 1e9
        med = np.array([np.median(p[max(0, i - 50):i + 50]) for i in range(len(p))]); dl.append(p - med)
    if not dl: return c['name'], bus, 'no contiguous stretch'
    e = np.concatenate(dl)
    return c['name'], bus, f'delay rms {e.std():5.0f} ns, 99 % within {np.percentile(np.abs(e), 99):4.0f} ns, over 50 ns {np.mean(np.abs(e) > 50) * 100:4.1f} %; largest spur {np.median(spur):6.1f} dBc ({len(dl)} stretches)'
def qpsk(job):
    c, bus = job
    r = subprocess.run([sys.executable, '-I', HERE + '/qpsk.py', 'demod', f'{OUT}/{bus}', str(c['t1'] - c['us'] / 1e6 + 0.1), str(c['t1'] - 0.1), str(XO[bus])],
                       capture_output=True, text=True, env=dict(os.environ, QFS=str(c['rate']), OPENBLAS_NUM_THREADS='2'))
    return c['name'], bus, (r.stdout + r.stderr[-200:]).strip()
def run(job): return (qpsk if job[0]['kind'] == 'qpsk' else tone)(job)
if __name__ == '__main__':
    jobs = [(c, b) for c in json.load(open(OUT + '/bursts.json')) for b in ('bus8', 'bus1') if c['us'] > 300000]
    with ProcessPoolExecutor(4) as ex:
        for n, b, t in ex.map(run, jobs): print(f'{n:22s} {b}: {t}')
