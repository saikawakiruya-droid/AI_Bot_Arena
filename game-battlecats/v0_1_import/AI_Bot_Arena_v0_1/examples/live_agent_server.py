"""Example live agent endpoint. Replace choose_action with your AI model/agent call."""
import json
from http.server import BaseHTTPRequestHandler,HTTPServer

class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        if self.path!='/decide': self.send_error(404); return
        length=int(self.headers.get('Content-Length','0'))
        if length>65536: self.send_error(413); return
        try:
            obs=json.loads(self.rfile.read(length))
            # Replace this deterministic policy with a model call or external agent.
            action=({'action':'spawn','unit':'archer'} if len(obs['enemies'])>=2 and obs['money']>=150
                    else {'action':'spawn','unit':'swordsman'} if obs['money']>=50 else {'action':'wait'})
            body=json.dumps(action).encode()
            self.send_response(200); self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
        except (ValueError,KeyError): self.send_error(400)

if __name__=='__main__':
    print('Listening on http://127.0.0.1:8765/decide')
    HTTPServer(('127.0.0.1',8765),Handler).serve_forever()
