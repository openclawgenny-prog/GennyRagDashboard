GennyRagDashboard — UX_SPEC_V3

1. Layout Diagram (ASCII)

+--------------------------------------------------------------------------------+
| TOPBAR (sticky)                                                               |
| [Logo]   [Search bar — always visible]                      [User Badge][Gear]|
+--------------------------------------------------------------------------------+
| LEFT PANE (280px) | RIGHT PANE (fluid)                                      |
| ------------------|---------------------------------------------------------|
| Groups (tree)     | Right: Context area (cards / search / project view)     |
| - Group 1 ▸       | ------------------------------------------------------- |
|   - Project A ▾   |  TOP: Context header (breadcrumbs, actions, upload)     |
|     - doc.pdf     |  -----------------------------------------------------  |
|   - Project B ▸   |  Body: cards / lists / search results / document view   |
| - Group 2 ▸       |  - Welcome / Empty state                               |
|                   |  - Project view (doc list + upload)                    |
|                   |  - Search results (list with score bars + citations)   |
+--------------------------------------------------------------------------------+
| FOOTER (optional toast container positioned fixed bottom-right)               |
+--------------------------------------------------------------------------------+

Notes:
- Two-column layout: fixed left (280px) + fluid right. Topbar sticky across full width.
- Left tree is vertically scrollable but limited height under topbar.
- Right pane content changes depending on selection in the tree.


2. Color & Typography Tokens (named tokens + example values)

- Accent / primary: --color-indigo-500: #4f46e5
- Backgrounds:
  --bg-page: #ffffff
  --bg-sidebar: #f8fafc
  --bg-card: #ffffff
- Text:
  --text-default: #111827
  --text-muted: #6b7280
- Semantic:
  --success: #10b981
  --danger: #ef4444
  --border: rgba(17,24,39,0.06)
- UI:
  --shadow-subtle: 0 1px 3px rgba(0,0,0,0.08)

Typography:
- Font stack: system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial
- Base size: 13.5px (comfortable compact) — token: --font-size-base: 13.5px
- Line height: 1.25 — token: --line-height-tight: 1.25
- Weights: 400 (regular), 600 (semibold)


3. Component Specs

Topbar
- Structure:
  - Left: Logo (40x32)
  - Center: Search input (stretch, prominent)
  - Right: User badge (avatar + name short), Gear (admin) icon, Logout in menu
