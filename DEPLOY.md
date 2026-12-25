# Put MedImaging on the web (about 10 minutes, free)

These steps use **Render** (render.com) with **GitHub**. No coding needed, only copy and click.

## 1. Put the project on GitHub
1. Create a free account at github.com, then click **New repository**. Name it `medimaging`, choose **Private**, and create it.
2. On the new repository page click **uploading an existing file**.
3. Unzip `medimaging.zip` on your computer. Open the `medimaging` folder and drag **everything inside it** into the GitHub page (including `Dockerfile`, `render.yaml`, `run.py` and the `backend`, `frontend`, `ai_service`, `common` folders).
4. Click **Commit changes**. Check that `Dockerfile` appears at the top level of the repository, not inside another folder.

## 2. Deploy on Render
1. Create a free account at render.com and choose **Sign in with GitHub**.
2. Click **New +**, then **Blueprint**, and pick your `medimaging` repository. Render reads `render.yaml`.
3. Click **Apply**. The first build takes 3 to 6 minutes.
4. When it says **Live**, open the address shown at the top, which looks like `https://medimaging-xxxx.onrender.com`. Sign in with `patient@demo.local` and `Demo#12345`.

If the Blueprint option does not appear, use **New +**, then **Web Service**, pick the repository, set **Runtime** to **Docker**, add the environment variable `MEDIMAGING_HTTPS` = `1`, and set the **Health Check Path** to `/api/health`.

## What to know about the free plan
- **It sleeps after about 15 minutes without visitors.** The first visit afterwards takes up to a minute to wake it.
- **Data is not kept.** Free instances have no permanent disk, so accounts and cases you create are erased whenever the app restarts or sleeps. The demo accounts come back every time. For permanent data, add a paid Render **Disk** mounted at `/data`.
- **Anyone with the link can use it.** The demo password is public. For anything beyond a private demo, set the environment variable `MEDIMAGING_SEED_DEMO` to `0` in Render (Environment tab) so the demo accounts are not created, and share the link only with people you trust.

## Nearby healthcare search (free, nothing to set up)
It uses OpenStreetMap (search) and OpenFreeMap (map tiles). There is **no API key, no account and no billing**.
Because those services are free and run by volunteers, a search can take up to a minute, and very heavy use may be
slowed down. Result cards also have plain "Open in Google Maps" links, which are ordinary web links and cost nothing.

## Do not use real patient data
This is an unaudited research prototype. Files are stored unencrypted on the host's disk. Upload only synthetic or properly anonymized images.

## Other hosts
The project includes a standard `Dockerfile` and listens on the `PORT` that the host provides, so it also works on Railway, Fly.io, Google Cloud Run and similar services. Set `MEDIMAGING_HTTPS=1` on any host that serves it over HTTPS. This is untested outside the local simulation described below.

## Verification status
Checked: the app starts with `PORT` set, binds to all interfaces, answers the `/api/health` check, and runs both the web app and the AI service. The 7 automated tests pass.
Not checked: the Docker image build and an actual Render deployment, because neither could be run where this was built. If the build fails, send me the error text from Render's **Logs** tab.


## Website priority review

Physicians can flag cases for priority review in the case workspace. The Priority Review page shows flagged cases. These are workflow flags only, not automated clinical triage. AI urgency classification remains unavailable until an evaluated model is integrated.
