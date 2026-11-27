"""Elysium engine - MIDI I/O, harmony analysis and trance generators (no GUI deps)."""
import random, struct

TPQ = 480
STEP = TPQ // 4  # 1/16 note

# ---------------------------------------------------------------- MIDI I/O
def _vlq(data, i):
    v = 0
    while True:
        b = data[i]; i += 1
        v = (v << 7) | (b & 0x7F)
        if not b & 0x80:
            return v, i

def read_midi(path):
    """Return dict(notes=[(start,dur,pitch,vel)] in TPQ=480 ticks, bpm, bars)."""
    data = open(path, 'rb').read()
    if data[:4] != b'MThd':
        raise ValueError('Not a MIDI file')
    hlen = struct.unpack('>I', data[4:8])[0]
    fmt, ntrk, div = struct.unpack('>HHH', data[8:14])
    if div & 0x8000:
        raise ValueError('SMPTE timing not supported')
    scale = TPQ / div
    i = 8 + hlen
    notes, bpm = [], None
    for _ in range(ntrk):
        if data[i:i+4] != b'MTrk':
            break
        tlen = struct.unpack('>I', data[i+4:i+8])[0]
        j, end = i + 8, i + 8 + tlen
        t, status, on = 0, 0, {}
        while j < end:
            d, j = _vlq(data, j); t += d
            b = data[j]
            if b & 0x80:
                status = b; j += 1
            if status == 0xFF:
                mtype = data[j]; j += 1
                ln, j = _vlq(data, j)
                if mtype == 0x51 and bpm is None:
                    bpm = 60000000 / int.from_bytes(data[j:j+3], 'big')
                j += ln
            elif status in (0xF0, 0xF7):
                ln, j = _vlq(data, j); j += ln
            else:
                hi, ch = status & 0xF0, status & 0x0F
                if hi in (0xC0, 0xD0):
                    j += 1; continue
                a, v = data[j], data[j+1]; j += 2
                if ch == 9:
                    continue  # skip drums
                key = (ch, a)
                if hi == 0x90 and v > 0:
                    on.setdefault(key, []).append((t, v))
                elif hi == 0x80 or (hi == 0x90 and v == 0):
                    if on.get(key):
                        st, vel = on[key].pop(0)
                        if t > st:
                            notes.append((round(st*scale), round((t-st)*scale), a, vel))
        i = end
    if not notes:
        raise ValueError('No notes found in MIDI file')
    notes.sort()
    last = max(s + d for s, d, _, _ in notes)
    bars = max(1, -(-last // (TPQ*4)))
    # snap to musical loop length
    for L in (1, 2, 4, 8, 16, 32, 64):
        if bars <= L:
            bars = L; break
    return dict(notes=notes, bpm=round(bpm or 138, 2), bars=bars)

def _wvlq(v):
    out = [v & 0x7F]; v >>= 7
    while v:
        out.insert(0, (v & 0x7F) | 0x80); v >>= 7
    return bytes(out)

def _track(events):
    events.sort(key=lambda e: (e[0], e[1]))
    out, last = bytearray(), 0
    for t, _, msg in events:
        out += _wvlq(t - last) + msg; last = t
    out += b'\x00\xFF\x2F\x00'
    return b'MTrk' + struct.pack('>I', len(out)) + bytes(out)

def write_midi(path, parts, bpm):
    """parts: list of (name, notes, channel)."""
    tempo = int(60000000 / bpm)
    t0 = [(0, 0, b'\xFF\x51\x03' + tempo.to_bytes(3, 'big')),
          (0, 0, b'\xFF\x58\x04\x04\x02\x18\x08')]
    tracks = [_track(t0)]
    for name, notes, ch in parts:
        nm = name.encode()
        ev = [(0, 0, b'\xFF\x03' + _wvlq(len(nm)) + nm)]
        for s, d, p, v in notes:
            p = max(0, min(127, p)); v = max(1, min(127, int(v)))
            ev.append((s, 1, bytes([0x90 | ch, p, v])))
            ev.append((s + max(1, d), 0, bytes([0x80 | ch, p, 0])))
        tracks.append(_track(ev))
    with open(path, 'wb') as f:
        f.write(b'MThd' + struct.pack('>IHHH', 6, 1, len(tracks), TPQ))
        for tr in tracks:
            f.write(tr)

# ---------------------------------------------------------------- Harmony
NAMES = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']
MAJ_P = [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88]
MIN_P = [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17]

def _corr(a, b):
    n = len(a); ma, mb = sum(a)/n, sum(b)/n
    num = sum((x-ma)*(y-mb) for x, y in zip(a, b))
    den = (sum((x-ma)**2 for x in a) * sum((y-mb)**2 for y in b)) ** 0.5
    return num / den if den else 0

def detect_key(notes):
    hist = [0.0]*12
    for s, d, p, v in notes:
        hist[p % 12] += d
    best = None
    for r in range(12):
        rot = hist[r:] + hist[:r]
        for q, prof in (('major', MAJ_P), ('minor', MIN_P)):
            c = _corr(rot, prof)
            if best is None or c > best[0]:
                best = (c, r, q)
    _, root, q = best
    steps = [0, 2, 4, 5, 7, 9, 11] if q == 'major' else [0, 2, 3, 5, 7, 8, 10]
    return root, q, [(root + s) % 12 for s in steps]

def detect_chords(notes, bars, scale, beats_per_chord=4):
    seg = TPQ * beats_per_chord
    nseg = bars * 4 // beats_per_chord
    chords, prev = [], None
    for k in range(nseg):
        a, b = k*seg, (k+1)*seg
        w = [0.0]*12; low = None
        for s, d, p, v in notes:
            ov = min(b, s+d) - max(a, s)
            if ov > 0:
                w[p % 12] += ov
                if low is None or p < low[0]:
                    low = (p, ov)
        if sum(w) == 0:
            chords.append(prev or (scale[0], 'min')); continue
        best = None
        for r in range(12):
            for q, iv in (('maj', (0, 4, 7)), ('min', (0, 3, 7))):
                tones = {(r+x) % 12 for x in iv}
                sc = sum(w[t] for t in tones) - 0.6*sum(w[t] for t in range(12) if t not in tones)
                sc += 0.35*w[r]
                if low and low[0] % 12 == r:
                    sc += 0.5*sum(w)/3
                if all(t in scale for t in tones):
                    sc += 0.05*sum(w)
                if best is None or sc > best[0]:
                    best = (sc, r, q)
        prev = (best[1], best[2]); chords.append(prev)
    # expand to per-beat lookup
    per_beat = []
    for c in chords:
        per_beat += [c]*beats_per_chord
    return chords, per_beat

def chord_name(c):
    return NAMES[c[0]] + ('m' if c[1] == 'min' else '')

def triad(c):
    r, q = c
    return [r, (r + (3 if q == 'min' else 4)) % 12, (r+7) % 12]

def ladder(pcs, lo, hi):
    return [p for p in range(lo, hi+1) if p % 12 in pcs]

def nearest(lst, target):
    return min(lst, key=lambda p: (abs(p-target), p))

# ---------------------------------------------------------------- Context
class Ctx:
    def __init__(self, src, out_bars, chord_rate, seed, complexity, octave_shift=0):
        self.src = src
        self.rng = random.Random(seed)
        self.key_root, self.key_q, self.scale = detect_key(src['notes'])
        self.chords, self.beat_chords = detect_chords(src['notes'], src['bars'], self.scale, chord_rate)
        self.src_beats = src['bars']*4
        self.bars = out_bars
        self.cx = complexity  # 0..1
        self.oct = octave_shift

    def chord_at(self, tick):
        beat = (tick // TPQ) % self.src_beats
        return self.beat_chords[beat]

    def chord_changes_at(self, tick):
        return tick % TPQ == 0 and self.chord_at(tick) != self.chord_at(tick - TPQ if tick else self.src_beats*TPQ - TPQ)

def _vel(step, base=100, accent=14):
    if step % 4 == 0: return base + accent
    if step % 2 == 0: return base
    return base - 10

# ---------------------------------------------------------------- Generators
# Rhythm grids: x = onset, - = hold, . = rest (16 steps = 1 bar)
RIFF_STYLES = {
    "1998 Classic Offbeat":   dict(r=["x.xx.x.xx.x.x.x.", ".x.x.xx..x.x.xx.", "x.x.x.xx.x.x.x.x"], lo=67, hi=88, pass_p=.15, leap=2, gate=.7),
    "2001 Rolling 16ths":     dict(r=["xxxxxxxxxxxxxxxx", "x.xxx.xxx.xxx.xx", "xx.xxx.xxx.xxx.x"], lo=64, hi=86, pass_p=.25, leap=3, gate=.55),
    "2004 Uplifting Dotted":  dict(r=["x--x--x-x--x--x-", "x--x--x-x-x-x-x-", "x-x--x--x-x--x--"], lo=67, hi=91, pass_p=.4, leap=1, gate=.95),
    "2007 Euphoric Hook":     dict(r=["x---x-x-x---x-x-", "x--.x-x-x--.x.x.", "x-x-x---x-x-x-x-"], lo=69, hi=93, pass_p=.45, leap=1, gate=.95),
    "2010 Pluck Syncopated":  dict(r=["x.xx.x.x.xx.x.x.", "x..x..x.x..x..x.", ".xx.xx.x.xx.xx.x"], lo=64, hi=84, pass_p=.2, leap=2, gate=.45),
}

def gen_riff(ctx, style):
    st = RIFF_STYLES[style]; rng = ctx.rng
    lo, hi = st['lo'] + 12*ctx.oct, st['hi'] + 12*ctx.oct
    # motif: 2 bars of rhythm, chord-ladder index contour
    rh = [rng.choice(st['r']) for _ in range(2)]
    if rng.random() < .5: rh[1] = rh[0]
    motif = []  # (step, length, idx, passing)
    idx = rng.randint(2, 4)
    for b in range(2):
        g = rh[b]
        for s, ch in enumerate(g):
            if ch != 'x': continue
            ln = 1
            while s+ln < 16 and g[s+ln] == '-': ln += 1
            move = rng.choice([-1, 0, 1, 1, 2, -2]) if rng.random() < .5+ctx.cx*.4 else 0
            move = max(-st['leap'], min(st['leap'], move)) if abs(move) > st['leap'] else move
            idx += move
            if idx > 5: idx = 5 - (idx - 5) - 1   # bounce off the top
            if idx < 0: idx = -idx                 # bounce off the bottom
            if rng.random() < .12*ctx.cx: idx = rng.choice([0, 3, 5])  # octave jump
            motif.append((b*16+s, ln, idx, rng.random() < st['pass_p']*(.5+ctx.cx)))
    # answer phrase for bars 3-4: vary second half
    answer = []
    for s, ln, idx, ps in motif:
        if s >= 16:
            idx = max(0, min(5, idx + rng.choice([-1, 0, 1, -2])))
        answer.append((s, ln, idx, ps))
    notes, prev = [], None
    for bar in range(0, ctx.bars, 2):
        phrase = motif if (bar // 2) % 2 == 0 else answer
        if bar % 8 == 6 and rng.random() < .6:  # turnaround variation
            phrase = [(s, ln, min(5, i+1) if s >= 24 else i, ps) for s, ln, i, ps in phrase]
        for s, ln, idx, ps in phrase:
            if bar*16 + s >= ctx.bars*16: continue
            t = (bar*16 + s)*STEP
            tones = ladder(triad(ctx.chord_at(t)), lo, hi)
            p = tones[min(idx, len(tones)-1)] if len(tones) > 5 else tones[idx % len(tones)]
            if ps:
                sl = ladder(ctx.scale, lo, hi)
                k = sl.index(p) if p in sl else 0
                p = sl[max(0, min(len(sl)-1, k + rng.choice([-1, 1])))]
            if prev and abs(p-prev) > 9 and rng.random() < .5:
                p = nearest(tones, prev)
            prev = p
            notes.append((t, int(ln*STEP*st['gate']), p, _vel(s % 16, 98)))
    return notes

ARP_PATTERNS = {
    "Up":                 [0, 1, 2, 3],
    "Down":               [3, 2, 1, 0],
    "Up-Down":            [0, 1, 2, 3, 2, 1],
    "Trance 1-5-8-5":     [0, 2, 3, 2],
    "Octave Roll":        [0, 3, 1, 3, 2, 3, 1, 3],
    "Classic 99 Bounce":  [0, 0, 3, 0, 2, 0, 3, 1],
    "Wide 2-Octave":      [0, 1, 2, 3, 4, 5, 6, 5, 4, 3, 2, 1],
    "Random Walk":        None,
}
ARP_RATES = {"1/16": STEP, "1/8": STEP*2, "1/16 Triplet": TPQ//6, "1/32": STEP//2}

def gen_arp(ctx, pattern, rate="1/16", gate=.5, base=60):
    step = ARP_RATES[rate]; rng = ctx.rng
    base += 12*ctx.oct
    pat = ARP_PATTERNS[pattern]
    total = ctx.bars*16*STEP
    notes, i, pos, walk = [], 0, 0, 0
    while pos < total:
        c = triad(ctx.chord_at(pos))
        tones = ladder(c, base, base + 26)
        if pat is None:
            walk = max(0, min(len(tones)-1, walk + rng.choice([-1, 1, 1, 2, -2])))
            p = tones[walk]
        else:
            if ctx.chord_changes_at(pos) and pos % (TPQ*4) == 0: i = 0
            p = tones[min(pat[i % len(pat)], len(tones)-1)]
        s16 = (pos // STEP) % 16
        v = _vel(s16, 92, 16) if pos % STEP == 0 else 84
        notes.append((pos, max(10, int(step*gate)), p, v))
        pos += step; i += 1
    return notes

GATE_PATTERNS = {
    "Classic Gate A":   "x.xxx.xxx.xxx.xx",
    "Classic Gate B":   "xx.xx.x.xx.xx.x.",
    "Offbeat 8ths":     "..x...x...x...x.",
    "Straight 16ths":   "xxxxxxxxxxxxxxxx",
    "Choppy 3-3-2":     "x.xx.xx.x.xx.xx.",
    "Stutter Build":    "x.x.xxx.x.xxxxxx",
    "Half-Time Pump":   "x.xx..x.x.xx..x.",
}

def voice(c, prev, lo=55, hi=79, n=4):
    pcs = triad(c)
    best = None
    for root in range(lo, lo+12):
        if root % 12 not in pcs: continue
        v = sorted(ladder(pcs, root, hi))[:n]
        if len(v) < n: continue
        cost = sum(abs(a-b) for a, b in zip(v, prev)) if prev else abs(v[0]-62)
        if best is None or cost < best[0]: best = (cost, v)
    return best[1]

def gen_gate(ctx, pattern, gate=.6, notes_per_chord=4):
    pat = GATE_PATTERNS[pattern]
    lo, hi = 55 + 12*ctx.oct, 79 + 12*ctx.oct
    notes, prev, curc, v = [], None, None, None
    for s in range(ctx.bars*16):
        t = s*STEP
        c = ctx.chord_at(t)
        if c != curc:
            v = voice(c, prev, lo, hi, notes_per_chord); prev = v; curc = c
        if pat[s % 16] == 'x':
            vel = _vel(s % 16, 96, 12)
            for p in v:
                notes.append((t, int(STEP*gate), p, vel))
    return notes

ARPMEL_PATTERNS = {
    "Melody-Root-Fifth":   "MRFRMRFO",
    "Pedal Melody":        "MOMOMRMO",
    "Ferry-style Broken":  "MRFMRFMR",
    "Gallop":              "MMRMMRMF",
    "Cascading":           "MFRFMFRO",
}

def gen_arp_melody(ctx, pattern, melody_rate=8):
    """Melody note (top) changes every melody_rate 16ths and is voice-led;
    lower chord tones fill the arp pattern underneath."""
    rng = ctx.rng; pat = ARPMEL_PATTERNS[pattern]
    lo, hi = 60 + 12*ctx.oct, 88 + 12*ctx.oct
    notes, mel, contour = [], None, 1
    phrase = []
    total16 = ctx.bars*16
    for s in range(total16):
        t = s*STEP
        c = triad(ctx.chord_at(t))
        if s % melody_rate == 0:
            tones = ladder(c, lo+7, hi)
            sc = ladder(ctx.scale, lo+7, hi)
            if mel is None:
                mel = tones[len(tones)//2]
            elif (s // melody_rate) % 4 and phrase and s >= 4*16 and (s//16) % 8 >= 4 and rng.random() < .55:
                mel = phrase[(s//melody_rate) % len(phrase)]  # repeat earlier phrase (song memory)
                mel = nearest(tones, mel) if mel % 12 not in c and rng.random() < .7 else mel
            else:
                if rng.random() < .25: contour = -contour
                cand = [p for p in (sc if rng.random() < .3*ctx.cx+.1 else tones)
                        if 0 < (p-mel)*contour <= 5]
                mel = cand[0] if cand else nearest(tones, mel - contour*3)
                if mel % 12 not in c and s % 16 == 0: mel = nearest(tones, mel)
            if s < 4*16: phrase.append(mel)
        root = ladder([c[0]], lo-5, lo+7)[0]
        fifth = ladder([c[2]], root+1, root+12)[0]
        third = ladder([c[1]], root+1, root+12)[0]
        sym = pat[s % len(pat)]
        p = {'M': mel, 'R': root, 'F': fifth, 'O': root+12, 'T': third}[sym]
        v = 108 if sym == 'M' else _vel(s % 16, 84, 10)
        notes.append((t, int(STEP*.6), p, v))
    return notes

def gen_bass(ctx):
    """Bonus: classic offbeat / rolling trance bass from chord roots."""
    notes = []
    for s in range(ctx.bars*16):
        if s % 4 == 0: continue
        t = s*STEP
        r = ladder([ctx.chord_at(t)[0]], 33 + 12*ctx.oct, 44 + 12*ctx.oct)[0]
        notes.append((t, int(STEP*.8), r, 100 if s % 4 == 2 else 86))
    return notes

def humanize(notes, rng, amt):
    if amt <= 0: return notes
    return [(max(0, s + rng.randint(-int(6*amt), int(6*amt))), d, p,
             v + rng.randint(-int(10*amt), int(10*amt))) for s, d, p, v in notes]
