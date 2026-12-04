"""File d'attente longue sans connexion ouverte.

Les démonstrations publiques annulent une demande dès que le flux d'écoute du client se coupe, et notre réseau coupe
les connexions longues toutes les 10 à 25 minutes : avec une heure et demie de file, la place est presque toujours
perdue. Ici on dépose la demande SANS ouvrir le flux d'écoute, on garde le ticket dans un fichier, et on ne se
connecte qu'à la fin : le serveur a gardé tous les messages, y compris le résultat.

    python3 gen/file.py depose <espace> <api> <ticket.json> nom=valeur ...     (valeur @chemin = fichier à envoyer)
    python3 gen/file.py recupere <ticket.json> <sortie> [attente_max_s]        (code 0 : fichier écrit ; 3 : pas encore prêt)
    python3 gen/file.py annule <ticket.json>

Exemple (plan parlé Wan2.2-S2V) :
    python3 gen/file.py depose Wan-AI/Wan2.2-S2V /predict t04.json ref_img=@t04.jpg audio=@t04.wav resolution=720P
"""
import json, sys, time
import httpx


def depose(space, api, ticket, pairs):
    from gradio_client import Client, handle_file
    kw = {}
    for p in pairs:
        k, v = p.split("=", 1)
        kw[k] = handle_file(v[1:]) if v.startswith("@") else (None if v == "None" else json.loads(v) if v[:1] in "[{0123456789-tf" and v not in ("",) and _is_json(v) else v)
    c = Client(space, verbose=False)
    ep = c.endpoints[c._infer_fn_index(api, None)]
    names = [p["parameter_name"] for p in ep.parameters_info]
    args = [kw.get(n, p.get("parameter_default")) for n, p in zip(names, ep.parameters_info)]
    data = ep.process_input_files(*ep.insert_empty_state(*args))
    r = httpx.post(c.sse_data_url, json={"data": list(data), "fn_index": ep.fn_index, "session_hash": c.session_hash},
                   headers=c.headers, cookies=c.cookies, timeout=60)
    r.raise_for_status()
    t = {"space": space, "src": c.src, "prefix": c.api_prefix, "flux": c.sse_url, "session_hash": c.session_hash,
         "event_id": r.json()["event_id"], "fn_index": ep.fn_index, "depose": time.time(), "heure": time.strftime("%H:%M:%S")}
    json.dump(t, open(ticket, "w"), indent=1)
    print("déposé", t["event_id"], "à", t["heure"], flush=True)


def _is_json(v):
    try:
        json.loads(v)
        return True
    except ValueError:
        return False


def _files(x):
    if isinstance(x, dict):
        if x.get("url") or (x.get("path") and "meta" in x):
            yield x
        else:
            for v in x.values():
                yield from _files(v)
    elif isinstance(x, (list, tuple)):
        for v in x:
            yield from _files(v)


def recupere(ticket, out, wait=1200):
    t = json.load(open(ticket))
    t0, rank = time.time(), None
    with httpx.Client(timeout=httpx.Timeout(30, read=75)) as cl:
        with cl.stream("GET", t["flux"], params={"session_hash": t["session_hash"]}, headers={"user-agent": "gradio_client"}) as resp:
            if resp.status_code != 200:
                print("flux refusé", resp.status_code, flush=True)
                return 4
            buf = b""
            for chunk in resp.iter_bytes():
                buf += chunk
                while b"\n\n" in buf:
                    line, buf = buf.split(b"\n\n", 1)
                    line = line.decode("utf-8").strip()
                    if not line.startswith("data:"):
                        continue
                    m = json.loads(line[5:])
                    if m.get("event_id") not in (None, t["event_id"]):
                        continue
                    if m["msg"] == "estimation" and m.get("rank") != rank:
                        rank = m.get("rank")
                        print(time.strftime("%H:%M:%S"), "rang", rank, "sur", m.get("queue_size"), flush=True)
                    elif m["msg"] == "process_starts":
                        print(time.strftime("%H:%M:%S"), "calcul en cours", flush=True)
                    elif m["msg"] == "process_completed":
                        if not m.get("success"):
                            print("échec côté serveur :", json.dumps(m.get("output"))[:300], flush=True)
                            return 5
                        f = next(_files(m["output"]["data"]), None)
                        url = f.get("url") or f'{t["src"].rstrip("/")}/{t["prefix"]}file={f["path"]}'
                        with open(out, "wb") as o:
                            o.write(httpx.get(url, timeout=120, follow_redirects=True).content)
                        print("ok", out, flush=True)
                        return 0
                    elif m["msg"] in ("unexpected_error", "server_stopped"):
                        print("erreur :", json.dumps(m)[:300], flush=True)
                        return 5
                if time.time() - t0 > wait:
                    print("pas encore prêt (rang", rank, ") : on reste en ligne, couper ferait perdre la place", flush=True)
                    t0 = time.time()
    print("flux fermé sans résultat", flush=True)
    return 3


def annule(ticket):
    t = json.load(open(ticket))
    r = httpx.post(f'{t["src"].rstrip("/")}/{t["prefix"]}cancel', json={"session_hash": t["session_hash"], "fn_index": t["fn_index"], "event_id": t["event_id"]}, timeout=30)
    print("annulation", r.status_code, r.text[:120])


if __name__ == "__main__":
    mode = sys.argv[1]
    if mode == "depose":
        depose(sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5:])
    elif mode == "recupere":
        sys.exit(recupere(sys.argv[2], sys.argv[3], float(sys.argv[4]) if len(sys.argv) > 4 else 1200))
    elif mode == "annule":
        annule(sys.argv[2])
