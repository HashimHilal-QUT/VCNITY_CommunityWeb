# Deploy VCNITY to Vercel

## 1. Locate the existing Azure Storage account

The storage account name is not committed in the repository. In Azure Portal, open Storage accounts and identify the account with tables UserAccounts, Sessions, MemberProfiles, Events and BlogPosts and containers images and site-images (some containers/tables may not exist until used). Open Access keys and copy the connection string. Never put this value in source code, screenshots, GitHub logs, or frontend configuration.

## 2. Create the Vercel project

Sign into Vercel. Import the GitHub repository HashimHilal-QUT/VCNITY_CommunityWeb. Select the FastAPI framework and repository root (not frontend or api). Leave build, install, and output-directory overrides unset. The root app.py exports the FastAPI ASGI app and mounts the existing frontend. Root requirements.txt installs the production dependencies.

Under Settings > Environment Variables, add AZURE_STORAGE_CONNECTION_STRING with the full connection string, for Production. Leave COMMUNITY_ID unset to retain the existing default NUST-KSA, unless the previous application used a different value; in that case set COMMUNITY_ID to that exact value. Do not enable a preview against production data unless you intend to share the live database.

The storage account must accept HTTPS access from Vercel. If it uses a private endpoint or selected-network firewall, determine a supported network-access solution rather than weakening restrictions blindly. The connection string requires shared key authorization. Do not change storage permissions or blob visibility merely to make the app deploy.

## 3. Configure GitHub Actions

The workflow .github/workflows/vercel.yml runs the focused API contract tests (no live storage access) and, if successful, deploys main using the Vercel CLI. Native Git-triggered deployments are disabled in vercel.json to prevent duplicate builds.

In Vercel, create an access token scoped to the project owner's account/team. Retrieve Project ID from project settings and the account/team ID from settings; alternatively, run `npx vercel link` locally from the repository root and inspect the generated .vercel/project.json for projectId and orgId. Do not commit the generated .vercel directory.

In GitHub repository Settings > Secrets and variables > Actions, create these repository secrets:
- VERCEL_TOKEN
- VERCEL_ORG_ID
- VERCEL_PROJECT_ID

The Azure connection string belongs in Vercel only. The workflow does not need it.

Open GitHub Actions > Test and deploy VCNITY to Vercel > Run workflow > main. Subsequent main pushes run tests and deploy automatically. A first run before secrets are configured will fail at the credential check; rerun after configuration.

## 4. Verify deployment

- Open the production Vercel URL and /api/health; the latter checks API startup, not storage.
- Open /api/events to confirm storage reads; expect the existing event list.
- Open /api/members without authentication; expect HTTP 401.
- Sign in with an existing account; check member directory and knowledge resources.
- Sign in as an administrator; check counts and verify test CRUD using disposable records only.
- Test image upload (3 MiB maximum raw file due to Vercel request limits and base64 encoding), display of existing and new images, and PWA installation.
- Check Vercel function logs if storage access fails. Existing image URLs depend on current Azure container access configuration.

## Local smoke testing

Use Python 3.12 in a virtual environment:

    pip install -r requirements-dev.txt
    python -m unittest -v api.tests.test_function_app_access
    uvicorn app:app --reload

Set AZURE_STORAGE_CONNECTION_STRING in the local environment for live data access; tests do not use actual Azure Storage. Avoid running mutating tests against production. This focused suite replaces outdated access tests from the earlier alumni application; legacy modules and tests remain in the repository for reference.

Refer to https://vercel.com/docs/frameworks/backend/fastapi and https://vercel.com/docs/git/external-pipelines for platform details.
