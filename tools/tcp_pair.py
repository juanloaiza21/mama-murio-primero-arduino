#!/usr/bin/env python3
"""Par de «puertos serial» virtuales por TCP, para Windows sin com0com ni socat.

Acepta conexiones en 127.0.0.1:<puerto> y reenvía lo que manda cada cliente a todos los demás
(con dos clientes, el simulador y la máquina de estados, es un cable cruzado).
Los dos programas se conectan con la URL de pyserial `socket://127.0.0.1:<puerto>`:

    python tools/tcp_pair.py                                         # terminal 1
    python simulator/papa_sim.py --port socket://127.0.0.1:7777 ...  # terminal 2
    python touchdesigner/tools/headless.py --port socket://127.0.0.1:7777   # terminal 3

Un cliente puede desconectarse y volver a conectarse (como al desenchufar el USB).
"""
import argparse
import selectors
import socket


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--port', type=int, default=7777)
    args = ap.parse_args()

    sel = selectors.DefaultSelector()
    srv = socket.socket()
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(('127.0.0.1', args.port))
    srv.listen()
    srv.setblocking(False)
    sel.register(srv, selectors.EVENT_READ, 'srv')
    clients = []
    print('Cable virtual en socket://127.0.0.1:%d (Ctrl+C para salir)' % args.port, flush=True)
    try:
        while True:
            for key, _ in sel.select():
                if key.data == 'srv':
                    c, _addr = srv.accept()
                    c.setblocking(False)
                    c.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                    clients.append(c)
                    sel.register(c, selectors.EVENT_READ, 'cli')
                    print('cliente conectado (%d)' % len(clients), flush=True)
                    continue
                c = key.fileobj
                try:
                    data = c.recv(4096)
                except OSError:
                    data = b''
                if not data:
                    sel.unregister(c)
                    clients.remove(c)
                    c.close()
                    print('cliente desconectado (%d)' % len(clients), flush=True)
                    continue
                for other in clients:
                    if other is not c:
                        try:
                            other.send(data)
                        except OSError:
                            pass
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
