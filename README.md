# IVVSP: vehicle security for gated towns

Cameras at the gates read plates and describe vehicles, the control room gets alerts, guards check visitors in, and residents
report problems from a website or an app and follow what happens to them. Final year project F25-37, University of Lahore.

## See it running

With [Docker](https://docs.docker.com/get-docker/), Python 3 and Git LFS:

```
git lfs install
git clone https://github.com/abdullahsaleem1/vehicle_system_cv.git
cd vehicle_system_cv
python deploy/setup.py
docker compose -f deploy/compose.yaml up -d --build
docker compose -f deploy/compose.yaml exec api python scripts/seed.py --print
```

The last command fills in an invented town and prints its demo accounts. Then open https://localhost (the public site),
https://console.localhost (staff) and https://app.localhost (residents). Cameras, a real server and backups are in
[deploy/README.md](deploy/README.md).

## What is where

| Folder | What it is |
|---|---|
| `services/api` | The API: FastAPI and PostgreSQL. Roles, gates, passes, cases, alerts, reports, the audit trail |
| `services/vision` | The camera programs: finds and follows vehicles, reads plates, colour, body and make, and keeps events while the network is down |
| `model2_behavior` | Vehicle detection and behaviour rules used by the camera programs |
| `web-dashboard` | The staff console (React) |
| `FYP/IVVSP` | The residents' app (Expo), in English and Urdu. Its web build is the residents' website |
| `marketing-site` | The public site, in English and Urdu |
| `deploy` | One server with everything on it |
| `docs/api` | [Integration guide](docs/api/INTEGRATION.md) and the API contract |
| `docs/report` | The final report, its figures and every measured result |
| `plate_detection`, `ocr_integration`, `web_app`, `attribute_recognition` | How the plate model was trained and tried on photos: [docs/plate_reader.md](docs/plate_reader.md) |

`FYP/IVVSP_backend` is the first backend (Node). Nothing uses it any more.

## Working on it

Section 7 of the [integration guide](docs/api/INTEGRATION.md#7-running-the-backend-backend-laptop) starts the API without Docker.
Then, in each folder:

```
cd services/api     && python -m pytest          # needs PostgreSQL
cd services/vision  && python -m pytest
cd web-dashboard    && npm install && npm run dev
cd FYP/IVVSP        && npm install && npx expo start
```

Every pull request runs the API tests, builds the three sites and starts the whole server once
(`.github/workflows/checks.yml`). The camera programs are tested by hand, because their models are large.

## Data and credits

The registry, the town and its people are invented. Test footage and pictures come from
[Vehicle-Rear](https://github.com/icarofua/vehicle-rear) and from Mohsin Ali's pictures of vehicles in Karachi
(CC BY 4.0, [doi 10.17632/hj3vvx5946.1](https://doi.org/10.17632/hj3vvx5946.1)). The plate detector was first trained on the Roboflow
set `license-plate-recognition-rxg4e` (CC BY 4.0).
