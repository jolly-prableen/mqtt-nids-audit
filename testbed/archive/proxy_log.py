import asyncio, csv, os, random, time

LISTEN_HOST, LISTEN_PORT = "127.0.0.1", 1884
BROKER_HOST, BROKER_PORT = "127.0.0.1", 1883
DELAY_MS_MAX = 50  # 0 = baseline, 50 = in-dist, 150 = OOD
OUT_CSV = r"captures\attack_50ms_packets.csv"

os.makedirs("captures", exist_ok=True)
write_header = not os.path.exists(OUT_CSV)
csv_file = open(OUT_CSV, "a", newline="")
writer = csv.writer(csv_file)
if write_header:
    writer.writerow(["timestamp", "direction", "length_bytes", "delay_ms_applied"])

async def pipe(reader, writer_sock, direction, add_delay=False):
    try:
        while data := await reader.read(4096):
            delay_ms = 0.0
            if add_delay and DELAY_MS_MAX > 0:
                delay_ms = random.uniform(0, DELAY_MS_MAX)
                await asyncio.sleep(delay_ms / 1000.0)
            writer.writerow([f"{time.time():.6f}", direction, len(data), f"{delay_ms:.3f}"])
            csv_file.flush()
            writer_sock.write(data)
            await writer_sock.drain()
    except (ConnectionResetError, BrokenPipeError):
        pass
    finally:
        writer_sock.close()

async def handle_client(c_reader, c_writer):
    b_reader, b_writer = await asyncio.open_connection(BROKER_HOST, BROKER_PORT)
    await asyncio.gather(
        pipe(c_reader, b_writer, "c2s", add_delay=True),
        pipe(b_reader, c_writer, "s2c", add_delay=False),
    )

async def main():
    server = await asyncio.start_server(handle_client, LISTEN_HOST, LISTEN_PORT)
    print(f"Proxy logging to {OUT_CSV} (max delay: {DELAY_MS_MAX}ms)")
    async with server:
        await server.serve_forever()

asyncio.run(main())
