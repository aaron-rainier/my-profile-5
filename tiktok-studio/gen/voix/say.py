#!/usr/bin/env python3
"""VoxCPM2 (openbmb) through the public Hugging Face Space "openbmb/VoxCPM-Demo", called anonymously.

The Space runs on CPU and forwards to OpenBMB's own inference servers: NO ZeroGPU quota, about 3-6 s per line.
Three synthetic character voices were created once with "voice design" (a text description, no human reference)
and saved in refs/. Each line is then generated in "controllable cloning" mode: reference = that synthetic clip,
plus a free-text acting instruction (--style), so the timbre stays the same from line to line.

  python3 say.py --voice fraise --text "Faux fruit ?! Répète un peu pour voir !" --out /abs/f1.wav
  python3 say.py --voice citron --style "bored, flat, sarcastic, slow" --text "..." --out /abs/c3.wav
  python3 say.py --voice design --design "An old French witch, creaky voice, cackling" --text "..." --out x.wav
  python3 say.py --list

Options: --style (acting instruction, English works best), --design (voice description; with --voice design or to
ignore the saved reference use --no-ref), --cfg (1.0-3.0, adherence, default 2.0), --rate (tempo, pitch kept),
--pitch (semitones, formants move too; default per voice: citron -2, narrateur -1, others 0), --takes N (retake until Whisper hears the sentence almost word for word, keep the best; default 3),
--no-verify (skip Whisper), --sr (output sample rate, default 48000).
Exit codes: 0 ok (best take similarity >= 0.85), 2 network/Space failure, 3 audio produced but Whisper never heard the intended sentence
(the best take is still written to --out).
Run with the SYSTEM python3 (needs gradio_client; faster-whisper for the check).
"""
import argparse, difflib, json, os, re, shutil, subprocess, sys, tempfile, time, unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
REFS = os.path.join(HERE, "refs")
SPACE = "openbmb/VoxCPM-Demo"

# voice -> (reference clip, voice description used to design it, default acting style)
VOICES = {
    "fraise": dict(ref="fraise.wav", gender="F", pitch=0.0,
                   design="A young French woman in her twenties, bright high-pitched lively voice, very expressive, theatrical and dramatic",
                   style="indignant, outraged, theatrical, loud"),
    "fraise-douce": dict(ref="fraise-douce.wav", gender="F", pitch=0.0,
                   design="A young French woman in her twenties, bright high-pitched lively voice, very expressive, theatrical and dramatic",
                   style="theatrical, touchy, offended"),
    "tomate": dict(ref="tomate.wav", gender="M", pitch=0.0,
                   design="A man in his thirties, bright energetic tenor voice, slightly nasal, confident and smug, like a pompous know-it-all teacher",
                   style="smug, condescending, self-satisfied, lecturing"),
    "tomate-grave": dict(ref="tomate-grave.wav", gender="M", pitch=0.0,
                   design="A confident middle-aged French man, warm clear mid-range voice, smug know-it-all, lecturing tone",
                   style="smug, condescending, self-satisfied, lecturing"),
    "citron": dict(ref="citron.wav", gender="M", pitch=-2.0,
                   design="Male, basso profondo, very deep chest voice, gravelly, slow and bored, dry sarcastic tone",
                   style="bored, deadpan, sarcastic, slow, very low voice"),
    "narrateur": dict(ref="narrateur.wav", gender="M", pitch=-1.0,
                      design="Movie trailer voice-over, male, extremely deep and rich voice, husky, slow, full of suspense",
                      style="movie trailer narrator, slow, dramatic, ominous, low voice"),
}

def norm(s):
    s = unicodedata.normalize("NFD", s.lower())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    s = s.replace("-", " ").replace("'", " ").replace("’", " ")
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", s).split())

def similarity(a, b):
    return round(difflib.SequenceMatcher(None, norm(a), norm(b)).ratio(), 3)

