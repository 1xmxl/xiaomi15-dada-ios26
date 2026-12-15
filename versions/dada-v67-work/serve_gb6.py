import http.server, socketserver, time, os
os.chdir(r"F:\dada-v67-work")
class H(http.server.SimpleHTTPRequestHandler):
    def log_message(self, fmt, *args):
        with open("http_gb6.log", "a", encoding="utf-8") as f:
            f.write(f'{time.strftime("%H:%M:%S")} {self.address_string()} ' + (fmt % args) + "\n")
socketserver.TCPServer.allow_reuse_address = True
srv = socketserver.TCPServer(("0.0.0.0", 18899), H)
srv.timeout = 1.0
t0 = time.time()
with open("http_gb6.log", "w", encoding="utf-8") as f:
    f.write(f'{time.strftime("%H:%M:%S")} LISTENING 0.0.0.0:18899\n')
while time.time() - t0 < 600:
    srv.handle_request()
srv.server_close()
