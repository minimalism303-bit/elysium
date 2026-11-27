"""Quick supersaw preview renderer (numpy) -> WAV."""
import wave
import numpy as np
from engine import TPQ

SR = 44100
TIMBRE = {  # voices, detune(cents), attack, decay-time, cutoff(0-1), level
    'Riff':        (5, 18, .003, .35, .55, .22),
    'Arp':         (3, 10, .002, .12, .35, .20),
    'Trance Gate': (7, 22, .004, .25, .40, .10),
    'Arp Melody':  (3, 12, .002, .15, .45, .20),
    'Bass':        (2, 6,  .002, .12, .15, .35),
}

def _saw(freq, n, voices, det, rng):
    t = np.arange(n) / SR
    out = np.zeros(n)
    for k in range(voices):
        c = (k - (voices-1)/2) / max(1, (voices-1)/2) * det
        f = freq * 2 ** (c/1200)
        ph = rng.random()
        out += 2 * ((t*f + ph) % 1.0) - 1
    return out / voices

def render(parts, bpm, path, bars):
    """parts: list of (name, notes). Writes 16-bit mono WAV."""
    rng = np.random.default_rng(1)
    spt = 60.0 / bpm / TPQ
    total = int(bars*4*TPQ*spt*SR) + SR
    mix = np.zeros(total)
    for name, notes in parts:
        vo, det, att, dec, cut, lvl = TIMBRE.get(name, TIMBRE['Arp'])
        buf = np.zeros(total)
        for s, d, p, v in notes:
            st = int(s*spt*SR); ln = int(d*spt*SR) + int(.05*SR)
            if st >= total: continue
            ln = min(ln, total - st)
            f = 440 * 2 ** ((p-69)/12)
            sig = _saw(f, ln, vo, det, rng)
            t = np.arange(ln)/SR
            env = np.minimum(1, t/att) * np.exp(-t/max(dec, d*spt*0.9))
            rel = int(.04*SR)
            if ln > rel: env[-rel:] *= np.linspace(1, 0, rel)
            buf[st:st+ln] += sig*env*(v/127)
        spec = np.fft.rfft(buf)
        freqs = np.fft.rfftfreq(len(buf), 1/SR)
        fc = 400 + cut**2 * 9000
        spec *= 1/np.sqrt(1 + (freqs/fc)**4)
        buf = np.fft.irfft(spec, len(buf))
        mix += buf*lvl
    beat = int(60/bpm*SR); idx = np.arange(total) % beat
    mix *= 0.55 + 0.45*np.minimum(1, idx/(beat*0.45))
    for dl, g in ((int(.031*SR), .25), (int(.047*SR), .2), (int(.083*SR), .15)):
        mix[dl:] += mix[:-dl]*g
    peak = np.max(np.abs(mix)) or 1
    mix = np.tanh(mix/peak*1.3)*0.85
    pcm = (mix*32767).astype('<i2')
    with wave.open(path, 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes(pcm.tobytes())
