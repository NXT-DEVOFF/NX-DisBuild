"""Tests hors ligne de la vérification des mises à jour (GitHub Releases simulé en local).

Couvre : lecture et comparaison des versions, lecture de la réponse de l'API GitHub Releases,
requêtes HTTP réelles vers un faux serveur local (succès, 404, 403, 500, réponse illisible),
comparaison avec la version installée et erreur réseau.
"""
import json
import os
import socket
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from core import updates  # noqa: E402

RELEASE = {
    "tag_name": "v1.2.3",
    "name": "NX-DisBuild v1.2.3",
    "html_url": "https://github.com/NXT-DEVOFF/NX-DisBuild/releases/tag/v1.2.3",
    "published_at": "2026-12-30T10:00:00Z",
    "body": "Nouveautés : vérification des mises à jour.",
}
BETA = {
    "tag_name": "v2.0.0-beta.1",
    "name": "NX-DisBuild v2.0.0-beta.1",
    "html_url": "https://github.com/NXT-DEVOFF/NX-DisBuild/releases/tag/v2.0.0-beta.1",
    "published_at": "2026-12-30T10:00:00Z",
    "body": "",
}

SEEN_HEADERS: dict[str, str] = {}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_args):  # silence
        pass

    def _send(self, status: int, body: bytes, content_type: str = "application/json") -> None:
        SEEN_HEADERS.update({k.lower(): v for k, v in self.headers.items()})
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/releases/latest":
            self._send(200, json.dumps(RELEASE).encode("utf-8"))
        elif self.path == "/releases/beta":
            self._send(200, json.dumps(BETA).encode("utf-8"))
        elif self.path == "/absent":
            self._send(404, b'{"message": "Not Found"}')
        elif self.path == "/limited":
            self._send(403, b'{"message": "API rate limit exceeded"}')
        elif self.path == "/broken":
            self._send(500, b'{"message": "boom"}')
        elif self.path == "/invalid":
            self._send(200, b"pas du json", "text/plain")
        elif self.path == "/badpayload":
            self._send(200, b'{"tag_name": "invalide"}')
        else:
            self._send(404, b"{}")


