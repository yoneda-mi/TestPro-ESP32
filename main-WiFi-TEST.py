# main.py
import uasyncio as asyncio

########################
# APモードでは動いたがSTAでは動作せず
# boot.pyの変更も必要
########################


PORT = 8080

HTML = """\
<!doctype html><html lang="ja"><meta charset="utf-8">
<title>ESP32 AP+STA</title>
<body>
<h2>ESP32 MicroPython AP+STA</h2>
<p>アクセス元: {client}</p>
<p>リクエストパス: {path}</p>
</body></html>
"""

async def handle_client(reader, writer):
    try:
        line = await reader.readline()
        if not line:
            await writer.aclose(); return

        parts = line.decode().split()
        path = parts[1] if len(parts) >= 2 else "/"

        # ヘッダを読み飛ばす
        while True:
            h = await reader.readline()
            if not h or h == b"\r\n":
                break

        if path == "/favicon.ico":
            await writer.awrite("HTTP/1.1 204 No Content\r\n\r\n")
            await writer.aclose()
            return

        peer = writer.get_extra_info("peername")
        client = peer[0] if peer else "unknown"

        body = HTML.format(client=client, path=path)
        header = "HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\n\r\n"
        await writer.awrite(header + body)
        await writer.aclose()
    except Exception as e:
        print("Error:", e)
        try:
            await writer.aclose()
        except:
            pass

async def main():
    server = await asyncio.start_server(handle_client, "0.0.0.0", PORT)
    print(f"[HTTP] Listening on 0.0.0.0:{PORT}")
    # MicroPythonでは明示的なループが必要
    while True:
        await asyncio.sleep(1)

asyncio.run(main())
