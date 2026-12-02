"""Plan parlé aux gestes vifs : la réplique est d'abord ralentie (même hauteur de voix), le modèle cale
les lèvres dessus, puis le montage accélère le clip d'autant ("speed" dans episode.json). Les lèvres
restent synchronisées avec la réplique d'origine et les mouvements ne paraissent plus au ralenti.

    python3 gen/talk.py <image.png> <réplique.wav> <sortie.mp4> <vitesse> "<description en anglais>"
"""
import shutil, subprocess, sys, tempfile
from gradio_client import handle_file
from hf import call, first_path

img, audio, out, speed, prompt = sys.argv[1], sys.argv[2], sys.argv[3], float(sys.argv[4]), sys.argv[5]
slow = tempfile.mktemp(suffix=".wav")
subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", audio, "-af", f"rubberband=tempo={1 / speed:.4f}", "-ar", "48000", slow], check=True)
res = call("alexnasa/ltx-2-TURBO", "/generate_video", tries=int(sys.argv[6]) if len(sys.argv) > 6 else 12, pause=60,
           first_frame=handle_file(img), end_frame=None, prompt=prompt, input_video=None, generation_mode="Image-to-Video",
           enhance_prompt=False, seed=10, randomize_seed=False, height=832, width=480, camera_lora="No LoRA", audio_path=handle_file(slow))
shutil.copy(first_path(res), out)
print("ok", out, flush=True)
