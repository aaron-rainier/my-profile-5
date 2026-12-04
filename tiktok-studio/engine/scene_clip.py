#!/usr/bin/env python3
"""Monte un épisode « à plans libres » : plans parlés accélérés, plans muets, images animées, cartons,
répliques hors champ, zooms, bruitages et nappes de tension.

    python3 engine/scene_clip.py clips/004-le-marche-ep2/episode.json

Le fichier JSON décrit une suite de plans (« beats »). Les chemins sont relatifs à son dossier.
Chaque plan montre UNE source d'image :
  "clip"   : une vidéo (personnage qui parle, ou plan muet) ; "speed" l'accélère, "from" saute son début ;
  "freeze" : une image arrêtée d'une vidéo ("at" : instant dans la vidéo) ;
  "image"  : une image fixe ;
  "card"   : un carton noir avec quelques mots.
Il peut porter une réplique ("audio" + "text"), entendue à l'image ou hors champ ; si elle dure plus
longtemps que le plan, elle continue sur le plan suivant. Sa durée est "seconds", ou à défaut la fin
de la réplique plus un court silence ("gap").

Mise en scène d'un plan : "zoom" (nombre, ou [début, fin]), "focus" ([x, y] entre 0 et 1, ou deux
points pour un panoramique), "punch" ([facteur, instant]) pour un coup de zoom, "shake" (secondes de
tremblement), "mood": "tense" (image assombrie), "quiet": true (l'ambiance se tait),
"bed": "pulse" | "drone" | "heartbeat" | "ticks" (nappe tenue tant que les plans voisins la portent ;
une liste en superpose plusieurs), "sfx": [{"name", "at", "gain", "d"}] (bruitages ; "at" est compté
depuis le début du plan), "shadow": [début, fin] (ombre d'une main qui avance sur l'image, de 0 = hors
champ à 1 = sur le personnage).

Sous-titre d'une réplique : "who" affiche le nom du personnage au-dessus, "color" donne sa couleur,
"badge" (image du personnage) ajoute sa pastille quand il parle hors champ, "muffle" (Hz) étouffe sa voix.

Un "|" dans "text" coupe le sous-titre en deux cartons : le second n'apparaît qu'après le plus long silence
de la réplique, pour ne pas dévoiler la chute avant qu'elle soit dite.

Réglages d'ensemble : "speed" (accélération par défaut des clips), "gap", "tag", "ambience", "end",
"hook" ({"text", "size", "beats" ou "seconds"} : accroche écrite sur les premiers plans). "end" accepte "top"
(hauteur du carton de fin en pixels, pour ne pas couvrir un visage) et "size".

Un clip animé à partir de la voix peut commencer après le début de sa réplique : "lead" (secondes) fige sa
première image d'autant, pour que les lèvres retombent sur la voix (0.1875 pour l'outil Wan S2V).
"""
import base64
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build
from dialogue_clip import chunks, duration, esc, load, run
from finish_clip import village_ambience

ROOT, OUT, SR, FPS = build.ROOT, build.OUT, build.SR, 30      # 30 i/s : cadence régulière pour les clips à 15 et 24 x 1,25 i/s


# ----------------------------------------------------------------------------- bruitages
# Les téléphones ne restituent presque rien sous 150 Hz : chaque son garde de l'énergie au-dessus.
def _place(out, s, at):
    i = int(at * SR)
    if 0 <= i < len(out):
        out[i : i + len(s)] += s[: len(out) - i]


def heartbeat(d, bpm0=76, bpm1=136):
    """Battement de cœur qui s'emballe."""
    out, t = np.zeros(int(d * SR)), 0.0
    while t < d - 0.3:
        for off, g in ((0.0, 1.0), (0.15, 0.6)):
            low = build.filt(build.boom(190, 60, 0.2, 0.055), "lowpass", 500)
            mid = build.filt(build.boom(420, 170, 0.2, 0.04), "bandpass", [180, 1200])      # ce qu'un téléphone restitue
            _place(out, (0.6 * low + 0.9 * mid) * g, t + off)
        t += 60 / (bpm0 + (bpm1 - bpm0) * t / d)
    return out


