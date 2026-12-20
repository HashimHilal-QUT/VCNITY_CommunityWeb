# VCNITY active Azure Storage schema

The deployed FastAPI backend uses `COMMUNITY_ID=VCNITY` by default. All active Azure Table entities are partitioned by this community ID. A Vercel environment variable with the same name overrides the default.

| Table | PartitionKey | RowKey | Purpose |
|---|---|---|---|
| UserAccounts | VCNITY | Lowercase email | Credentials (bcrypt hash), account role and approval status |
| Sessions | VCNITY | Random session ID | Authentication sessions and expiry |
| MemberProfiles | VCNITY | Member ID | Member directory and visibility settings |
| Events | VCNITY | Event ID | Event records |
| BlogPosts | VCNITY | Knowledge item ID | Knowledge Hub records |

User roles in the current backend include admin, contributor, member and reader. Public registration is currently disabled. UserAccounts contains password hashes, never plaintext passwords.

Active blob containers:
- images: uploaded content images
- site-images: site imagery

Access is controlled by the FastAPI endpoints and the storage account's existing settings. Do not expose storage keys to the frontend.

The current application is hosted on Vercel and uses Azure Table and Blob Storage. Earlier alumni schema, migration and seed tools are historical and not part of the active application. Do not run them against production VCNITY storage.
