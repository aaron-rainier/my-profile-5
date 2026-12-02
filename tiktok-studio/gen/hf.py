"""Appels aux démonstrations publiques (quota anonyme capricieux : on réessaie avec une pause)."""
import shutil, time
from gradio_client import Client, handle_file

def call(space, api_name, tries=10, pause=25, **kw):
    last = None
    for k in range(tries):
        try:
            return Client(space, verbose=False).predict(api_name=api_name, **kw)
        except Exception as e:
            last = f"{type(e).__name__}: {str(e)[:160]}"
            print(f"   essai {k+1}/{tries} refusé ({last[:90]})", flush=True)
            time.sleep(pause)
    raise RuntimeError(last)

def first_path(res):
    """Renvoie le chemin local du premier fichier d'un résultat Gradio (image, galerie ou vidéo)."""
    if isinstance(res, (list, tuple)): res = res[0]
    while isinstance(res, (list, tuple)): res = res[0]
    if isinstance(res, dict):
        for key in ("image", "video"):
            if key in res: res = res[key]
        if isinstance(res, dict): res = res.get("path") or res.get("url")
    return res
