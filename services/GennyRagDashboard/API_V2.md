Genny RAG Dashboard — API V2

Overview
--------
This document specifies the REST API for the RAG Dashboard v2. It assumes HTTP/JSON over TLS.
API base path: /api/v2

Authentication
--------------
- Auth method: Bearer token (JWT) returned by the auth endpoints.
- All endpoints require Authorization: Bearer <token> unless marked public.
- Token contains: user_id, username, is_admin (boolean), groups (optional array).
- Server must verify token signature and expiry.

Auth endpoints
--------------
1) POST /api/v2/auth/login
- Desc: Authenticate user and return JWT.
- Body: { "username": "...", "password": "..." }
- Response 200: { "token": "<jwt>", "user": { "id": int, "username": string, "is_admin": bool } }
- Errors: 401 invalid credentials

2) POST /api/v2/auth/refresh
- Desc: Refresh access token (if refresh tokens supported).
- Body: { "refresh_token": "..." }
- Response 200: { "token": "<jwt>" }

Groups
------
All group endpoints require admin for create/update/delete except GET list/read (readable by users).

1) GET /api/v2/groups
- Desc: List all groups visible to the caller.
- Admin: gets all groups. Regular user: gets groups the user belongs to.
- Query params: ?limit=&offset=&q=
- Response 200: { "items": [{ "id":int, "name":string, "created":"timestamp" }], "total": int }

2) GET /api/v2/groups/{group_id}
- Desc: Get single group (visible to user or admin)
- Response 200: { "id":int, "name":string, "created":"timestamp" }
- Errors: 404 if not found or not visible

3) POST /api/v2/groups (admin only)
- Body: { "name": "..." }
- Response 201: newly created group object

4) PUT /api/v2/groups/{group_id} (admin only)
- Body: { "name": "..." }
- Response 200: updated group

5) DELETE /api/v2/groups/{group_id} (admin only)
- Response 204
- Note: Deleting a group should also remove entries from rag_project_groups and rag_user_groups (DB cascades are recommended).

Projects
--------
Projects belong to one or more groups (many-to-many). Visibility: user sees a project if they share at least one group.

1) GET /api/v2/projects
- Desc: List projects visible to caller.
- Behavior: Admin sees all projects. Regular user sees projects where project.groups ∩ user.groups != ∅
- Query params: ?limit=&offset=&q=&group_id=&include_groups=(true|false)
- Response 200: { "items": [{ "id":int, "name":string, "created":"ts", "groups": [ {id,name}, ... ] }], "total": int }

2) GET /api/v2/projects/{project_id}
- Desc: Get project details (only if visible to caller)
- Response 200: { "id":int, "name":string, "created":"ts", "groups": [...] }
- Errors: 404 if not visible

3) POST /api/v2/projects (admin only to create; consider allowing non-admins to create in their groups if desired)
- Body: { "name": "...", "group_ids": [int, ...] }
- Validation: group_ids must exist. If empty, project will be ungrouped (admin-only operation recommended).
- Response 201: project object with groups

4) PUT /api/v2/projects/{project_id} (admin only)
- Body: { "name": "...", "group_ids": [int, ...] }
- Behavior: Update project name and group assignments atomically. Server should replace existing assignments with provided list.
- Response 200: updated project object

5) DELETE /api/v2/projects/{project_id} (admin only)
- Response 204
- Note: Deleting a project should delete or orphan documents depending on business rules. Recommend cascading delete for rag_documents or require manual document removal.

Project ↔ Group assignment endpoints (Admin)
-------------------------------------------
1) POST /api/v2/projects/{project_id}/groups
- Desc: Add one or more group assignments to project
- Body: { "group_ids": [int,...] }
- Response 200: { "project_id":..., "groups": [...] }

2) DELETE /api/v2/projects/{project_id}/groups/{group_id}
- Desc: Remove a single group from a project
- Response 204

Users
-----
All user management endpoints require is_admin=true.

1) GET /api/v2/users
- Desc: List users (admin only)
- Query params: ?limit=&offset=&q=
- Response 200: { "items": [{ "id", "username", "is_admin", "created", "groups": [ {id,name}, ... ] }], "total": int }

2) GET /api/v2/users/{user_id}
- Desc: Get user details (admin, or the user themselves)
- Response 200: { "id", "username", "is_admin", "created", "groups": [...] }

3) POST /api/v2/users (admin only)
- Desc: Create new user. Password may be optional if using external auth.
- Body: { "username": "...", "password": "...", "is_admin": false, "group_ids": [int,...] }
- Response 201: created user

4) PUT /api/v2/users/{user_id} (admin only or self for limited fields)
- Body: { "username": "...", "password": "...", "is_admin": bool, "group_ids": [int,...] }
- Behavior: If group_ids provided, replace user's group assignments atomically.
- Response 200: updated user

