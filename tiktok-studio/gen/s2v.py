"""Plan parlé sans quota : image du personnage + réplique -> vidéo aux lèvres synchronisées, de la durée de la réplique.
Passe par la démonstration publique Wan2.2-S2V. Sa file d'attente est longue (20 à 60 minutes) et une coupure de
connexion fait perdre la place : on garde donc deux demandes en vie par plan, décalées de quelques minutes, et on
annule la seconde dès que la première a rendu sa vidéo. Lancer tous les plans d'un épisode en même temps :

    setsid nohup python3 gen/s2v.py <image.png> <réplique.wav> <sortie.mp4> [480P|720P] &

Le rang dans la file est journalisé dans <sortie.mp4>.log.

Quand la file dépasse une heure, préférer gen/file.py : la demande est déposée sans connexion ouverte (rien à
perdre en cas de coupure) et la vidéo se récupère à la fin avec le ticket :

    python3 gen/file.py depose Wan-AI/Wan2.2-S2V /predict <ticket.json> ref_img=@<image> audio=@<réplique.wav> resolution=720P
    python3 gen/file.py recupere <ticket.json> <sortie.mp4>
"""
import os, shutil, sys, threading, time
from gradio_client import Client, handle_file

img, audio, out, res = sys.argv[1], sys.argv[2], sys.argv[3], (sys.argv[4] if len(sys.argv) > 4 else "720P")
done, lock, t0 = threading.Event(), threading.Lock(), time.time()


def note(*a):
    with lock, open(out + ".log", "a") as f:
        f.write(time.strftime("%H:%M:%S ") + " ".join(str(x) for x in a) + "\n")


def worker(name, delay):
    time.sleep(delay)
    while not done.is_set() and time.time() - t0 < 5 * 3600:
        job = None
        try:
            job = Client("Wan-AI/Wan2.2-S2V", verbose=False).submit(ref_img=handle_file(img), audio=handle_file(audio), resolution=res, api_name="/predict")
            last = None
            while not job.done():
                if done.is_set():
                    job.cancel()
                    note(name, "annulée : l'autre demande a abouti")
                    return
                st = job.status()
                cur = (str(st.code).replace("Status.", ""), st.rank)
                if cur != last and (last is None or cur[0] != last[0] or cur[1] is None or cur[1] % 5 == 0):
                    note(name, *cur)
                last = cur
                time.sleep(15)
            r = job.result()
            with lock:
                if not done.is_set():
                    shutil.copy(r["video"] if isinstance(r, dict) else r, out)
                    done.set()
            note(name, "ok", out)
            return
        except BaseException as e:
            note(name, "perdue :", type(e).__name__, str(e)[:200])
            time.sleep(20)


threads = [threading.Thread(target=worker, args=(n, d), daemon=True) for n, d in (("A", 0), ("B", 240))]
for t in threads:
    t.start()
while not done.is_set() and any(t.is_alive() for t in threads):
    time.sleep(5)
time.sleep(20)
os._exit(0 if done.is_set() else 1)
