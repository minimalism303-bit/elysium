"""Elysium - Trance Riff Generator (late-90s to early-2010s).
Load a MIDI loop -> generate riff, arp, trance gate, arp melody (+ bass) -> export MIDI for FL Studio."""
import os, sys, random, tempfile, threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import engine as E

try:
    import winsound
except ImportError:
    winsound = None

BG, PANEL, FG, DIM, ACC = '#0d0f1a', '#161a2b', '#e6e8ff', '#7d84a8', '#7b5cff'
COLORS = {'Riff': '#ff4fa3', 'Arp': '#3fd0ff', 'Trance Gate': '#8f7bff', 'Arp Melody': '#ffd34f', 'Bass': '#4fff9a'}


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title('Elysium — Trance Riff Generator')
        self.geometry('1280x780'); self.minsize(1100, 680)
        self.configure(bg=BG)
        self.src = None; self.src_path = None; self.parts = {}; self.ctx = None
        self.wav = os.path.join(tempfile.gettempdir(), 'elysium_preview.wav')
        self._style(); self._build()

    # ------------------------------------------------------------ UI
    def _style(self):
        s = ttk.Style(self); s.theme_use('clam')
        s.configure('.', background=BG, foreground=FG, fieldbackground=PANEL, font=('Segoe UI', 10))
        s.configure('P.TFrame', background=PANEL)
        s.configure('P.TLabel', background=PANEL, foreground=FG)
        s.configure('D.TLabel', background=PANEL, foreground=DIM, font=('Segoe UI', 9))
        s.configure('H.TLabel', background=BG, foreground=FG, font=('Segoe UI Semibold', 18))
        s.configure('I.TLabel', background=BG, foreground=DIM)
        s.configure('TCheckbutton', background=PANEL, foreground=FG, font=('Segoe UI Semibold', 11))
        s.map('TCheckbutton', background=[('active', PANEL)])
        s.configure('TButton', background='#23284a', foreground=FG, borderwidth=0, padding=8)
        s.map('TButton', background=[('active', '#2f3563')])
        s.configure('A.TButton', background=ACC, foreground='white', font=('Segoe UI Semibold', 11))
        s.map('A.TButton', background=[('active', '#9479ff')])
        s.configure('TCombobox', fieldbackground=PANEL, background='#23284a', foreground=FG, arrowcolor=FG)
        self.option_add('*TCombobox*Listbox.background', PANEL)
        self.option_add('*TCombobox*Listbox.foreground', FG)
        s.configure('Horizontal.TScale', background=PANEL)

    def _build(self):
        top = ttk.Frame(self); top.pack(fill='x', padx=16, pady=(14, 6))
        ttk.Label(top, text='ELYSIUM', style='H.TLabel').pack(side='left')
        ttk.Label(top, text='  trance riff generator · 1998–2012', style='I.TLabel').pack(side='left', pady=(8, 0))
        ttk.Button(top, text='Export MIDI…', style='A.TButton', command=self.export).pack(side='right', padx=4)
        ttk.Button(top, text='■ Stop', command=self.stop).pack(side='right', padx=4)
        ttk.Button(top, text='▶ Play', command=self.play).pack(side='right', padx=4)
        ttk.Button(top, text='Load MIDI…', command=self.load).pack(side='right', padx=4)

        self.info = tk.StringVar(value='Load a MIDI loop (chords, bassline or melody — 4/8 bars) to begin.')
        ttk.Label(self, textvariable=self.info, style='I.TLabel').pack(fill='x', padx=18)

        body = ttk.Frame(self); body.pack(fill='both', expand=True, padx=16, pady=10)
        left = ttk.Frame(body, style='P.TFrame', width=380); left.pack(side='left', fill='y'); left.pack_propagate(False)
        right = ttk.Frame(body); right.pack(side='left', fill='both', expand=True, padx=(12, 0))

        # global
        g = ttk.Frame(left, style='P.TFrame'); g.pack(fill='x', padx=12, pady=(12, 4))
        self.v_bars = tk.StringVar(value='16'); self.v_rate = tk.StringVar(value='1 bar')
        self.v_seed = tk.StringVar(value=str(random.randint(1, 99999)))
        self.v_cx = tk.DoubleVar(value=.5); self.v_hum = tk.DoubleVar(value=.2)
        self.v_oct = tk.StringVar(value='0'); self.v_bpm = tk.StringVar(value='138')
        self._row(g, 0, 'Output bars', ttk.Combobox(g, textvariable=self.v_bars, values=['4', '8', '16', '32', '64'], width=8, state='readonly'))
        self._row(g, 1, 'Chord changes', ttk.Combobox(g, textvariable=self.v_rate, values=['1 bar', '2 beats', '2 bars'], width=8, state='readonly'))
        self._row(g, 2, 'BPM', ttk.Spinbox(g, from_=100, to=160, textvariable=self.v_bpm, width=8))
        self._row(g, 3, 'Octave shift', ttk.Spinbox(g, from_=-2, to=2, textvariable=self.v_oct, width=8))
        sf = ttk.Frame(g, style='P.TFrame')
        ttk.Entry(sf, textvariable=self.v_seed, width=8).pack(side='left')
        ttk.Button(sf, text='🎲', width=3, command=self.reroll).pack(side='left', padx=4)
        self._row(g, 4, 'Seed', sf)
        self._row(g, 5, 'Complexity', ttk.Scale(g, from_=0, to=1, variable=self.v_cx, length=150))
        self._row(g, 6, 'Humanize', ttk.Scale(g, from_=0, to=1, variable=self.v_hum, length=150))

        # generators
        self.gens = {}
        self._gen(left, 'Riff', list(E.RIFF_STYLES), '2004 Uplifting Dotted')
        self._gen(left, 'Arp', list(E.ARP_PATTERNS), 'Trance 1-5-8-5', extra=('Rate', list(E.ARP_RATES), '1/16'))
        self._gen(left, 'Trance Gate', list(E.GATE_PATTERNS), 'Classic Gate A')
        self._gen(left, 'Arp Melody', list(E.ARPMEL_PATTERNS), 'Melody-Root-Fifth', extra=('Melody every', ['1/8', '1/4', '1/2'], '1/2'))
        self._gen(left, 'Bass', ['Offbeat Rolling'], 'Offbeat Rolling', on=False)

        ttk.Button(left, text='✦  GENERATE', style='A.TButton', command=self.generate).pack(fill='x', padx=12, pady=12)

        self.cv = tk.Canvas(right, bg='#090b14', highlightthickness=0)
        self.cv.pack(fill='both', expand=True)
        self.cv.bind('<Configure>', lambda e: self.draw())
        self.chordbar = tk.StringVar()
        ttk.Label(right, textvariable=self.chordbar, style='I.TLabel', font=('Consolas', 10)).pack(fill='x', pady=(6, 0))

    def _row(self, parent, r, label, widget):
        ttk.Label(parent, text=label, style='P.TLabel').grid(row=r, column=0, sticky='w', pady=3)
        widget.grid(row=r, column=1, sticky='w', padx=8, pady=3)

    def _gen(self, parent, name, options, default, extra=None, on=True):
        f = ttk.Frame(parent, style='P.TFrame'); f.pack(fill='x', padx=12, pady=5)
        v_on = tk.BooleanVar(value=on); v_st = tk.StringVar(value=default)
        hdr = ttk.Frame(f, style='P.TFrame'); hdr.pack(fill='x')
        tk.Label(hdr, text='●', fg=COLORS[name], bg=PANEL).pack(side='left')
        ttk.Checkbutton(hdr, text=name, variable=v_on).pack(side='left')
        ttk.Button(hdr, text='↻', width=3, command=lambda n=name: self.generate(only=n)).pack(side='right')
        row = ttk.Frame(f, style='P.TFrame'); row.pack(fill='x', pady=(2, 0))
        ttk.Combobox(row, textvariable=v_st, values=options, width=24, state='readonly').pack(side='left')
        v_ex = None
        if extra:
            v_ex = tk.StringVar(value=extra[2])
            ttk.Combobox(row, textvariable=v_ex, values=extra[1], width=10, state='readonly').pack(side='left', padx=6)
        self.gens[name] = (v_on, v_st, v_ex)

    # ------------------------------------------------------------ actions
    def reroll(self):
        self.v_seed.set(str(random.randint(1, 99999)))
        if self.src: self.generate()

    def load(self):
        p = filedialog.askopenfilename(filetypes=[('MIDI', '*.mid *.midi'), ('All', '*.*')])
        if not p: return
        try:
            self.src = E.read_midi(p); self.src_path = p
        except Exception as e:
            messagebox.showerror('Elysium', f'Could not read MIDI:\n{e}'); return
        self.v_bpm.set(str(int(round(self.src['bpm']))))
        self.generate()

    def _context(self, seed_offset=0):
        rate = {'1 bar': 4, '2 beats': 2, '2 bars': 8}[self.v_rate.get()]
        if rate == 8 and self.src['bars'] < 2: rate = 4
        try: seed = int(self.v_seed.get())
        except ValueError: seed = hash(self.v_seed.get()) & 0xFFFF
        return E.Ctx(self.src, int(self.v_bars.get()), rate, seed + seed_offset,
                     self.v_cx.get(), int(self.v_oct.get() or 0))

    def generate(self, only=None):
        if not self.src:
            messagebox.showinfo('Elysium', 'Load a MIDI loop first.'); return
        offsets = {'Riff': 0, 'Arp': 101, 'Trance Gate': 202, 'Arp Melody': 303, 'Bass': 404}
        if only:  # re-roll one part with a fresh seed, keep others
            offsets[only] += random.randint(1000, 99999)
            self._part_offsets = getattr(self, '_part_offsets', {}); self._part_offsets[only] = offsets[only]
        else:
            self._part_offsets = {}
        for k, v in getattr(self, '_part_offsets', {}).items(): offsets[k] = v
        new = {}
        for name, (v_on, v_st, v_ex) in self.gens.items():
            if not v_on.get(): continue
            if only and name != only and name in self.parts:
                new[name] = self.parts[name]; continue
            ctx = self._context(offsets[name])
            st = v_st.get()
            if name == 'Riff': n = E.gen_riff(ctx, st)
            elif name == 'Arp': n = E.gen_arp(ctx, st, v_ex.get())
            elif name == 'Trance Gate': n = E.gen_gate(ctx, st)
            elif name == 'Arp Melody': n = E.gen_arp_melody(ctx, st, {'1/8': 2, '1/4': 4, '1/2': 8}[v_ex.get()])
            else: n = E.gen_bass(ctx)
            new[name] = E.humanize(n, ctx.rng, self.v_hum.get())
        self.parts = new; self.ctx = self._context()
        c = self.ctx
        self.info.set(f'{os.path.basename(self.src_path)}  ·  {self.src["bars"]} bars  ·  '
                      f'Key {E.NAMES[c.key_root]} {c.key_q}  ·  {self.v_bpm.get()} BPM  ·  {len(self.src["notes"])} notes in')
        self.chordbar.set('Chords:  ' + '  |  '.join(E.chord_name(x) for x in c.chords))
        self.draw()

    def draw(self):
        cv = self.cv; cv.delete('all')
        W, H = cv.winfo_width(), cv.winfo_height()
        if not self.parts:
            cv.create_text(W/2, H/2, text='no pattern yet', fill=DIM, font=('Segoe UI', 14)); return
        bars = int(self.v_bars.get()); total = bars*16*E.STEP
        allp = [p for n in self.parts.values() for _, _, p, _ in n]
        lo, hi = min(allp)-2, max(allp)+2
        rh = (H-20)/(hi-lo+1)
        for b in range(bars+1):
            x = b/bars*W
            cv.create_line(x, 0, x, H, fill='#262b45' if b % 4 else '#3a4170')
            if b < bars: cv.create_text(x+4, 8, text=str(b+1), fill=DIM, anchor='w', font=('Segoe UI', 8))
        for p in range(lo, hi+1):
            if p % 12 == 0:
                y = H-10-(p-lo+1)*rh
                cv.create_line(0, y+rh, W, y+rh, fill='#1a1f36')
                cv.create_text(W-4, y+rh-6, text=f'C{p//12-1}', fill=DIM, anchor='e', font=('Segoe UI', 8))
        for name, notes in self.parts.items():
            col = COLORS[name]
            for s, d, p, v in notes:
                x0 = s/total*W; x1 = max(x0+2, (s+d)/total*W)
                y = H-10-(p-lo+1)*rh
                cv.create_rectangle(x0, y, x1, y+max(2, rh-1), fill=col, outline='')

    def _ordered(self):
        bpm = float(self.v_bpm.get() or 138)
        return [(n, self.parts[n]) for n in COLORS if n in self.parts], bpm

    def play(self):
        if not self.parts: return
        if not winsound:
            messagebox.showinfo('Elysium', 'Preview playback is Windows-only.'); return
        parts, bpm = self._ordered()
        self.info.set(self.info.get().split('  ⏳')[0] + '  ⏳ rendering preview…')
        def work():
            import synth
            synth.render(parts, bpm, self.wav, int(self.v_bars.get()))
            winsound.PlaySound(self.wav, winsound.SND_FILENAME | winsound.SND_ASYNC)
            self.after(0, lambda: self.info.set(self.info.get().split('  ⏳')[0]))
        threading.Thread(target=work, daemon=True).start()

    def stop(self):
        if winsound: winsound.PlaySound(None, 0)

    def export(self):
        if not self.parts: return
        d = filedialog.askdirectory(title='Export MIDI to folder')
        if not d: return
        parts, bpm = self._ordered()
        base = os.path.splitext(os.path.basename(self.src_path))[0] + f'_elysium_{self.v_seed.get()}'
        for i, (n, notes) in enumerate(parts):
            E.write_midi(os.path.join(d, f'{base}_{n.replace(" ", "")}.mid'), [(n, notes, 0)], bpm)
        E.write_midi(os.path.join(d, f'{base}_ALL.mid'), [(n, notes, i) for i, (n, notes) in enumerate(parts)], bpm)
        messagebox.showinfo('Elysium', f'Exported {len(parts)} parts + combined file to:\n{d}')


if __name__ == '__main__':
    App().mainloop()