def decode16k(path):
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-ac", "1", "-ar", "16000", "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.float32).copy()

_model = None
def whisper(path):
    global _model
    if _model is None:
        from faster_whisper import WhisperModel
        _model = WhisperModel("small", compute_type="int8")
    segs, _ = _model.transcribe(decode16k(path), language="fr")
    return " ".join(s.text.strip() for s in segs).strip()

def duration(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                         capture_output=True, text=True).stdout.strip()
    return round(float(out), 2) if out else 0.0

def to_wav(src, dst, sr=48000, rate=1.0, pitch=0.0):
    """Convert whatever the Space returned (mp3) to mono 16-bit WAV, trimming edge silence."""
    af = ["aresample=48000",  # work at 48 kHz whatever the Space returned (the pitch maths below assumes it)
          "silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.05",
          "areverse", "silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.12", "areverse"]
    if abs(pitch) > 1e-6:
        f = 2 ** (pitch / 12.0)
        af += [f"asetrate={int(48000 * f)}", "aresample=48000", f"atempo={1 / f:.5f}"]
    if abs(rate - 1.0) > 1e-6:
        af += [f"atempo={rate:.4f}"]
    cmd = ["ffmpeg", "-v", "error", "-y", "-i", src, "-ar", "48000", "-ac", "1", "-af", ",".join(af),
           "-ar", str(sr), "-c:a", "pcm_s16le", dst]
    subprocess.run(cmd, check=True)

def peak_normalize(path, target_db=-1.5):
    """Bring the loudest sample to target_db (the Space returns very uneven levels from take to take)."""
    err = subprocess.run(["ffmpeg", "-v", "info", "-i", path, "-af", "volumedetect", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    m = re.search(r"max_volume: (-?[0-9.]+) dB", err)
    if not m:
        return
    gain = target_db - float(m.group(1))
    if abs(gain) < 0.3:
        return
    tmp = path + ".norm.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", path, "-af", f"volume={gain:.2f}dB", "-c:a", "pcm_s16le", tmp], check=True)
    os.replace(tmp, path)

def generate(text, control="", ref=None, cfg=2.0, tries=4, pause=20):
    """One call to the Space. Returns a local path to the audio it produced (mp3)."""
    from gradio_client import Client, handle_file
    last = None
    for k in range(tries):
        try:
            c = Client(SPACE, verbose=False)
            r = c.predict(text_input=text, control_instruction=control or "",
                          reference_wav_path_input=handle_file(ref) if ref else None,
                          use_prompt_text=False, prompt_text_input="", cfg_value_input=float(cfg),
                          do_normalize=False, denoise=False, api_name="/generate")
            while isinstance(r, (list, tuple)):
                r = r[0]
            if isinstance(r, dict):
                r = r.get("path") or r.get("url")
            if not r or not os.path.exists(r) or os.path.getsize(r) < 800:
                raise RuntimeError(f"empty result from Space: {r!r}")
            return r
        except Exception as e:  # noqa
            last = f"{type(e).__name__}: {str(e)[:300]}"
            print(f"[voxcpm2-hf] attempt {k + 1}/{tries} failed: {last}", file=sys.stderr, flush=True)
            if k + 1 < tries:
                time.sleep(pause)
    raise RuntimeError(last)

