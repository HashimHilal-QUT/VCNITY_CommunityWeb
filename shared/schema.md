# VCNITY active Azure Storage schema

The deployed FastAPI backend uses `COMMUNITY_ID=VCNITY` by default. All active Azure Table entities are partitioned by this community ID. A Vercel environment variable with the same name overrides the default.

| Table | PartitionKey | RowKey | Purpose |
|---|---|---|---|
| UserAccounts | VCNITY | Lowercase email | Credentials (bcrypt hash), account role and approval status |
| Sessions | VCNITY | Random session ID | Authentication sessions and expiry |
| MemberProfiles | VCNITY | Member ID | Member directory and visibility settings |
| Events | VCNITY | Event ID | Event records |
| BlogPosts | VCNITY | Knowledge item ID | Knowledge Hub records |

User roles are admin (Administrator), contributor (Contributor), and member (Member); legacy reader accounts are treated as member. Public registration creates a pending UserAccounts row with no assigned role and a bcrypt password hash. Only an administrator can approve a pending registration and assign a role, or reject it. Approved accounts can sign in; pending, rejected, and suspended accounts cannot. Directory profiles remain separate and can be created by administrators, without changing registered passwords. UserAccounts contains password hashes, never plaintext passwords.

Active blob containers:
- images: uploaded content images
- site-images: site imagery

Access is controlled by the FastAPI endpoints and the storage account's existing settings. Do not expose storage keys to the frontend.

The current application is hosted on Vercel and uses Azure Table and Blob Storage. Earlier alumni schema, migration and seed tools are historical and not part of the active application. Do not run them against production VCNITY storage.
