"""Image fixe (plans muets : main, panier…) par la démonstration publique HiDream-I1, hors quota GPU partagé (environ 5 minutes).

    python3 gen/img_hidream.py <sortie.png> "<description en anglais>" <graine>
"""
import shutil, sys, time
from gradio_client import Client

LOOK = (" Pixar-style high-quality 3D animated film still, vertical, French outdoor market, wooden crates, soft warm morning light, "
        "shallow depth of field, vivid colours, very detailed textures. No text, no signs, no price tags, no logos.")
out, prompt, seed = sys.argv[1], sys.argv[2], int(sys.argv[3])
for k in range(4):
    try:
        r = Client("HiDream-ai/HiDream-I1-Dev", verbose=False).predict(prompt=prompt + LOOK, aspect_ratio="9:16", seed=seed, api_name="/generate_with_status")
        shutil.copy(r[0]["path"] if isinstance(r[0], dict) else r[0], out)
        print("ok", out, flush=True)
        break
    except Exception as e:
        print("   refusé :", str(e)[:200], flush=True)
        time.sleep(15)
