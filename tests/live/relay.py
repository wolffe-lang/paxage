"""One QEMU guestfwd connection to the test's loopback TLS listener."""
import os
import select
import socket
import sys


def relay(port):
    with socket.create_connection(('127.0.0.1', port), timeout=5) as peer:
        peer.settimeout(None)
        while True:
            readable, _, _ = select.select([0, peer], [], [], 300)
            if not readable:
                raise TimeoutError('idle test relay')
            if peer in readable:
                data = peer.recv(65536)
                if not data:
                    return
                sys.stdout.buffer.write(data)
                sys.stdout.buffer.flush()
            if 0 in readable:
                data = os.read(0, 65536)
                if not data:
                    return
                peer.sendall(data)


if __name__ == '__main__':
    relay(int(sys.argv[1]))
