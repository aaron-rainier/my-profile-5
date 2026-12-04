#!/usr/bin/env python3
"""Raccourcit les silences à l'intérieur d'une réplique, puis la cale pour l'animation : 80 ms de silence
avant, 0,5 s après (l'animation tronque jusqu'à 0,25 s en fin de fichier).

    python3 gen/voix/pause.py <entrée.wav> <sortie.wav> [silence_max=0.3]

Un silence plus long que silence_max est ramené à cette durée (coupe au milieu, fondus de 8 ms)."""
import sys
import numpy as np
import soundfile as sf

src, dst, keep = sys.argv[1], sys.argv[2], float(sys.argv[3]) if len(sys.argv) > 3 else 0.3
x, sr = sf.read(src, dtype="float64")
x = x if x.ndim == 1 else x.mean(1)
n = int(0.01 * sr)
env = np.sqrt(np.convolve(x ** 2, np.ones(n) / n, mode="same"))
on = np.where(env > 0.03 * env.max())[0]
x, on = x[on[0]:on[-1] + 1], on - on[0]
cuts = [(on[g], on[g + 1]) for g in np.where(np.diff(on) > keep * sr)[0]]
f = int(0.008 * sr)
for a, b in reversed(cuts):
    extra = (b - a) - int(keep * sr)
    m = (a + b) // 2
    i, j = m - extra // 2, m + extra - extra // 2
    x[i - f:i] *= np.linspace(1, 0, f)
    x[j:j + f] *= np.linspace(0, 1, f)
    x = np.concatenate([x[:i], x[j:]])
    print(f"  silence {a / sr:.2f}-{b / sr:.2f} s ramené à {keep:.2f} s")
x = x / np.abs(x).max() * 0.7
x = np.concatenate([np.zeros(int(0.08 * sr)), x, np.zeros(int(0.5 * sr))])
sf.write(dst, x, sr, subtype="PCM_16")
print(f"{dst} : {len(x) / sr:.2f} s")
