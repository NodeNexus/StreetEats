"""Starts StreetEats:  python app.py  or, to look around in a made-up market first:  python app.py --sample"""
import argparse
import socket

from waitress import serve

from streeteats import create_app, sample

if __name__ == "__main__":
    options = argparse.ArgumentParser(description="Starts StreetEats.")
    options.add_argument("--sample", action="store_true", help="a made-up market to try everything, apart from your own data and new at every start")
    options.add_argument("--host", default="127.0.0.1", help="0.0.0.0 makes it reachable for other devices (default: only this computer)")
    options.add_argument("--port", type=int, default=8000)
    chosen = options.parse_args()
    app = create_app(made_up=chosen.sample)
    name = {"127.0.0.1": "localhost", "0.0.0.0": socket.gethostname()}.get(chosen.host, chosen.host)
    print(f"StreetEats runs on http://{name}:{chosen.port} (stop with Ctrl+C)", flush=True)
    if chosen.sample:
        print(f"Log in as a stall with 0000000001 or as a supplier with 0000000011, password {sample.PASSWORD}", flush=True)
    serve(app, host=chosen.host, port=chosen.port, threads=8, ident=None)
