import asyncio, json, os, sys, threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

received = []
class H(BaseHTTPRequestHandler):
    def do_POST(self):
        n = int(self.headers["Content-Length"]); received.append((self.headers.get("Authorization"), json.loads(self.rfile.read(n))))
        self.send_response(200); self.end_headers(); self.wfile.write(b"ok")
    def log_message(self,*a): pass
srv = HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()

cfg = {"telegram_bot_token": "<placeholder>", "webhook_url": f"http://127.0.0.1:{srv.server_port}/hook",
       "webhook_bearer_token": "SECRET123"}
open("/tmp/cm_cfg.json","w").write(json.dumps(cfg))

async def main():
    params = StdioServerParameters(command=sys.executable, args=[str(__import__("pathlib").Path(__file__).resolve().parents[1] / "server.py")],
                                   env={**os.environ, "CALL_ME_CONFIG": "/tmp/cm_cfg.json", "NO_PROXY": "127.0.0.1"})
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            tools = await s.list_tools()
            for t in tools.tools: print("TOOL:", t.name, json.dumps((getattr(t,"input_schema",None) or t.inputSchema)["properties"]))
            res = await s.call_tool("call_me", {"message": "Salom, test!", "voice_call": True})
            print("RESULT:\n" + res.content[0].text)
asyncio.run(main())
print("WEBHOOK GOT:", received)
