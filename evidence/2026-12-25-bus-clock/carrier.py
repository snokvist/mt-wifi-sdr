# the constant in the signal, from the tone and from the pause of none: carrier and tone as complex lines, bank by bank, for every burst of two recordings
import os, sys
sys.argv = ['air.py', 'none', sys.argv[1]]; exec(open(__file__.replace('carrier.py', 'air.py')).read().rsplit('\ndict(send=', 1)[0])
H = os.path.expanduser('~/.cache/mt-tx/')
for d in ('busair-1', 'busair-3', 'busair-4'):
    r = Rec(H + d, '2')
    for x in json.load(open(H + d + '/runs.json')):
        i, j = r.span(x['t0'], x['t0'] + 1.0); a, _ = r.power(i, j, 2); on = i + 2 * np.flatnonzero(a > -45)[0]; k0 = on + int(.08 * FS / NB); z = np.concatenate([r.z(k, k + 1) for k in range(k0, k0 + 32)]); n = len(z); w = np.hanning(n); F = np.fft.fft(z * w) / w.sum(); f = np.fft.fftfreq(n, 1 / FS)
        m = np.abs(f - 6e6) < 150e3; p = np.flatnonzero(m)[np.abs(F[m]).argmax()]; ft = f[p]; lines = {q: np.abs(F[np.abs(f - ft + 1e6 - q) < 400]).max() / np.abs(F[p]) for q in (0,)}; near = np.abs(f - ft + 1e6) < 60e3; g = np.flatnonzero(near)[np.abs(F[near]).argmax()]
        print(f"{d} {x['name']:34s} tone {db(np.abs(F[p]) ** 2 / 2048 ** 2):6.1f} dBFS at {ft / 1e3 - 6000:+.2f} kHz; strongest within 60 kHz of the carrier: {db(np.abs(F[g]) ** 2 / np.abs(F[p]) ** 2):6.1f} dB at {(f[g] - ft + 1e6):+7.0f} Hz from it = {np.abs(F[g]) / np.abs(F[p]) * .3 * 512:.1f} DAC steps", flush=True)
