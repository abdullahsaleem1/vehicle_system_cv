# IVVSP marketing site

A static site in English (`/`) and Urdu (`/ur/`) with a transparency page. It needs Node 18 or later and no packages.

    set PORTAL_URL=https://app.example.com
    set API_URL=https://api.example.com/api/v1
    set SITE_URL=https://www.example.com
    node build.mjs

The result is in `dist/`; any web server can host it. Without the variables it links to a citizen portal on port 5210
and an API on port 8080 of this computer. Add the site's address to the API's `IVVSP_CORS_ORIGINS`.

- Words: `content/en.mjs` and `content/ur.mjs`. Claude wrote the Urdu, so an Urdu speaker should check it before it goes public.
- Pictures: `public/img` holds screenshots of the real console and app, filled with seed data. Do not use screenshots of real plates.
- Figures: the accuracy numbers come from `services/vision/tools/eval_vehicle_rear.py`. Change them when the reader changes.
- The demo form posts to `/public/demo-requests`. The platform owner reads requests under Contact Requests in the console.
- Fonts: Overpass and Noto Nastaliq Urdu, both under the SIL Open Font License (texts in `public/fonts`).

## Citizen portal

The portal is the web build of the citizen app (`FYP/IVVSP`):

    set EXPO_PUBLIC_API_URL=https://api.example.com/api/v1
    npx expo export -p web --output-dir dist-web

Host `dist-web` so that unknown paths return `index.html`, otherwise links such as `/register` fail.
