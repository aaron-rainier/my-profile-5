import shutil, sys
from gradio_client import handle_file
from hf import call, first_path
img, audio, out, prompt = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
res = call("alexnasa/ltx-2-TURBO", "/generate_video", tries=12, pause=60, first_frame=handle_file(img), end_frame=None, prompt=prompt,
           input_video=None, generation_mode="Image-to-Video", enhance_prompt=False, seed=10, randomize_seed=False,
           height=832, width=480, camera_lora="No LoRA", audio_path=handle_file(audio))
path = first_path(res); shutil.copy(path, out); print("ok", out, flush=True)
