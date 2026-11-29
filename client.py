import socket
import threading
from protocol import PORT, DISCONNECT_MESSAGE, send_msg, recv_msg
from dotenv import load_dotenv
import os

load_dotenv()
os.system("")

SERVER = os.getenv('SERVER')
ADDR = (SERVER, PORT)


client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
client.connect(ADDR)


def receive_loop():
    while True:
        try:
            msg = recv_msg(client)
        except OSError:
            break
        if msg is None:
            print("[DISCONNECTED FROM THE SERVER] Press Enter to exit.")
            break
        print(msg)


username = input("Podaj nick: ")
send_msg(client, username)

receiver = threading.Thread(target=receive_loop, daemon=True)
receiver.start()

print("Write messages, /quit to leave.\n")
while True:
    try:
        msg = input()
    except (EOFError, KeyboardInterrupt):
        msg = "/quit"
    print("\033[F\033[K", end="")

    if not receiver.is_alive():
        break

    try:
        if msg == "/quit":
            send_msg(client, DISCONNECT_MESSAGE)
            break
        if msg:
            send_msg(client, msg)
    except OSError:
        print("[CONNECTION LOST]")
        break

client.close()