def drone(d):
    """Nappe inquiétante : deux notes à un demi-ton d'écart, qui tremblent."""
    t = build.axis(d)
    s = sum(build.saw(f, t, 6) for f in (110.0, 116.54, 220.6)) / 3 + 0.5 * sum(build.saw(f, t, 4) for f in (440.0, 466.16)) / 2
    s = build.filt(s, "lowpass", 1400) * (0.75 + 0.25 * np.sin(2 * np.pi * 5.5 * t))
    air = build.filt(build.rng.standard_normal(len(t)), "bandpass", [400, 1100]) * 0.2
    return (s + air) * np.minimum(1, t / 0.5) * np.minimum(1, (d - t) / 0.2)


def pulse(d, bpm=116):
    """Basse qui pulse à la croche, avec un demi-ton qui inquiète toutes les quatre notes."""
    out, step, i = np.zeros(int(d * SR)), 60 / bpm / 2, 0
    notes = (110.0, 110.0, 110.0, 116.54)
    while i * step < d - 0.15:
        f = notes[i % 4]
        _place(out, (build.pluck(f, 0.22, 0.07) + 0.6 * build.pluck(f * 2, 0.22, 0.05) + 0.3 * build.pluck(f * 4, 0.22, 0.03)) * (1.0 if i % 2 == 0 else 0.6), i * step)
        i += 1
    t = build.axis(d)[: len(out)]
    return out * np.minimum(1, t / 0.25) * np.minimum(1, (d - t) / 0.12)


def ticks(d, rate=2.0):
    """Tic-tac d'horloge."""
    out, i = np.zeros(int(d * SR)), 0
    while i / rate < d - 0.08:
        _place(out, build.tick(1150 if i % 2 == 0 else 870), i / rate)
        i += 1
    return out


def hit(d=1.4):
    """Coup dramatique : accord mineur grave et choc."""
    t = build.axis(d)
    chord = sum(build.saw(f, t, 8) for f in (110.0, 130.81, 164.81, 220.0, 261.63)) / 4
    out = build.filt(chord, "lowpass", 2200) * np.exp(-t / 0.42) * 1.3
    b = build.boom(170, 55, 0.6, 0.18)
    out[: len(b)] += b * 0.6
    k = build.filt(build.boom(600, 200, 0.25, 0.05), "bandpass", [200, 1500])
    out[: len(k)] += k * 0.5
    return out * np.minimum(1, t / 0.004)


def scratch(d=0.3):
    """Arrêt net : frottement dont la hauteur chute puis remonte."""
    t = build.axis(d)
    k = t / d
    f = 1900 * (1 - 0.7 * np.sin(np.pi * k) ** 0.7)
    tone = np.sign(np.sin(2 * np.pi * np.cumsum(f) / SR)) * 0.22
    noise = build.filt(build.rng.standard_normal(len(t)), "bandpass", [700, 3500]) * (0.5 + 0.5 * np.sin(2 * np.pi * 28 * t))
    return (noise + tone) * np.sin(np.pi * k) ** 0.5


SFX = {
    "boom": lambda d: build.boom(170, 50, 0.7, 0.2),
    "hit": lambda d: hit(d or 1.4),
    "riser": lambda d: build.riser(d or 1.0),
    "whoosh": lambda d: build.whoosh(d or 0.36),
    "ding": lambda d: build.ding(),
    "pop": lambda d: build.pop(),
    "scratch": lambda d: scratch(d or 0.3),
    "heartbeat": lambda d: heartbeat(d or 2.0),
    "ticks": lambda d: ticks(d or 2.0),
    "drone": lambda d: drone(d or 2.0),
    "pulse": lambda d: pulse(d or 2.0),
    "heartfast": lambda d: heartbeat(d or 2.0, 150, 176),
}
BED_GAIN = {"pulse": 0.16, "drone": 0.16, "heartbeat": 0.25, "heartfast": 0.25, "ticks": 0.3}

# Ombre d'une main ouverte, doigts vers le bas à gauche, bras qui sort par le haut à droite.
HAND = ('<svg class="shade" viewBox="0 0 1080 1920"><g transform="translate(540 820) rotate(28)" fill="#000">'
        '<rect x="-170" y="-1600" width="340" height="1500" rx="130"/><ellipse cx="0" cy="-70" rx="240" ry="250"/>'
        + "".join(f'<rect x="-62" y="40" width="124" height="{h}" rx="62" transform="translate({x} 0) rotate({a})"/>'
                  for x, a, h in ((-170, 20, 360), (-60, 7, 450), (60, -6, 430), (168, -19, 340)))
        + '<rect x="-68" y="0" width="136" height="330" rx="68" transform="translate(215 -150) rotate(-58)"/></g></svg>')


