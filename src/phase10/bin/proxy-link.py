import asyncio

async def handle(reader, writer):
    remote, peer = await asyncio.open_unix_connection('/egress/proxy.sock')
    async def relay(src,dst):
        while chunk := await src.read(65536):
            dst.write(chunk)
            await dst.drain()
        dst.write_eof()
    try:
        async with asyncio.timeout(20):
            async with asyncio.TaskGroup() as group:
                group.create_task(relay(reader,peer))
                group.create_task(relay(remote,writer))
    finally:
        peer.close()
        writer.close()

async def main():
    server = await asyncio.start_server(handle,'127.0.0.1',8870)
    async with server:
        await server.serve_forever()

asyncio.run(main())
