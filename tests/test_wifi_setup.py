import socket
import sys
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))
import wifi_setup as w


class WifiSetupTest(unittest.TestCase):
    packet = w.build_packet(w.wifi_payload("AB", "12345678", "h:1", 60))

    def test_packet_bytes(self):
        self.assertEqual(self.packet.hex(), "8686001900010014000102414208313233343536373803683a31003c500d")

    def test_negative_timezone(self):
        self.assertEqual(w.encode_timezone(-60), b"\x7f\xc4")

    def test_corrupt_packet_is_rejected(self):
        with self.assertRaises(ValueError):
            w.parse_packet(self.packet[:-2] + b"\x00\x0d")

    def test_send_and_split_reply(self):
        received = []
        reply = w.build_packet(b"\x00\x01\x00UID")
        with socket.create_server(("127.0.0.1", 0)) as server:
            def serve():
                conn, _ = server.accept()
                with conn:
                    received.append(conn.recv(999))
                    conn.sendall(reply[:5])
                    conn.sendall(reply[5:])
            thread = threading.Thread(target=serve)
            thread.start()
            answer = w.send("127.0.0.1", server.getsockname()[1], self.packet, 5)
            thread.join()
        self.assertEqual(received, [self.packet])
        self.assertEqual(w.parse_packet(answer), (1, b"\x00\x01\x00UID"))


if __name__ == "__main__":
    unittest.main()
