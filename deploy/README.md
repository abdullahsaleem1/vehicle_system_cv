# Running the platform on one server

One computer runs the database, the API, the three websites and, if you like, the camera programs. You need Docker with Compose,
Python 3 and Git LFS (`git lfs pull` fetches the plate models).

## On your own computer

```
python deploy/setup.py
docker compose -f deploy/compose.yaml up -d --build
python deploy/check.py
docker compose -f deploy/compose.yaml exec api python scripts/seed.py --print
```

| Address | For |
|---|---|
| https://localhost | the public site |
| https://app.localhost | residents |
| https://console.localhost | staff |
| https://api.localhost/docs | the API |

The browser warns about the certificate, because this server made it itself. Accept it once for each address. The API address
matters most: until you have opened https://api.localhost/docs and accepted it there, the other pages cannot load anything.
Sign-in codes are shown on the page instead of being emailed.

`seed.py --print` fills in the invented town and shows the demo passwords once. Leave it out on a real server.

## On a real server

Without cameras, a small server with 2 processor cores, 4 GB of memory and 40 GB of disk is enough to start with.

1. Point four names at the server: `example.com`, `app.example.com`, `console.example.com` and `api.example.com`. Open ports 80
   and 443.
2. Write the settings. The mail account sends the sign-in codes; for Gmail, use an app password.

   ```
   python deploy/setup.py --domain example.com --email you@example.com --smtp-host smtp.gmail.com --smtp-user you@gmail.com
   ```

3. Start it, check it, and make the first account:

   ```
   docker compose -f deploy/compose.yaml up -d --build
   python deploy/check.py
   docker compose -f deploy/compose.yaml exec api python scripts/create_admin.py --email you@example.com --name "Your Name"
   ```

Certificates come from Let's Encrypt and renew themselves. For a name that exists only on your own network, add `--private`.

**Keep a copy of `deploy/.env` somewhere else.** It holds the key that personal data is encrypted with. Without it, a backup
cannot be read. `setup.py` never overwrites it.

## Cameras

1. In the console, open Zones & Devices, choose the camera and make a device key for it. The camera's stream address is
   stored there too.
2. Put the key in `deploy/cameras/cameras.txt`, one camera on each line. To try it without a camera, put a video in the same folder:

   ```
   ivd_3kf...                                                        # Gate 1 entry, from its own stream
   ivd_9sd...  --source /cameras/gate2.mp4 --loop --realtime         # Gate 2, from a file
   ```

3. Start the programs. The first build downloads about 3 GB.

   ```
   docker compose -f deploy/compose.yaml --profile cameras up -d --build
   ```

After changing `cameras.txt`, run `docker compose -f deploy/compose.yaml restart cameras`.

One camera uses about 2 GB of memory and, on four processor cores without a graphics card, handles 4 to 7 pictures a second. That is
enough for a gate, where vehicles stop or slow down. For more cameras use an NVIDIA card (see the top of `vision.Dockerfile`), or
run each camera's program on a small computer at its gate, with only the API's address and its device key:

```
cd services/vision
IVVSP_API_URL=https://api.example.com IVVSP_INGEST_TOKEN=ivd_3kf... python -m ivvsp_vision.edge
```

A gate computer keeps its events while the network is down and sends them afterwards. In a test it held 72 hours of them, 6,000
vehicles, in 0.7 GB. One server takes at most nine cameras of its own; gate computers do not count.

## Backups

The API writes one every day and keeps seven. Copy them off the server:

```
docker compose -f deploy/compose.yaml cp api:/data/backups ./backups
docker compose -f deploy/compose.yaml cp api:/data/media ./media
```

To put one back, on this server or a new one with the same `deploy/.env`:

```
docker compose -f deploy/compose.yaml stop api
docker compose -f deploy/compose.yaml cp backups/ivvsp_20270101_020000.dump db:/tmp/ivvsp.dump
docker compose -f deploy/compose.yaml exec db pg_restore -U ivvsp -d ivvsp --clean --if-exists /tmp/ivvsp.dump
docker compose -f deploy/compose.yaml start api
```

## Updating, and when something is wrong

```
git pull && docker compose -f deploy/compose.yaml up -d --build      # new columns are added by the setup step
docker compose -f deploy/compose.yaml ps                             # what is running
docker compose -f deploy/compose.yaml logs --tail 100 api            # or web, db, cameras
```

"Address already in use" means that another web server has port 80 or 443. On Windows that is often IIS: stop it with `iisreset /stop`.

`docker compose down` keeps the data. `down -v` deletes all of it.