- States:
  - Default: subtle bg (#fff) with bottom border
  - Focus (search): search input elevated with --shadow-subtle and accent border
  - Scrolled: topbar remains sticky with slight shadow
- Interactions:
  - Search: typing debounced (300ms) triggers predictive suggestions; Enter runs full search
  - Gear icon: opens Admin modal (if admin) — clickable with hover highlight (background: rgba(79,70,229,0.08))
  - User badge click: dropdown with profile / logout

Left Tree (Group → Project → Document)
- Structure:
  - Container: sidebar 280px, bg: --bg-sidebar, padding: 12px
  - Nodes:
    - Group row: icon (folder), name, doc-count badge, chevron (expand/collapse)
    - Project row (indented): small project icon, name, project-tag chip, doc-count, chevron
    - Document row (nested inline under project): filename, chunk-count, date, small delete icon (admin only)
- Visuals:
  - Each row: compact height 36px, hover background rgba(17,24,39,0.03), cursor:pointer
  - Badges: rounded 14px, bg: rgba(17,24,39,0.04), text-muted color
- States:
  - Collapsed / Expanded: chevron rotates; expanded shows projects or documents
  - Selected: left border 3px solid --color-indigo-500 + bg-card highlight
  - Loading: skeleton rows with shimmer while fetching
  - Empty group: placeholder row "No projects"
- Interactions:
  - Click group: expand/collapse. Click project: select project and load project view in right pane.
  - Right-click (optional): context menu (Open, Rename, Delete — admin only)
  - Keyboard: up/down, left/right to collapse/expand, Enter to open

Right Panel — Welcome / Empty state
- Structure:
  - Card centered with illustration, heading, short explainer, primary CTA (Upload or Create Project)
- Visuals:
  - Card width: 560px max, padding: 24px, border-radius: 8px, box-shadow: --shadow-subtle
- Interactions:
  - CTA opens project creation or upload flow
  - If user has no assignments, show contact admin CTA

Right Panel — Project View (doc list + upload)
- Layout:
  - Header: Breadcrumbs (Group > Project), action buttons: Upload, New Document, Export, More
  - Body left: document list (card rows). Body right (optional): project details / stats card
- Document row spec:
  - Items: filename (bold), project tag small, chunk count badge, date (muted), more actions (ellipsis), delete (admin only)
  - Row hover: elevation + background; entire row clickable to open doc viewer on right panel or overlay
  - Inline controls: small progress indicator if indexing, chunking status label
- Upload area:
  - Location: prominent dropzone in header area or a top-of-list card
  - Visual: dashed border (#e6edf6), big upload icon, hint text, "Choose files" button
  - States:
    - Idle: dashed dropzone prompt
    - Dragover: darker dashed border + shadow
    - Uploading: file list appears with each file row showing progress bar, percent, chunking status
    - Chunking/Indexing: secondary spinner + text "Indexing chunks: 34/120"
    - Done: green check, fade to success state
    - Error: red row with retry button
- Interactions:
  - Drop files / click -> file picker -> show queued list
  - Each file: pause/cancel/retry controls; show speed & ETA
  - Bulk actions for queued uploads
  - Upload progress updates optimistic UI; final server ack updates status to DONE

Right Panel — Search Results
- Layout:
  - Top: search input (same as topbar) with filters: group, project, date range, sort
  - Results list: dense rows with score bar (left or right), filename, project & group tag, snippet (first 200 chars), source citation (file path or source name)
- Result row spec:
  - Left: vertical score bar (colored gradient from --color-indigo-500 to muted) or small numeric score
  - Middle: title (filename) + small chips (project, group)
  - Below: snippet (200 chars) with highlighted query terms; citation line under snippet with small font
  - Right: timestamp, actions (open, copy citation, view chunks)
- States:
  - Loading: skeleton cards
  - No results: friendly message + suggestions (broaden query, check filters)
- Interactions:
  - Click result: open document viewer at relevant chunk (right panel overlay)
  - Hover: show preview CTA (magnifier)
  - Pagination / infinite scroll

Admin Modal — User List + Add User + Group Assignment
- Trigger: gear icon in topbar (admins only)
- Modal structure:
  - Header: "Admin — Users & Groups"
  - Left pane: user list (searchable)
  - Right pane: selected user details and assignments
  - Footer: actions (Save, Cancel, Add user)
- User list row:
  - Avatar, name, email, role badge (Admin / User)
  - Actions: edit, deactivate
- Selected user details:
  - Form fields: name, email (readonly if from SSO), role (dropdown), assigned groups (multi-select chips), assigned projects (optional)
  - Add user form: email, name, role, assign groups (typeahead), invite button
- Group assignment UX:
  - Multi-select with typeahead; show group badges; drag to reorder priority
  - Inline validation (can't assign to disabled groups)
- States:
  - Validation errors inline
  - Saving: spinner on Save, optimistic UI on success, toast "User added"
- Interactions:
  - Adding user sends invite (or creates user). Assignments call API and update member lists.
  - Deleting user shows inline confirmation (see Inline delete confirmation component)

Toast Notification
- Structure:
  - Small card, fixed bottom-right stack, max 4 visible
  - Elements: icon (success/error/info), short message, optional undo link
- Visuals:
  - Background: white, border-left 4px solid semantic color (success/danger/indigo)
  - Drop shadow: --shadow-subtle
- Behavior:
  - Auto-dismiss after 5s (configurable). Hover pauses timer.
  - Click opens related item (if applicable).

Inline Delete Confirmation
- Pattern:
  - Replace delete icon with inline confirm row (in-place, small) when clicked
  - Show text: "Delete "filename"?" + action buttons: Cancel / Delete (danger)
  - Avoid modal for fast workflows; use modal only for bulk or destructive global actions
- States:
  - Pending: show spinner on Delete while request in-flight
  - Error: toast with retry
- Interaction:
  - Delete triggers API; on success remove row and show toast "Deleted"


4. Interaction Flows (step-by-step)

Login → Home
1. User navigates to app. If not authenticated, show login page (SSO or email). Minimal friction, remember device option.
2. After auth, land on Home: left tree loads user groups, first group auto-expanded, default selection is first accessible project or Welcome state if none.
3. Topbar search available immediately.

Expand group → see projects → click project → see docs
1. Click group row: chevron rotates, fetch projects (if not cached) and render under group.
2. Click project row: highlight row, load Project View in right pane; show header breadcrumbs and document list.
3. Documents show filename, chunk count, date. Click document row to open document viewer overlay or inline right panel section.

Upload file → progress → done
1. In Project View click Upload or drop files into dropzone.
2. Files enter queue: show list with initial state "Queued" and small cancel button.
3. Upload starts: show per-file progress bar (percent) and overall progress.
4. After upload, server begins chunking/indexing: row shows "Indexing: X/Y chunks" with spinner.
5. When indexing completes, status updates to "Done" with green check and toast "File indexed"; document appears in the list with current date.
6. Errors show red row with retry link; user can retry single or bulk.

Search → Results
1. Type query in topbar search; debounce (300ms) shows instant suggestions (recent searches, common queries).
2. Press Enter or click search icon: full search view loads in right pane with filters and results ranked by score.
3. Click result: open document viewer at relevant chunk; show source citation; allow copy citation.
4. If no results, show helpful tips and button to run fuzzy search or search all groups.

Admin: Create user → Assign to group
1. Admin clicks gear → Admin modal opens; user list loads.
2. Click Add user → fill email, name, role, select groups via typeahead → click Invite/Add.
3. UI shows spinner; on success: modal updates with new user row, toast "Invitation sent".
4. Assigning groups to existing user: open user details, toggle group chips, Save. Success shows toast.
5. If removing last admin from account, show explicit warning inline and require confirmation.


5. CSS Variable Definitions (:root block)

:root {
  /* Colors */
  --color-indigo-500: #4f46e5;
  --bg-page: #ffffff;
  --bg-sidebar: #f8fafc;
  --bg-card: #ffffff;
  --text-default: #111827;
  --text-muted: #6b7280;
  --success: #10b981;
  --danger: #ef4444;
  --border: rgba(17,24,39,0.06);
  --shadow-subtle: 0 1px 3px rgba(0,0,0,0.08);

  /* Typography */
  --font-family-system: system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
  --font-size-base: 13.5px;
  --line-height-tight: 1.25;
  --font-weight-regular: 400;
  --font-weight-semibold: 600;

  /* Layout */
  --sidebar-width: 280px;
  --topbar-height: 56px;

  /* UI tokens */
  --radius-sm: 6px;
  --radius-md: 8px;
  --badge-bg: rgba(17,24,39,0.04);
  --muted-text: var(--text-muted);

  /* Timing */
  --animation-fast: 120ms;
  --animation-medium: 240ms;
}


Appendix — Accessibility & Notes
- Keyboard accessibility: tree is ARIA tree with roles and keyboard navigation; buttons have focus styles (outline offset + ring in --color-indigo-500).
- Contrast: ensure text on primary buttons meets AA (use darker indigo or bold text if necessary).
- Mobile / responsive: collapse left tree into a slide-in panel; topbar search remains visible as icon that expands to full input on tap.
- Performance: lazy-load document lists, virtualize long lists, show skeletons for async loads.


Deliverable complete: UX_SPEC_V3.md

