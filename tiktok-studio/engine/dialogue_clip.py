#!/usr/bin/env python3
"""Monte un épisode dialogué : plans parlés mis bout à bout, sous-titres colorés par personnage,
titre d'accroche au début et carton de fin.

    python3 engine/dialogue_clip.py clips/002-le-marche-ep1/episode.json

Chaque plan du fichier JSON donne un clip vidéo (le personnage qui parle), la réplique enregistrée,
son texte et la couleur du personnage. Les chemins sont relatifs au dossier du fichier JSON.

Deux réglages servent quand une réplique dépasse la durée de son clip :
- "hold" fige la dernière image du clip pendant quelques dixièmes de seconde ;
- un plan "still" montre la première image d'un autre clip, avec un zoom lent : c'est le plan
  de réaction, pendant que la voix du plan précédent continue.

Réglages d'ensemble facultatifs : "tag" affiche une petite étiquette de série pendant tout
l'épisode ; "tight" coupe chaque clip quelques dixièmes de seconde après la fin de sa réplique,
pour un rythme serré.
"""
import html
import json
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build
from finish_clip import village_ambience

ROOT, OUT, SR, FPS = build.ROOT, build.OUT, build.SR, 24


def run(cmd, **kw):
    return subprocess.run([str(c) for c in cmd], check=True, cwd=ROOT, **kw)


def duration(path):
    out = run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=duration", "-of", "csv=p=0", path],
              capture_output=True, text=True).stdout
    return float(out.strip().splitlines()[0])


def chunks(text, limit=40):
    """Coupe une réplique en morceaux courts : par phrase, puis en deux moitiés équilibrées si c'est trop long."""
    def halve(p):
        if len(p) <= limit:
            return [p]
        spaces = [i for i, c in enumerate(p) if c == " " and p[i + 1 : i + 2] not in "?!:;"]
        if not spaces:
            return [p]
        commas = [i for i in spaces if p[i - 1] in ",;:" and 0.25 <= i / len(p) <= 0.75]
        cut = min(commas or spaces, key=lambda i: abs(i - len(p) / 2))   # une virgule proche du milieu passe avant l'équilibre
        return halve(p[:cut].strip()) + halve(p[cut:].strip())

    parts = [p.strip() for p in re.findall(r"[^.!?…]+[.!?…]*(?:\s*[!?])*", text) if p.strip()]
    merged = []
    for p in parts:                      # une phrase très courte rejoint la précédente si l'ensemble reste lisible
        if merged and len(merged[-1]) + len(p) + 1 <= limit:
            merged[-1] += " " + p
        else:
            merged.append(p)
    return [c for p in merged for c in halve(p)]


def esc(text):
    """Échappe le texte et colle la ponctuation française à son mot (pas de « ? » seul sur une ligne)."""
    return html.escape(re.sub(r" ([?!:;])", "\u00a0\\1", text))


def load(path):
    a, sr = sf.read(path, dtype="float64")
    if a.ndim > 1:
        a = a.mean(1)
    return resample_poly(a, SR, sr) if sr != SR else a