5) DELETE /api/v2/users/{user_id} (admin only)
- Response 204

User ↔ Group assignment endpoints (Admin)
-----------------------------------------
1) POST /api/v2/users/{user_id}/groups
- Body: { "group_ids": [int,...] }
- Desc: Add user to groups (idempotent). Returns user with groups.

2) DELETE /api/v2/users/{user_id}/groups/{group_id}
- Desc: Remove user from a group. Returns 204.

Documents
---------
Documents are bound to a single project. They are visible if the project is visible to the user per group overlap rules.

1) GET /api/v2/projects/{project_id}/documents
- Desc: List documents for a project (visible to caller if they can see the project)
- Response 200: { "items": [{ "doc_id": int, "filename": string, "mime_type": string, "stored_path": string, "indexed_at":"ts", "chunk_count": int }], "total": int }

2) GET /api/v2/documents/{doc_id}
- Desc: Get document metadata (only if caller can see the parent project)
- Response 200: document object

3) POST /api/v2/projects/{project_id}/documents
- Desc: Upload/create a document bound to project. Only allowed if caller can modify project (admin or project owner role if present).
- Body: multipart/form-data (file + metadata) or JSON (if file is pre-stored)
- Response 201: document object

4) DELETE /api/v2/documents/{doc_id}
- Desc: Delete document (admin-only or project-allowed role). Response 204

Access Control Rules (ACL)
--------------------------
- Admin (is_admin=true): full access to all endpoints and resources.
- Regular user: limited access based on group membership:
  - The user is considered a member of groups listed in rag_user_groups.
  - The user can see a project if there exists at least one group such that the project is assigned to that group (rag_project_groups) AND the user is assigned to that group (rag_user_groups).
  - For list endpoints, server must filter projects so only visible projects are returned.
  - For group CRUD: regular users may read groups they belong to; only admins can create/update/delete groups.
  - For documents: visibility is derived from the parent project's visibility. Document-level group assignments are not supported.

Authorization enforcement notes
- All resource reads/updates must check visibility before returning or acting.
- When returning lists, use efficient SQL joins/exists with rag_project_groups and rag_user_groups to filter.
  Example filter (regular user with id = :uid):
    WHERE EXISTS (
      SELECT 1 FROM rag_project_groups rpg
      JOIN rag_user_groups rug ON rug.group_id = rpg.group_id AND rug.user_id = :uid
      WHERE rpg.project_id = rag_projects.id
    )

Schemas (simplified)
--------------------
- rag_users(id, username, password_hash, is_admin, created)
- rag_groups(id, name, created)
- rag_projects(id, name, created)
- rag_documents(doc_id, filename, mime_type, stored_path, project_id, indexed_at, chunk_count)
- rag_project_groups(project_id, group_id)
- rag_user_groups(user_id, group_id)

Error codes
-----------
- 400 Bad Request — invalid input
- 401 Unauthorized — missing/invalid token
- 403 Forbidden — authenticated but not permitted
- 404 Not Found — resource not found or not visible
- 409 Conflict — duplicate resource
- 500 Server Error

Examples
--------
1) List projects visible to user (server constructs token -> user_id = 42)
GET /api/v2/projects
Authorization: Bearer <token>

Response 200:
{
  "items": [
    { "id": 1, "name": "Project A", "created": "2025-12-01T12:00:00Z", "groups": [{ "id": 10, "name": "Sales" }] }
  ],
  "total": 1
}

2) Admin creating project with groups
POST /api/v2/projects
Authorization: Bearer <admin-token>
Body: { "name": "New", "group_ids": [2,3] }

Response 201: project with groups included

Operational notes
-----------------
- Migrations must preserve existing project -> group relationships: the migration script populates rag_project_groups from the existing rag_projects.group_id column and then drops that column.
- The default admin user is created with username 'admin' and a placeholder password_hash. The running service should replace or update this password hash at startup from configuration (config.json) or a secrets store.
- When assigning groups to projects or users, APIs should validate group existence and return 400 if any group_id is invalid.
- Consider soft-delete flags on projects/groups/users if auditability is required. This spec assumes hard deletes.

Appendix: SQL snippets for authorization filters
------------------------------------------------
1) Projects visible to user (user_id = :uid)

SELECT p.*
FROM rag_projects p
WHERE EXISTS (
  SELECT 1
  FROM rag_project_groups rpg
  JOIN rag_user_groups rug ON rug.group_id = rpg.group_id AND rug.user_id = :uid
  WHERE rpg.project_id = p.id
);

2) Projects visible to admin (no filter)

SELECT p.* FROM rag_projects p;

Contact
-------
For questions about this API, open an issue in the repository or contact the platform team.
