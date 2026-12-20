# Deploy VCNITY to Vercel

## 1. Locate the existing Azure Storage account

The storage account name is not committed in the repository. In Azure Portal, open Storage accounts and identify the account with tables UserAccounts, Sessions, MemberProfiles, Events and BlogPosts and containers images and site-images (some containers/tables may not exist until used). Open Access keys and copy the connection string. Never put this value in source code, screenshots, GitHub logs, or frontend configuration.

## 2. Create the Vercel project

Sign into Vercel. Import the GitHub repository HashimHilal-QUT/VCNITY_CommunityWeb. Select the FastAPI framework and repository root (not frontend or api). Leave build, install, and output-directory overrides unset. The root app.py exports the FastAPI ASGI app and mounts the existing frontend. Root requirements.txt installs the production dependencies.

Under Settings > Environment Variables, add AZURE_STORAGE_CONNECTION_STRING with the full connection string, for Production. Set COMMUNITY_ID to VCNITY (or leave it unset to use the VCNITY default). An existing environment-variable override takes precedence; remove or replace outdated values before deploying. Changing the partition does not move or delete existing rows. Do not enable a preview against production data unless you intend to share the live database.

The storage account must accept HTTPS access from Vercel. If it uses a private endpoint or selected-network firewall, determine a supported network-access solution rather than weakening restrictions blindly. The connection string requires shared key authorization. Do not change storage permissions or blob visibility merely to make the app deploy.

## Bootstrap the first administrator

On a trusted local terminal, clone or update this repository and run:

    python3 -m venv .venv
    source .venv/bin/activate
    pip install azure-data-tables bcrypt
    python scripts/seed_vcnity_admin.py

Enter the existing Azure connection string at the hidden prompt, accept community ID VCNITY, enter the administrator's email and name, and choose a strong password. The script uses create-only semantics and will not overwrite an existing account. Do not put credentials in GitHub or share them in chat.

The admin can then sign in at /pages/login.html. Public registration is available at /pages/register.html. Any valid email domain is allowed; vcnity.world is the suggested domain. New requests are pending until an administrator approves and assigns Administrator, Contributor or Member in the Admin Dashboard. Registration does not send email or publish a directory profile automatically. Earlier alumni migration/seed utilities are legacy tools and must not be run against the live VCNITY account.

## 3. Enable native GitHub deployment and regression tests

Connect the repository in the Vercel project under Settings > Git and confirm main is the production branch. Vercel's native Git integration automatically builds and deploys new pushes to main; preview deployments may be created for other branches.

The workflow .github/workflows/vercel.yml runs focused API contract tests using mocked storage, on pushes to main, pull requests targeting main, and manual runs. It does not deploy the application. The tests and native Vercel deployments run independently; a failed test does not automatically block Vercel production deployment unless a separate deployment gate is configured.

No Vercel access token, organization ID or project ID needs to be stored in GitHub Actions secrets. The Azure connection string stays in Vercel only. If old deployment-only secrets were created, they can be removed once confirmed unused elsewhere.

Open GitHub Actions > VCNITY API regression tests to view test results. Use the Vercel project's Deployments tab to check that the latest main commit deployed successfully.

## 4. Verify deployment

- Open the production Vercel URL and /api/health; the latter checks API startup, not storage.
- Open /api/events to confirm storage reads; expect the existing event list.
- Open /api/members without authentication; expect HTTP 401.
- Submit a disposable registration request and confirm login is blocked until approved.
- Sign in as an administrator, choose a role and approve the request. Verify the new user can log in with their chosen password; verify contributors and members cannot review registrations.
- Sign in with an existing account; check member directory and knowledge resources.
- Sign in as an administrator; check counts and verify test CRUD using disposable records only.
- Test image upload (3 MiB maximum raw file due to Vercel request limits and base64 encoding), display of existing and new images, and PWA installation.
- Check Vercel function logs if storage access fails. Existing image URLs depend on current Azure container access configuration.

## 5. User Acceptance Testing (UAT)

The prototype owner has confirmed successful sign-in for all three test personas. Use the [live VCNITY prototype](https://vcnity-communityweb.vercel.app/) and the [sign-in page](https://vcnity-communityweb.vercel.app/pages/login.html).

| Persona | UAT username | Expected access |
|---|---|---|
| Administrator | `admin@vcnity.world` | Manage registrations, member profiles, events and Knowledge Hub resources. |
| Contributor | `contributor@vcnity.world` | Manage events and Knowledge Hub resources; no registration approval or member administration. |
| Member | `member@vcnity.world` | Read member-only resources and the Member Directory; no administration or content editing. |

Temporary UAT passwords are supplied separately to authorised testers by the prototype owner. This repository is public; never publish working passwords or password-generation patterns here. Change predictable temporary passwords before sharing the prototype beyond the trusted UAT group and rotate or disable the demo accounts after testing.

### UAT checklist

- Sign in with each persona. Successful sign-in should navigate directly to the home page with no flashing confirmation panel; invalid credentials should still display an error on the login page.
- Confirm that each persona can access only its permitted features and can log out.
- From the [registration page](https://vcnity-communityweb.vercel.app/pages/register.html), submit a disposable test registration. Verify that the account cannot sign in before approval.
- As Administrator, approve the request and explicitly select its role. Verify that sign-in now works and the new account has only the assigned permissions.
- Verify that a Contributor and Member cannot approve registrations.
- Use only disposable test content and records when testing create, edit or delete operations.

## Local smoke testing

Use Python 3.12 in a virtual environment:

    pip install -r requirements-dev.txt
    python -m unittest -v api.tests.test_function_app_access
    uvicorn app:app --reload

Set AZURE_STORAGE_CONNECTION_STRING in the local environment for live data access; tests do not use actual Azure Storage. Avoid running mutating tests against production. This focused suite replaces outdated access tests from the earlier alumni application; legacy modules and tests remain in the repository for reference.

Refer to https://vercel.com/docs/frameworks/backend/fastapi and https://vercel.com/docs/git for platform details.