def say(voice, text, out, style=None, design=None, cfg=2.0, rate=1.0, pitch=None, takes=3, verify=True,
        use_ref=True, sr=48000, threshold=0.85, tries=4, normalize=True, perfect=0.97):
    v = VOICES.get(voice)
    if voice != "design" and v is None:
        raise SystemExit(f"unknown voice {voice!r}; choose one of {sorted(VOICES)} or 'design'")
    ref = None
    if v and use_ref:
        p = os.path.join(REFS, v["ref"])
        if os.path.exists(p):
            ref = p
    if ref:
        control = style if style is not None else v["style"]
        mode = "controllable-cloning"
    else:
        desc = design or (v["design"] if v else "")
        st = style if style is not None else (v["style"] if v else "")
        control = ", ".join(x for x in (desc, st) if x)
        mode = "voice-design"
    if pitch is None:
        pitch = v.get("pitch", 0.0) if v else 0.0
    out = os.path.abspath(out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    best = None
    tmpdir = tempfile.mkdtemp(prefix="voxcpm2_")
    try:
        for t in range(max(1, takes)):
            raw = generate(text, control=control, ref=ref, cfg=cfg, tries=tries)
            cand = os.path.join(tmpdir, f"take{t + 1}.wav")
            to_wav(raw, cand, sr=sr, rate=rate, pitch=pitch)
            if normalize:
                peak_normalize(cand)
            info = dict(take=t + 1, duration=duration(cand))
            if verify:
                info["transcript"] = whisper(cand)
                info["similarity"] = similarity(text, info["transcript"])
            else:
                info["similarity"] = None
            if best is None or (info["similarity"] or 0) > (best[1]["similarity"] or 0):
                best = (cand, info)
            if not verify or info["similarity"] >= perfect:
                break
            print(f"[voxcpm2-hf] take {t + 1}: heard {info['transcript']!r} (sim {info['similarity']}), {'retaking' if t + 1 < takes else 'no take left'}",
                  file=sys.stderr, flush=True)
        shutil.copy(best[0], out)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
    res = dict(out=out, engine="voxcpm2-hf", voice=voice, mode=mode, control=control, cfg=cfg, rate=rate, pitch=pitch,
               text=text, **best[1])
    res["ok"] = (not verify) or best[1]["similarity"] >= threshold
    return res

def main():
    ap = argparse.ArgumentParser(description="VoxCPM2 via the public HF Space (anonymous, no GPU quota)")
    ap.add_argument("--voice", default="fraise")
    ap.add_argument("--text")
    ap.add_argument("--out")
    ap.add_argument("--style", default=None, help="acting instruction, e.g. 'furious, shouting'")
    ap.add_argument("--design", default=None, help="voice description (voice design mode)")
    ap.add_argument("--no-ref", action="store_true", help="ignore the saved reference: pure voice design")
    ap.add_argument("--cfg", type=float, default=2.0)
    ap.add_argument("--rate", type=float, default=1.0)
    ap.add_argument("--pitch", type=float, default=None, help="semitones; default = the voice's own setting (citron -2, narrateur -1)")
    ap.add_argument("--no-normalize", action="store_true", help="keep the raw level instead of peak-normalising to -1.5 dBFS")
    ap.add_argument("--takes", type=int, default=3)
    ap.add_argument("--no-verify", action="store_true")
    ap.add_argument("--sr", type=int, default=48000)
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args()
    if a.list:
        for k, v in VOICES.items():
            p = os.path.join(REFS, v["ref"])
            print(f"{k:13s} {v['gender']}  pitch={v['pitch']:+.1f}  ref={'yes' if os.path.exists(p) else 'MISSING (falls back to voice design)'}  default style: {v['style']}")
        print("design     -  no reference: give --design \"<voice description>\" (new random voice each call)")
        return 0
    if not a.text or not a.out:
        ap.error("--text and --out are required")
    try:
        res = say(a.voice, a.text, a.out, style=a.style, design=a.design, cfg=a.cfg, rate=a.rate, pitch=a.pitch,
                  takes=a.takes, verify=not a.no_verify, use_ref=not a.no_ref, sr=a.sr, normalize=not a.no_normalize)
    except SystemExit:
        raise
    except Exception as e:  # noqa
        print(json.dumps(dict(ok=False, error=f"{type(e).__name__}: {e}"), ensure_ascii=False))
        return 2
    print(json.dumps(res, ensure_ascii=False))
    return 0 if res["ok"] else 3

if __name__ == "__main__":
    sys.exit(main())
