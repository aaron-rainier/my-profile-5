import shutil, sys
from hf import call, first_path
STYLE = ("High-quality 3D animated film still, vertical. {who} at a French outdoor market stall, sitting on a wooden crate among wooden crates of "
         "colourful fruit. Medium close-up, the character centred and facing the camera, big expressive cartoon eyes with eyebrows, a clearly visible "
         "mouth, small arms. Soft morning light, shallow depth of field, vivid colours, very detailed textures. No text, no signs, no price tags, no logos, no humans.")
name, who, seed = sys.argv[1], sys.argv[2], int(sys.argv[3])
res = call("Tongyi-MAI/Z-Image-Turbo", "/generate", tries=10, pause=20, prompt=STYLE.format(who=who), resolution="864x1536 ( 9:16 )", seed=seed, steps=8, shift=3.0, random_seed=False, gallery_images=[])
path = first_path(res); shutil.copy(path, f"{name}.png"); print("ok", name, flush=True)
