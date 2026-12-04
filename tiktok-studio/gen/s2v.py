"""Plan parlé sans quota : image du personnage + réplique -> vidéo aux lèvres synchronisées, de la durée de la réplique.
Passe par la démonstration publique Wan2.2-S2V (file d'attente partagée : compter de 30 minutes à quelques heures,
donc lancer tous les plans d'un épisode en même temps, chacun dans son processus détaché).

    setsid nohup python3 gen/s2v.py <image.png> <réplique.wav> <sortie.mp4> [480P|720P] &

Le rang dans la file est journalisé dans <sortie.mp4>.log.
"""
import shutil, sys, time
from gradio_client import Client, handle_file

img, audio, out, res = sys.argv[1], sys.argv[2], sys.argv[3], (sys.argv[4] if len(sys.argv) > 4 else "720P")


def note(*a):
    with open(out + ".log", "a") as f:
        f.write(time.strftime("%H:%M:%S ") + " ".join(str(x) for x in a) + "\n")


for attempt in range(6):
    try:
        job = Client("Wan-AI/Wan2.2-S2V", verbose=False).submit(ref_img=handle_file(img), audio=handle_file(audio), resolution=res, api_name="/predict")
        last = None
        while not job.done():
            st = job.status()
            cur = (str(st.code), st.rank, st.queue_size, st.eta)
            if cur != last:
                note("file", *cur)
                last = cur
            time.sleep(20)
        r = job.result()
        shutil.copy(r["video"] if isinstance(r, dict) else r, out)
        note("ok", out)
        break
    except Exception as e:
        note("échec", attempt + 1, type(e).__name__, str(e)[:400])
        time.sleep(30)
