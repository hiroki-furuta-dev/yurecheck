import urllib.request

from yurecheck.rating import serve
from yurecheck.rating.serve import Sitting


def films(sitting: Sitting) -> list[object]:
    server = serve.server(sitting, 0)
    home = f"http://127.0.0.1:{server.server_port}"
    found: list[object] = []
    for name in sitting.videos:
        with urllib.request.urlopen(f"{home}/video/{name}", timeout=10) as reply:
            found.append(reply.read())
    return found
