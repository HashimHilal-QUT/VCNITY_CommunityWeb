# Run VCNITY locally

Students can clone this repository, change the code and run the API and website on
their own computer without creating an Azure account or connecting to shared
production data.

The app supports Azure Tables or MongoDB for database records. Images can use
Azure Blob Storage, MongoDB GridFS, or a local filesystem. You can also provide
an external image URL or a static image committed alongside the website, which
does not need an upload-storage service. These choices are independent of where
the website is hosted.

## 1. Download the code and install dependencies

Install Python 3.12 and Node.js with npm, then clone the repository:

    git clone https://github.com/HashimHilal-QUT/VCNITY_CommunityWeb.git
    cd VCNITY_CommunityWeb

Create a Python virtual environment and install the development requirements.
These install the Azure SDK and MongoDB driver used by the app:

**macOS/Linux**

    python3 -m venv .venv
    source .venv/bin/activate
    python -m pip install -r requirements-dev.txt

**Windows PowerShell**

    py -3.12 -m venv .venv
    .\.venv\Scripts\Activate.ps1
    python -m pip install -r requirements-dev.txt

## 2. Choose a database for local development

### Azure Tables with Azurite

Install [Azurite](https://learn.microsoft.com/azure/storage/common/storage-install-azurite)
once:

    npm install -g azurite

From the repository root, start the emulator and leave this terminal open:

    azurite --location .azurite

Azurite listens on localhost ports 10000 (Blob), 10001 (Queue) and 10002
(Table). The app uses Blob and Table. Its local data is saved under `.azurite/`.
Azurite's Table service is in preview and is intended here for development and
testing, not production.

### MongoDB

Instead of Azurite, install and start MongoDB locally, or use a MongoDB Atlas
database. The app and its images can then use MongoDB without an Azure account
or Azure connection string. The MongoDB driver is installed with the Python
requirements; MongoDB Server is a separate service.

MongoDB stores each app table in a collection with the same name (for example,
`UserAccounts` and `Events`). Selecting MongoDB does not copy or migrate data
from Azure; each backend has its own separate records.

## 3. Create a local administrator and run the app

In a second terminal, go to the repository root and activate the same virtual
environment. Select one of these configurations in that terminal. Use the
environment variables for both the admin bootstrap and the API process.

**Azure Tables with Azurite — macOS/Linux**

    export AZURE_STORAGE_CONNECTION_STRING='DefaultEndpointsProtocol=http;AccountName=devstoreaccount1;AccountKey=Eby8vdM02xNOcqFlqUwJPLlmEtlCDXJ1OUzFT50uSRZ6IFsuFq2UVErCz4I6tq/K1SZFPTOtr/KBHBeksoGMGw==;BlobEndpoint=http://127.0.0.1:10000/devstoreaccount1;QueueEndpoint=http://127.0.0.1:10001/devstoreaccount1;TableEndpoint=http://127.0.0.1:10002/devstoreaccount1;'
    export STORAGE_BACKEND=azure
    export COMMUNITY_ID=VCNITY

**Azure Tables with Azurite — Windows PowerShell**

    $env:AZURE_STORAGE_CONNECTION_STRING = "DefaultEndpointsProtocol=http;AccountName=devstoreaccount1;AccountKey=Eby8vdM02xNOcqFlqUwJPLlmEtlCDXJ1OUzFT50uSRZ6IFsuFq2UVErCz4I6tq/K1SZFPTOtr/KBHBeksoGMGw==;BlobEndpoint=http://127.0.0.1:10000/devstoreaccount1;QueueEndpoint=http://127.0.0.1:10001/devstoreaccount1;TableEndpoint=http://127.0.0.1:10002/devstoreaccount1;"
    $env:STORAGE_BACKEND = "azure"
    $env:COMMUNITY_ID = "VCNITY"

**MongoDB — macOS/Linux**

    export STORAGE_BACKEND=mongodb
    export MONGODB_URI='mongodb://127.0.0.1:27017'
    export MONGODB_DATABASE=vcnity
    export COMMUNITY_ID=VCNITY

**MongoDB — Windows PowerShell**

    $env:STORAGE_BACKEND = "mongodb"
    $env:MONGODB_URI = "mongodb://127.0.0.1:27017"
    $env:MONGODB_DATABASE = "vcnity"
    $env:COMMUNITY_ID = "VCNITY"

For MongoDB Atlas, use the connection URI supplied by Atlas instead of the
localhost URI and keep it private. MongoDB is selected explicitly; Azure remains
the default if `STORAGE_BACKEND` is not set. `MONGODB_DATABASE` defaults to
`vcnity`. When MongoDB is selected, image uploads also default to MongoDB GridFS.

Create an administrator and start the FastAPI app:

    python scripts/seed_vcnity_admin.py
    uvicorn app:app --reload

Choose a local administrator email, name and strong password when prompted.
The seed script uses the selected database and will not overwrite an existing
account. Open
<http://127.0.0.1:8000/> to use the website and
<http://127.0.0.1:8000/api/health> to check the API. Keep Azurite running while
using the app when you selected Azure Tables. Changes to frontend files are
served from the same local app.

## Default test accounts

Use these email addresses as the test usernames for the three site roles:

| Role | Test username | Expected access |
|---|---|---|
| Administrator | `admin@vcnity.world` | Manage registrations, member profiles, events and Knowledge Hub resources. |
| Contributor | `contributor@vcnity.world` | Manage events and Knowledge Hub resources; cannot approve registrations or administer members. |
| Member | `member@vcnity.world` | Read member-only resources and the directory; cannot administer or edit content. |

Passwords are not stored in this repository. For a fresh local database, use
`admin@vcnity.world` when the bootstrap script asks for the administrator email.
Create the contributor and member accounts from the registration page, then
approve them and assign their roles while signed in as the administrator. Choose
their passwords during registration. For an existing hosted test deployment,
obtain its test passwords through the authorized channel.

## 4. Choose where images are stored or hosted

Set `MEDIA_BACKEND` independently of `STORAGE_BACKEND`:

- `azure` stores uploaded images in Azure Blob Storage. This is the default for
  Azure Tables and requires `AZURE_STORAGE_CONNECTION_STRING`.
- `mongodb` stores uploaded images in GridFS in the configured MongoDB database.
- `filesystem` stores uploaded images under `.local-media/` by default. Set
  `LOCAL_MEDIA_DIR` to a persistent mounted directory to choose another path.
  This option requires a persistent writable disk; serverless filesystems such
  as Vercel's are temporary and must not be used for durable uploads.

If `MEDIA_BACKEND` is unset, Azure is used with Azure Tables and MongoDB is used
with MongoDB. To host images alongside the site pages instead of uploading
them, add the image to `frontend/assets/` and enter its site path, such as
`/assets/my-image.jpg`, in the admin form's **Image URL** field. You can also
enter a publicly accessible HTTPS image URL from a hosting provider of your
choice. For event and Knowledge Hub content, an uploaded file takes precedence
if both an image URL and file are supplied.
Static assets committed under `frontend/` are served by the same host as the
site and are suitable for Vercel or other static hosting.

Do not commit database URIs, passwords or local storage data. The repository
ignores `.azurite/` and `.local-media/`. To reset local data, clear the selected
database using its own tools, or remove the relevant local emulator/filesystem
directory. This permanently deletes that local data.

## 5. Run the API regression tests

The tests use mocked storage, so they do not need Azurite, MongoDB or a
connection string. From the repository root, with the virtual environment
active, run:

    python -m unittest -v api.tests.test_function_app_access api.tests.test_storage_adapters

## Optional: deploy a copy to Vercel

Vercel deployment is not needed for student development. The app can use Azure
Storage or a MongoDB service reachable from the deployment. Do not configure a
deployed app to use localhost Azurite, a local MongoDB process, or a temporary
serverless filesystem.

1. Import `HashimHilal-QUT/VCNITY_CommunityWeb` into Vercel. Select the FastAPI
   framework and repository root; leave build, install and output-directory
   overrides unset.
2. Choose a database provider in Vercel's environment variables:
   - Azure: set `STORAGE_BACKEND=azure` and
     `AZURE_STORAGE_CONNECTION_STRING` to the intended Azure account. The
     account must allow HTTPS access and shared-key authorization.
   - MongoDB: set `STORAGE_BACKEND=mongodb`, `MONGODB_URI` and optionally
     `MONGODB_DATABASE`. Use a MongoDB service reachable from Vercel (for
     example, Atlas); store the URI as a secret environment variable.
   Set `COMMUNITY_ID=VCNITY` for either option. Do not point previews at
   production data unless intended.
3. Choose durable image storage by setting `MEDIA_BACKEND` to `azure` or
   `mongodb`, or use committed `frontend/assets/` images and their site paths.
   Do not use `MEDIA_BACKEND=filesystem` for durable Vercel uploads.
4. To create the first administrator for this deployed copy, run
   `python scripts/seed_vcnity_admin.py` on a trusted computer with the same
   provider settings and credentials as the deployment, plus
   `COMMUNITY_ID=VCNITY`. The script prompts for administrator details and
   will not overwrite an existing account. Never commit or share provider
   credentials.
5. Under Settings > Git, confirm `main` is the production branch. Vercel's Git
   integration deploys pushes to that branch. The workflow
   `.github/workflows/vercel.yml` runs mocked API tests; it does not deploy the
   app. No Vercel deployment secrets are needed in GitHub Actions.
6. Check the production URL and `/api/health`, then `/api/events` to verify
   storage reads. `/api/health` checks API startup only. Check Vercel function
   logs if storage access fails.

For Vercel platform details, see the [FastAPI](https://vercel.com/docs/frameworks/backend/fastapi)
and [Git](https://vercel.com/docs/git) documentation. For local storage, see
Microsoft's [Azurite installation guide](https://learn.microsoft.com/azure/storage/common/storage-install-azurite)
or the [MongoDB Community Server installation guide](https://www.mongodb.com/docs/manual/installation/).