def _check(cond, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def main() -> int:
    import requests

    # 1. Lecture et comparaison des versions
    _check(updates.parse_version("v1.2.3") == ((1, 2, 3), ""), "parse v1.2.3")
    _check(updates.parse_version("1.2") == ((1, 2), ""), "parse 1.2")
    _check(updates.parse_version("1.0.0-beta.1") == ((1, 0, 0), "beta.1"), "parse pré-version")
    _check(updates.parse_version("1.0.0+build5") == ((1, 0, 0), ""), "parse métadonnées")
    _check(updates.parse_version("n'importe quoi") is None, "parse invalide")
    _check(updates.parse_version("") is None, "parse vide")
    _check(updates.parse_version(None) is None, "parse None")
    _check(updates.compare_versions("1.0.0", "v1.0.0") == 0, "compare égales")
    _check(updates.compare_versions("1.2.0", "1.10.0") == -1, "compare 1.2 < 1.10")
    _check(updates.compare_versions("2.0.0", "1.9.9") == 1, "compare 2.0 > 1.9")
    _check(updates.compare_versions("1.0", "1.0.0") == 0, "compare 1.0 = 1.0.0")
    _check(updates.compare_versions("1.0.0-beta.2", "1.0.0-beta.10") == -1, "compare beta.2 < beta.10")
    _check(updates.compare_versions("1.0.0", "1.0.0-beta.1") == 1, "compare finale > pré-version")
    _check(updates.compare_versions("1.0.0-alpha", "1.0.0-beta") == -1, "compare alpha < beta")
    _check(updates.compare_versions("1.0.0", "illisible") is None, "compare invalide")
    _check(updates.is_newer("v1.1.0", "1.0.0"), "is_newer 1.1.0 > 1.0.0")
    _check(not updates.is_newer("v1.0.0", "1.0.0"), "is_newer même version")
    _check(not updates.is_newer("v0.9.0", "1.0.0"), "is_newer version plus ancienne")
    print("[1] lecture et comparaison des versions : OK")

    # 2. Lecture de la réponse de l'API GitHub Releases
    rel = updates.release_from_payload(RELEASE)
    _check(rel["tag"] == "v1.2.3" and rel["version"] == "1.2.3", rel)
    _check(rel["url"].endswith("/releases/tag/v1.2.3"), rel)
    _check("vérification des mises à jour" in rel["notes"], rel)
    _check(len(rel["published_at"]) == 19 and "T" not in rel["published_at"] and "Z" not in rel["published_at"], rel)
    rel2 = updates.release_from_payload(dict(RELEASE, html_url=""))
    _check(rel2["url"] == "https://github.com/NXT-DEVOFF/NX-DisBuild/releases/tag/v1.2.3", rel2["url"])
    rel3 = updates.release_from_payload(dict(RELEASE, html_url="http://insecure.invalid/x"))
    _check(rel3["url"].startswith("https://github.com/"), rel3["url"])
    rel4 = updates.release_from_payload(BETA)
    _check(rel4["version"] == "2.0.0-beta.1" and rel4["url"].endswith("/releases/tag/v2.0.0-beta.1"), rel4)
    _check(updates.release_from_payload(dict(RELEASE, published_at="pas une date"))["published_at"] == "", "date invalide")
    for bad in ({"tag_name": "invalide"}, {"tag_name": ""}, {}, [], "texte", None):
        try:
            updates.release_from_payload(bad)
            raise AssertionError(f"réponse GitHub invalide acceptée : {bad!r}")
        except updates.UpdateError:
            pass
    print("[2] réponse de l'API GitHub Releases : OK")

    # 3. Requêtes HTTP réelles vers le faux serveur local
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    base = f"http://127.0.0.1:{server.server_address[1]}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    session = requests.Session()
    session.trust_env = False  # ignore les variables de proxy du poste
    try:
        def local_fetch(api_url, timeout):
            return updates.fetch_latest_release(api_url, timeout, session)

        try:
            live = updates.fetch_latest_release(api_url=base + "/releases/latest", timeout=5, session=session)
        except updates.UpdateError as exc:
            raise AssertionError(f"API locale refusée : {exc}") from exc
        _check(live["version"] == "1.2.3" and live["url"].endswith("/releases/tag/v1.2.3"), live)
        _check(SEEN_HEADERS.get("accept", "").startswith("application/vnd.github"), SEEN_HEADERS)
        _check(SEEN_HEADERS.get("user-agent", "").startswith("NX-DisBuild/"), SEEN_HEADERS)
        for path, expected in (("/absent", "Aucune version"), ("/limited", "limite"), ("/broken", "HTTP 500"),
                               ("/invalid", "illisible"), ("/badpayload", "illisible")):
            try:
                updates.fetch_latest_release(api_url=base + path, timeout=5, session=session)
                raise AssertionError(f"réponse {path} acceptée à tort")
            except updates.UpdateError as exc:
                _check(expected.lower() in str(exc).lower(), f"{path} : {exc}")
        res_new = updates.check_for_update(current="1.0.0", api_url=base + "/releases/latest", timeout=5, fetch=local_fetch)
        _check(res_new["available"] and res_new["version"] == "1.2.3" and res_new["current"] == "1.0.0", res_new)
        _check(res_new["url"].endswith("/releases/tag/v1.2.3") and "mises à jour" in res_new["notes"], res_new)
        res_same = updates.check_for_update(current="1.2.3", api_url=base + "/releases/latest", timeout=5, fetch=local_fetch)
        _check(not res_same["available"], res_same)
        res_old = updates.check_for_update(current="2.0.0", api_url=base + "/releases/latest", timeout=5, fetch=local_fetch)
        _check(not res_old["available"], res_old)
        res_beta = updates.check_for_update(current="1.2.3", api_url=base + "/releases/beta", timeout=5, fetch=local_fetch)
        _check(res_beta["available"] and res_beta["version"] == "2.0.0-beta.1", res_beta)
        res_beta_same = updates.check_for_update(current="2.0.0", api_url=base + "/releases/beta", timeout=5, fetch=local_fetch)
        _check(not res_beta_same["available"], res_beta_same)
        try:
            updates.check_for_update(current="illisible", api_url=base + "/releases/latest", timeout=5, fetch=local_fetch)
            raise AssertionError("version installée illisible acceptée")
        except updates.UpdateError as exc:
            _check("illisible" in str(exc).lower(), str(exc))
        print("[3] requêtes HTTP vers l'API locale (succès, 404, 403, 500, réponse illisible, comparaison) : OK")
    finally:
        server.shutdown()
        server.server_close()

    # 4. Erreur réseau : port fermé
    dead = _free_port()
    try:
        updates.fetch_latest_release(api_url=f"http://127.0.0.1:{dead}/releases/latest", timeout=3, session=session)
        raise AssertionError("port fermé accepté")
    except updates.UpdateError as exc:
        _check("connexion à github impossible" in str(exc).lower(), str(exc))
    print("[4] erreur réseau (port fermé) : OK")
    print("UPDATES TEST OK")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except AssertionError as exc:
        print("UPDATES TEST ÉCHEC :", exc)
        sys.exit(1)
