# VCNITY | Safer Digital Community Hub

VCNITY gives community organisations and their members a welcoming digital home to connect, collaborate, share knowledge, and participate in community activities.

> **Community creates. Community owns.**

![VCNITY community engagement model](frontend/assets/vcnity/Diagram.png)

## What you can do

- **Discover community events** and activities.
- **Connect through a member directory** with access for authenticated members.
- **Share knowledge** through a community resource hub.
- **Manage community content** with tools for administrators.

VCNITY is designed to be safe, community-led, and private by default, with clear navigation and inclusive participation in mind.

## Hosting and deployment

VCNITY runs on Vercel (static PWA + Python FastAPI), with its existing Azure Table Storage and Blob Storage as the persistence layer. Azure Static Web Apps and Azure Functions hosting are no longer required.

See [Vercel deployment guide](docs/vercel-deployment.md) for Azure Storage configuration, native GitHub-to-Vercel deployments, and smoke tests.

Vercel deploys directly from `main` using its GitHub integration. GitHub Actions independently runs API regression tests; no Vercel deployment tokens or secrets are required in GitHub.

The current community partition is `VCNITY`. For a new deployment, create the first administrator securely using `python scripts/seed_vcnity_admin.py` (see the deployment guide). Legacy alumni tools and their historical partition identifiers are retained for reference; do not run them against production VCNITY data.