def badge(path):
    """Pastille ronde : le visage du personnage, recadré au carré, en image intégrée."""
    crop = "crop=iw*0.84:iw*0.84:iw*0.08:ih*0.36-iw*0.42,scale=224:224"      # assez large pour garder les feuilles : fraise et tomate se distinguent
    jpg = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(path), "-vf", crop, "-frames:v", "1", "-f", "image2", "-c:v", "mjpeg", "-q:v", "3", "-"],
                         capture_output=True, check=True).stdout
    return f'<img src="data:image/jpeg;base64,{base64.b64encode(jpg).decode()}">'


def even(v, target=-18.4):
    """Met une réplique au même volume ressenti que les autres : sonie pondérée K, moyenne des mesures
    pleine bande (casque), au-dessus de 150 Hz et au-dessus de 300 Hz (haut-parleur de téléphone)."""
    import pyloudnorm
    meter, pad = pyloudnorm.Meter(SR), int(0.1 * SR)
    heard = [meter.integrated_loudness(np.pad(x, pad)) for x in (v, build.filt(v, "highpass", 150, 4), build.filt(v, "highpass", 300, 4))]
    return v * 10 ** ((target - sum(heard) / len(heard)) / 20)


def soft(x, knee=0.6, top=0.84):
    """Limiteur doux : rien ne change sous le genou, les crêtes s'arrondissent au-dessus."""
    a = np.abs(x)
    return np.where(a <= knee, x, np.sign(x) * (knee + (top - knee) * np.tanh((a - knee) / (top - knee))))


def pauses(v, least=0.15):
    """Silences à l'intérieur d'une réplique : liste de (début, fin) en secondes depuis le début du fichier."""
    n = int(0.01 * SR)
    env = np.sqrt(np.convolve(v ** 2, np.ones(n) / n, mode="same"))
    on = np.where(env > 0.03 * env.max())[0]
    gaps = np.where(np.diff(on) > least * SR)[0]
    return [(on[g] / SR, on[g + 1] / SR) for g in gaps]


# ----------------------------------------------------------------------------- image
def camera(b, frames, still):
    """Filtre de cadrage d'un plan : zoom, panoramique, coup de zoom, tremblement, ambiance colorée."""
    z = b.get("zoom", [1.0, 1.06] if still else 1.0)
    z0, z1 = (z, z) if isinstance(z, (int, float)) else z
    f = b.get("focus", [0.5, 0.4])
    (fx0, fy0), (fx1, fy1) = (f, f) if isinstance(f[0], (int, float)) else f
    shake = b.get("shake", 0)
    if shake:
        z0, z1 = max(z0, 1.04), max(z1, 1.04)
    p = f"(on/{max(1, frames - 1)})"
    zoom = f"({z0}+({z1 - z0})*{p})"
    if b.get("punch"):
        factor, at = b["punch"]
        zoom += f"*(1+{factor - 1}*clip((on-{at * FPS:.1f})/{0.125 * FPS:.2f},0,1))"
    x = f"(iw-iw/zoom)*({fx0}+({fx1 - fx0})*{p})"
    y = f"(ih-ih/zoom)*({fy0}+({fy1 - fy0})*{p})"
    if shake:
        fade = f"max(0,1-on/{shake * FPS:.1f})"
        x += f"+26*sin(on*{69.6 / FPS:.3f})*{fade}"
        y += f"+20*cos(on*{88.8 / FPS:.3f})*{fade}"
    mood = {"tense": ",eq=saturation=0.72:contrast=1.08:brightness=-0.04,vignette=angle=PI/4.2",
            "dark": ",eq=saturation=0.5:contrast=1.12:brightness=-0.10,vignette=angle=PI/3.6"}.get(b.get("mood"), "")
    return (f"scale=2160:3840:force_original_aspect_ratio=increase:flags=lanczos,crop=2160:3840,"
            f"zoompan=z='{zoom}':x='{x}':y='{y}':d=1:s=1080x1920:fps={FPS},setsar=1{mood},format=yuv420p")


