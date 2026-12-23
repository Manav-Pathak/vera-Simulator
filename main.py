import errno
import socket

import uvicorn


def main():
    host = "127.0.0.1"
    port = 8000
    with socket.socket() as probe:
        try:
            probe.bind((host, port))
        except OSError as error:
            if error.errno != errno.EADDRINUSE:
                raise
            port = 8001
            print("Port 8000 is busy. Using http://127.0.0.1:8001 instead.")
    uvicorn.run("vera.main:app", host=host, port=port, reload=True)


if __name__ == "__main__":
    main()