def main():
    cfg_path = Path(sys.argv[1]).resolve()
    cfg, base = json.loads(cfg_path.read_text(encoding="utf-8")), cfg_path.parent
    work = OUT / cfg["id"]
    work.mkdir(parents=True, exist_ok=True)
    shots = cfg["shots"]
    tight = cfg.get("tight")

    def clip_len(s):
        full = duration(base / s["clip"])
        if tight is None or "audio" not in s:
            return full
        v = load(base / s["audio"])
        return min(full, np.where(np.abs(v) > 0.02)[0][-1] / SR + tight)

    cuts = [None if "still" in s else clip_len(s) for s in shots]
    durs = [s["seconds"] if "still" in s else c + s.get("hold", 0) for s, c in zip(shots, cuts)]
    starts = [sum(durs[:i]) for i in range(len(shots))]
    end_s = cfg.get("end", {}).get("seconds", 0)
    body = sum(durs)
    total = body + end_s

    # --- calques
    jobs, layers = [], []          # layers : (fichier, début, fin)
    t = cfg.get("title")
    if t:
        jobs.append({"out": str(work / "titre.png"),
                     "html": f'<div class="epi"><span class="anton">{html.escape(t["tag"])}</span></div><div class="hook anton out" style="font-size:{t.get("size", 96)}px">{esc(t["text"])}</div>'})
        layers.append((work / "titre.png", 0, t.get("seconds", durs[0])))
    if cfg.get("tag"):
        jobs.append({"out": str(work / "etiquette.png"), "html": f'<div class="epi"><span class="anton">{esc(cfg["tag"])}</span></div>'})
        layers.append((work / "etiquette.png", 0, body))
    voices = []
    for i, s in enumerate(shots):
        if "audio" not in s:
            voices.append(None)
            continue
        v = load(base / s["audio"])
        voices.append(v)
        spoken = np.where(np.abs(v) > 0.02)[0]
        a, b = starts[i] + spoken[0] / SR, starts[i] + spoken[-1] / SR
        parts = chunks(s["text"])
        weights = np.cumsum([0] + [len(p) for p in parts]) / sum(len(p) for p in parts)
        for k, p in enumerate(parts):
            f = work / f"st_{i}_{k}.png"
            jobs.append({"out": str(f), "html": f'<div class="sub anton out" style="color:{s["color"]}">{esc(p)}</div>'})
            last = k == len(parts) - 1
            layers.append((f, 0 if i == 0 and k == 0 else a + (b - a) * weights[k] - 0.05, (max(starts[i] + durs[i], b + 0.25) if last else a + (b - a) * weights[k + 1] - 0.05)))
    e = cfg.get("end")
    if e:
        jobs.append({"out": str(work / "fin.png"),
                     "html": f'<div class="dim"></div><div class="endt anton out">{esc(e["text"])}</div><div class="ends anton out">{esc(e["sub"])}</div>'})
        layers.append((work / "fin.png", body, total))
    run(["node", "engine/overlay.mjs"], input=json.dumps(jobs), text=True)

    # --- son : répliques, ambiance légère, ponctuations
    mix = build.Mix(total)
    n = int(total * SR)
    mix.buf[:n] += village_ambience(total)[:n] * 0.8
    for st, v, s in zip(starts, voices, shots):
        if v is not None:
            mix.add(v / max(1e-6, np.abs(v).max()) * 0.85, st, s.get("gain", 1.0))
    for st, s in zip(starts, shots):       # ponctuation grave au début d'un plan marqué « sting »
        if s.get("sting"):
            mix.add(build.boom(110, 40, 0.7, 0.2), st, 0.5)
    if e:
        for f in (440.0, 523.25, 659.25):
            mix.add(build.bell(f, 1.2, 0.4), body + 0.05, 0.1)
    audio = mix.buf[:n]
    import pyloudnorm
    audio = audio * 10 ** ((-14.0 - pyloudnorm.Meter(SR).integrated_loudness(audio)) / 20)
    sf.write(work / "audio.wav", np.tanh(audio / 0.84) * 0.84, SR, subtype="PCM_16")

    # --- image : plans recadrés en 1080×1920, mis bout à bout, dernier plan figé pour le carton de fin
    inputs, chain = [], []
    for i, s in enumerate(shots):
        if "still" in s:       # plan de réaction : première image d'un clip, zoom lent
            still = work / f"still_{i}.png"
            run(["ffmpeg", "-y", "-loglevel", "error", "-i", base / s["still"], "-frames:v", "1", still])
            frames = int(round(s["seconds"] * FPS))
            inputs += ["-loop", "1", "-framerate", FPS, "-t", f"{s['seconds']:.3f}", "-i", still]
            chain.append(f"[{i}:v]scale=2160:3840:force_original_aspect_ratio=increase:flags=lanczos,crop=2160:3840,"
                         f"zoompan=z='1+0.05*on/{frames}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s=1080x1920:fps={FPS},setsar=1[s{i}]")
            continue
        inputs += ["-i", base / s["clip"]]
        hold = f",tpad=stop_mode=clone:stop_duration={s['hold']}" if s.get("hold") else ""
        chain.append(f"[{i}:v]trim=duration={cuts[i]:.3f},setpts=PTS-STARTPTS,scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,"
                     f"crop=1080:1920,fps={FPS},setsar=1{hold}[s{i}]")
    chain.append("".join(f"[s{i}]" for i in range(len(shots))) + f"concat=n={len(shots)}:v=1:a=0,tpad=stop_mode=clone:stop_duration={end_s}[v0]")
    last = "v0"
    for k, (f, a, b) in enumerate(layers):
        inputs += ["-i", f]
        chain.append(f"[{last}][{len(shots) + k}:v]overlay=0:0:enable='between(t,{a:.2f},{b:.2f})'[o{k}]")
        last = f"o{k}"
    final = OUT / f"{cfg['id']}.mp4"
    run(["ffmpeg", "-y", "-loglevel", "error", *inputs, "-i", work / "audio.wav", "-filter_complex", ";".join(chain),
         "-map", f"[{last}]", "-map", f"{len(shots) + len(layers)}:a", "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
         "-r", FPS, "-t", f"{total:.3f}", "-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart", final])
    post = cfg.get("post", {})
    (OUT / f"{cfg['id']}-legende.txt").write_text(post.get("caption", "") + "\n\n" + " ".join("#" + h for h in post.get("hashtags", [])) + "\n", encoding="utf-8")
    for st, d, s in zip(starts, durs, shots):
        print(f"  {st:5.2f} s  ({d:.2f} s)  {s.get('text', '(plan de réaction)')}")
    print(f"Vidéo prête : {final}  ({total:.1f} s)")


if __name__ == "__main__":
    main()