def main():
    cfg_path = Path(sys.argv[1]).resolve()
    cfg, base = json.loads(cfg_path.read_text(encoding="utf-8")), cfg_path.parent
    work = OUT / cfg["id"]
    work.mkdir(parents=True, exist_ok=True)
    beats, gap0, speed0 = cfg["beats"], cfg.get("gap", 0.15), cfg.get("speed", 1.0)

    # --- durées : chaque plan dure un nombre entier d'images, pour que le son ne dérive pas
    voices, frames = [], []
    for b in beats:
        v = load(base / b["audio"]) if "audio" in b else None
        if v is not None and b.get("muffle"):          # voix étouffée (derrière un mur, au fond d'un panier)
            v = build.filt(v, "lowpass", b["muffle"])
        voices.append(v)
        said = b.get("audio_at", 0.0) + np.where(np.abs(v) > 0.02)[0][-1] / SR + b.get("gap", gap0) if v is not None else None
        if "clip" in b:
            natural = (duration(base / b["clip"]) - b.get("from", 0.0)) / b.get("speed", speed0) + b.get("lead", 0.0)
            d = min(b.get("seconds", said or natural), natural) + b.get("hold", 0)
        else:
            d = b["seconds"] if "seconds" in b else said
        frames.append(max(2, round(d * FPS)))
    durs = [n / FPS for n in frames]
    starts = [sum(durs[:i]) for i in range(len(beats))]
    end = cfg.get("end")
    end_s = end.get("seconds", 0) if end else 0
    body = sum(durs)
    total = body + end_s

    # --- calques : étiquette de série, sous-titres, cartons, carton de fin
    jobs, layers, subs, shadows = [], [], [], []
    if cfg.get("tag"):
        jobs.append({"out": str(work / "etiquette.png"), "html": f'<div class="epi"><span class="anton">{esc(cfg["tag"])}</span></div>'})
        layers.append((work / "etiquette.png", 0, body))
    if cfg.get("hook"):                   # accroche écrite sur le premier plan : l'enjeu, lisible sans le son
        h = cfg["hook"]
        jobs.append({"out": str(work / "accroche.png"), "html": f'<div class="hook anton out" style="font-size:{h.get("size", 84)}px">{esc(h["text"])}</div>'})
        layers.append((work / "accroche.png", 0, h.get("seconds", sum(durs[: h.get("beats", 1)]))))
    last_end = 0.0
    for i, (b, v) in enumerate(zip(beats, voices)):
        if "card" in b:
            f = work / f"carton_{i}.png"
            jobs.append({"out": str(f), "html": f'<div class="card anton out">{esc(b["card"])}</div>'})
            layers.append((f, starts[i], starts[i] + durs[i]))
        if b.get("shadow") is not None:
            c = b["shadow"]
            shadows.append((starts[i], starts[i] + durs[i], *((c, c) if isinstance(c, (int, float)) else c)))
        if v is None:
            continue
        who = ""
        if b.get("who"):
            who = (f'<div class="who">{badge(base / b["badge"]) if b.get("badge") else ""}'
                   f'<span class="anton" style="background:{b.get("color", "#FFFFFF")}">{esc(b["who"])}</span></div>')
        spoken = np.where(np.abs(v) > 0.02)[0]
        at = starts[i] + b.get("audio_at", 0.0)
        a, z = at + spoken[0] / SR, at + spoken[-1] / SR
        if a < last_end - 0.08:
            print(f"  ⚠ la réplique du plan {i + 1} commence {last_end - a:.2f} s avant la fin de la précédente")
        last_end = z
        segs = [s.strip() for s in b["text"].split("|")]
        rests = sorted(sorted(pauses(v), key=lambda p: p[0] - p[1])[: len(segs) - 1])      # les silences les plus longs, dans l'ordre
        if len(rests) < len(segs) - 1:
            segs, rests = [" ".join(segs)], []
        edges = [a] + [at + r[1] for r in rests] + [z]          # début parlé de chaque segment, puis fin de la réplique
        ends = [at + r[0] for r in rests] + [z]                 # fin parlée de chaque segment
        cut, k = starts[i] + durs[i], 0
        for j, seg in enumerate(segs):
            parts = chunks(seg)
            w = np.cumsum([0] + [len(p) for p in parts]) / sum(len(p) for p in parts)
            for m, p in enumerate(parts):
                f = work / f"st_{i}_{k}.png"
                jobs.append({"out": str(f), "html": who + f'<div class="sub anton out" style="color:{b.get("color", "#FFFFFF")}">{esc(p)}</div>'})
                t0 = edges[j] + (ends[j] - edges[j]) * w[m] - 0.05
                if not subs and a < 0.4:
                    t0 = 0.0
                elif k == 0 and 0 <= a - starts[i] < 0.2:
                    t0 = starts[i]                              # le carton change sur la coupe, pas deux images après
                last = j == len(segs) - 1 and m == len(parts) - 1
                t1 = (cut if z < cut else z + 0.25) if last else 1e9   # sinon : jusqu'au carton suivant
                subs.append([f, t0, t1])
                k += 1
    for k, s in enumerate(subs):          # un sous-titre s'efface quand le suivant arrive
        if k + 1 < len(subs):
            s[2] = min(s[2], subs[k + 1][1])
        s[2] = min(s[2], body)
    layers += [tuple(s) for s in subs]
    if shadows:
        jobs.append({"out": str(work / "ombre.png"), "html": HAND})
    if end:
        st_t = st_s = ""
        if "top" in end:                  # carton placé plus bas ou plus haut, dans la colonne libre des boutons de l'application
            size = end.get("size", 160)
            st_t = f' style="top:{end["top"]}px;font-size:{size}px;line-height:1.2"'
            st_s = f' style="left:150px;width:780px;top:{end["top"] + round(size * 1.25)}px;font-size:68px"'
        jobs.append({"out": str(work / "fin.png"),
                     "html": f'<div class="dim"></div><div class="endt anton out"{st_t}>{esc(end["text"])}</div><div class="ends anton out"{st_s}>{esc(end["sub"])}</div>'})
        layers.append((work / "fin.png", body, total))
    run(["node", "engine/overlay.mjs"], input=json.dumps(jobs), text=True)

    # --- son
    n = int(total * SR)
    mix = build.Mix(total)
    level = np.zeros(n)                   # ambiance de marché, coupée sur les plans « quiet » et les cartons
    for st, d, b in zip(starts, durs, beats):
        level[int(st * SR) : int((st + d) * SR)] = 0.0 if b.get("quiet") or "card" in b else b.get("ambience", cfg.get("ambience", 0.8))
    level[int(body * SR) :] = cfg.get("ambience", 0.8) * 0.5
    k = int(0.08 * SR)
    level = np.convolve(level, np.ones(k) / k, mode="same")
    mix.buf[:n] += village_ambience(total)[:n] * level[:, None]
    said = build.Mix(total)
    for st, v, b in zip(starts, voices, beats):
        if v is not None:
            said.add(even(v), st + b.get("audio_at", 0.0), b.get("gain", 1.0))
    mix.buf += said.buf
    k = int(0.12 * SR)                    # les nappes baissent de moitié pendant qu'on parle, et remontent dans les silences
    talking = np.convolve((np.abs(said.buf[:, 0]) > 0.02).astype(float), np.ones(k) / k, mode="same") > 0.05
    k = int(0.08 * SR)
    duck = 1 - 0.5 * np.convolve(talking.astype(float), np.ones(k) / k, mode="same")
    for st, b in zip(starts, beats):
        for fx in b.get("sfx", []):
            mix.add(SFX[fx["name"]](fx.get("d")), st + fx.get("at", 0.0), fx.get("gain", 0.4), fx.get("pan", 0.0))
    beds = [b.get("bed") or [] for b in beats]
    beds = [[x] if isinstance(x, str) else x for x in beds]
    for bed in sorted({x for bl in beds for x in bl}):     # nappes : une seule prise par suite de plans qui portent la même
        i = 0
        while i < len(beats):
            j = i
            while bed in beds[i] and j + 1 < len(beats) and bed in beds[j + 1]:
                j += 1
            if bed in beds[i]:
                s, i0 = SFX[bed](starts[j] + durs[j] - starts[i]), int(round(starts[i] * SR))
                mix.add(s * duck[i0 : i0 + len(s)], starts[i], beats[i].get("bed_gain", BED_GAIN[bed]))
            i = j + 1
    if end:
        if end.get("sfx", "bell") == "bell":
            for f in (440.0, 523.25, 659.25):
                mix.add(build.bell(f, 1.2, 0.4), body + 0.05, 0.1)
        else:
            mix.add(SFX[end["sfx"]](None), body, end.get("sfx_gain", 0.45))
    audio = mix.buf[:n]
    import pyloudnorm
    audio = audio * 10 ** ((-14.0 - pyloudnorm.Meter(SR).integrated_loudness(audio)) / 20)
    sf.write(work / "audio.wav", soft(audio), SR, subtype="PCM_16")

    # --- image
    inputs, chain = [], []
    for i, (b, nf) in enumerate(zip(beats, frames)):
        d = nf / FPS
        if "clip" in b:
            k, src0 = b.get("speed", speed0), b.get("from", 0.0)
            inputs += ["-i", base / b["clip"]]
            lead = b.get("lead", 0.0)        # la première image attend "lead" secondes : le clip a été animé sans le début de la réplique
            head = (f"[{i}:v]trim=start={src0:.3f}:duration={(d - b.get('hold', 0) - lead) * k:.3f},setpts=(PTS-STARTPTS)/{k}+{lead}/TB,fps={FPS}:start_time=0,"
                    f"tpad=stop_mode=clone:stop_duration=3,trim=end_frame={nf},setpts=PTS-STARTPTS,")
            chain.append(head + camera(b, nf, False) + f"[s{i}]")
        elif "card" in b:
            inputs += ["-f", "lavfi", "-t", f"{d + 0.5:.3f}", "-i", f"color=c=0x05070F:s=1080x1920:r={FPS}"]
            chain.append(f"[{i}:v]trim=end_frame={nf},setpts=PTS-STARTPTS,setsar=1,format=yuv420p[s{i}]")
        else:
            src = base / b["image"] if "image" in b else work / f"arret_{i}.png"
            if "freeze" in b:
                run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{b.get('at', 0.0):.3f}", "-i", base / b["freeze"], "-frames:v", "1", src])
            inputs += ["-loop", "1", "-framerate", FPS, "-t", f"{d + 0.5:.3f}", "-i", src]
            chain.append(f"[{i}:v]trim=end_frame={nf},setpts=PTS-STARTPTS," + camera(b, nf, True) + f"[s{i}]")
    chain.append("".join(f"[s{i}]" for i in range(len(beats))) + f"concat=n={len(beats)}:v=1:a=0,tpad=stop_mode=clone:stop_duration={end_s}[v0]")
    last = "v0"
    n_in = len(beats)
    for k, (a, z, c0, c1) in enumerate(shadows):      # l'ombre glisse depuis le coin haut droit, sous les textes
        inputs += ["-i", work / "ombre.png"]
        c = f"({c0}+({c1 - c0})*clip((t-{a:.3f})/{z - a:.3f},0,1))"
        off = total if z > body - 1e-6 else z                    # l'ombre du dernier plan reste sous le carton de fin
        chain.append(f"[{last}][{n_in}:v]overlay=x='(1-{c})*760':y='-(1-{c})*1250':enable='between(t,{a - 0.5 / FPS:.3f},{off - 0.5 / FPS:.3f})'[h{k}]")
        last, n_in = f"h{k}", n_in + 1
    for k, (f, a, z) in enumerate(layers):
        inputs += ["-i", f]
        chain.append(f"[{last}][{n_in + k}:v]overlay=0:0:enable='between(t,{a - 0.5 / FPS:.3f},{z - 0.5 / FPS:.3f})'[o{k}]")
        last = f"o{k}"
    final = OUT / f"{cfg['id']}.mp4"
    run(["ffmpeg", "-y", "-loglevel", "error", *inputs, "-i", work / "audio.wav", "-filter_complex", ";".join(chain),
         "-map", f"[{last}]", "-map", f"{n_in + len(layers)}:a", "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
         "-r", FPS, "-t", f"{total:.3f}", "-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart", final])
    post = cfg.get("post", {})
    (OUT / f"{cfg['id']}-legende.txt").write_text(post.get("caption", "") + "\n\n" + " ".join("#" + h for h in post.get("hashtags", [])) + "\n", encoding="utf-8")
    for st, d, b in zip(starts, durs, beats):
        what = b.get("text") or (f"[carton] {b['card']}" if "card" in b else "(plan muet)")
        print(f"  {st:5.2f} s  ({d:.2f} s)  {what}")
    print(f"Vidéo prête : {final}  ({total:.1f} s)")


if __name__ == "__main__":
    main()
