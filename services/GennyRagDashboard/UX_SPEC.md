Genny RAG Dashboard — UX_SPEC

Summary

This document is a complete, implementation-ready UX design spec for the RAG Dashboard redesign. It is written for front-end engineers and product designers: exact colors, font sizes, spacing, component states, behaviors, animations, and interactions are specified so the coder can implement without guesswork.

Design system

Color palette (dark theme)
- Background (app window): #0a0a0f
- Surface (cards, main surfaces): #111118
- Surface elevated (modals, elevated cards): #1a1a24
- Border / Divider: #2a2a3a
- Accent (primary action): #6366f1
- Accent hover: #818cf8
- Success: #10b981
- Danger: #ef4444
- Text primary (on surface): #f1f5f9
- Text secondary: #94a3b8
- Text muted: #475569
- Disabled / placeholder: #2f3640
- Shadow: rgba(2,6,23,0.6)

Typography scale
- Font family stack: Inter, ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial
- Base font-size (root): 16px
- Type scale (desktop):
  - Display / Page title: 28px / 36px weight 600
  - H1: 22px weight 600
  - H2 / Section title: 18px weight 600
  - H3 / Card title: 16px weight 600
  - Body / paragraph: 14px weight 400
  - Small / meta: 12px weight 400
  - UI label / caption: 11px weight 500 (uppercased where needed)
- Line heights:
  - Body: 20px
  - Titles: 1.2
- Weights:
  - Regular: 400
  - Medium: 500
  - Semibold: 600
  - Bold: 700

Spacing scale (base = 8px)
- 1 = 4px (used sparingly)
- 2 = 8px
- 3 = 12px
- 4 = 16px
- 6 = 24px
- 8 = 32px
- 12 = 48px
- 16 = 64px
Notes: Use these scales for margin/padding across layout and components. Use multiples of 8 for consistency.

Component styles

Buttons
- Primary button (filled): background: Accent (#6366f1); color: Text primary (#f1f5f9); border-radius: 8px; padding: 8px 14px; font-size: 14px; font-weight: 600; box-shadow: 0 6px 20px rgba(99,102,241,0.12)
- Primary hover: background: Accent hover (#818cf8); transform: translateY(-1px)
- Primary disabled: background: #2f3640; color: #6b7280; cursor: not-allowed; opacity: 0.6
- Secondary button (ghost): background: transparent; border: 1px solid rgba(255,255,255,0.04) (or Border color with 12% opacity); color: Text primary; padding same as primary; hover: background: rgba(255,255,255,0.02)
- Danger button (filled): background: Danger (#ef4444); hover: darken 6%
- Icon buttons: square 36px, center icon, background transparent, hover background: rgba(255,255,255,0.02)

Inputs
- Background: Surface elevated (#1a1a24); border: 1px solid Border (#2a2a3a); border-radius: 8px; padding: 10px 12px; color: Text primary; placeholder color: #94a3b8; font-size: 14px
- Focus state: border-color: Accent (#6366f1); box-shadow: 0 0 0 4px rgba(99,102,241,0.08); outline: none
- Error state: border-color: Danger (#ef4444); error text: Danger

Modals
- Backdrop: rgba(2,6,23,0.6)
- Modal surface: Surface elevated (#1a1a24); border-radius: 12px; padding: 24px; max-width: 720px; width: 92%; box-shadow: 0 20px 60px rgba(2,6,23,0.7)
- Header: H3 style with a close icon (36px clickable)
- Animation: fade + slide-up 160ms cubic-bezier(.2,.9,.3,1)

Badges
- Count badge: background: #6366f1; color: #fff; font-size: 12px; padding: 2px 6px; border-radius: 999px
- Muted badge: background: rgba(255,255,255,0.03); color: #94a3b8

Cards
- Card bg: Surface (#111118); border-radius: 12px; border: 1px solid rgba(255,255,255,0.03); padding: 16px; box-shadow: 0 6px 20px rgba(2,6,23,0.5)
- Card title: H3 style; subtitle small: 12px, color Text secondary

Layout spec

Viewport layout
- Full-screen app in dark theme. Layout: fixed top navigation (height 64px), left sidebar (width 260px), main content area (fluid). At small widths (<920px) the sidebar collapses to a 64px icon-only rail and can be toggled.

Top navigation bar (64px height)
- Background: transparent gradient over Surface (#111118) with 1px bottom border using Border color
- Left: app logo (32px) + app name (H3 16px) clickable → home
- Center (optional): search bar (collapsed on small screens) — See Search spec
- Right: global actions row spaced by 12px: Upload button (primary small), Add menu (new group/project), Notifications icon (bell with dot), User avatar (40px circle) that opens account menu (Profile, Admin, Logout)
- Exact layout: left (16px gap from edge), center: flex-grow, right: trailing with 16px right padding

Sidebar (260px)
- Background: Surface (#111118)
- Padding: 16px top/bottom, 12px left/right
- Sections: Groups (primary), Projects (when group selected), Admin (for admins)
- Group header: title "Groups" with "+ New" button (ghost)
- Groups list: vertical list, each group row height 44px, border-radius 8px
- Hover: background: rgba(255,255,255,0.02); cursor: pointer; show a subtle left accent bar 4px wide using Accent color aligned to left inside item (not changing layout)
- Active: background: rgba(99,102,241,0.12); left accent bar visible, text color Text primary, item elevated box-shadow: none
- Collapsible behavior: groups can expand to show projects. Default: expand first group if any
- Empty sidebar state: center message card "No groups yet" with CTA primary "Create group" and a short helper line
- When collapsed (mobile): show icons for Groups, Projects, Upload, Admin. Tooltip on hover.

Main content area
- Top: Stats bar (height 64px) with small cards (3-4 cards) showing counts (Projects, Documents, Users, Storage). Use cards with subtle icons
- Below: Tabbed content area with two top-level tabs: "Projects" and "Search". Tabs: H3 16px, indicator: 3px Accent underline.
- Projects tab content: grid/list toggle. Default list view: table with columns: Name, Docs, Last updated, Actions. Row height 56px.
- Search tab: prominent search field at top and results area below showing cards for each document.

Component specs

Group item (sidebar)
- Structure: left icon (folder), title, right-side project count badge
- Spacing: 12px between icon and title; 8px between title and badge
- Collapsed: show only icon + tooltip with name
- Expanded: show chevron to collapse; show projects indented beneath (8px left padding)
- Hover: background rgba(255,255,255,0.02); show context menu icon (3 dots) on right
- Active: background rgba(99,102,241,0.12); left 4px Accent bar; title color Text primary

Project item
- Row: icon (document), title, doc count badge, small description line (12px) limited to 2 lines with ellipsis
- Hover: background rgba(255,255,255,0.02); show actions: "Upload document", "Open" (ghost icons)
- Active: background slightly darker (surface elevated), bold title

Document row (table)
- Columns with exact widths (desktop):
  - Name: 36% (left aligned, bold 14px)
  - Source / Type: 18% (12px meta)
  - Tags: 18% (wrap chips)
  - Last updated: 14% (12px)
  - Actions: 14% (icons: open, download, delete)
- Row hover: background rgba(255,255,255,0.02); show full action set
- Delete button behavior: red trash icon; open confirm modal with title "Delete document"; confirm button Danger; cancel closes modal. Deletion shows toast "Document deleted" with Undo action available for 6 seconds. If Undo clicked, restore locally without page refresh.

Upload zone
- Location: accessible from top nav Upload button (primary) and Project page as an inline zone at top of project view
- Visuals: dashed border 2px #2a2a3a, background: rgba(255,255,255,0.01), border-radius 12px, padding: 18px; center icon (cloud upload) large 48px accented with Accent color
- Text: "Drag & drop documents or click to browse" (14px); secondary: "Supported: pdf, txt, md, docx — 100MB limit"
- Project selector: dropdown (surface elevated) defaulting to currently selected project; required before upload
- Submit: Primary button (Upload) disabled until file selected and project chosen; show progress bar in-card during upload (striped, animated)
- After upload success: toast "Upload complete". New document appears instantly in project doc list with subtle highlight (background: rgba(16,185,129,0.06)) that fades after 2s.

Search bar + results cards
- Search field: full-width, border-radius: 12px, height 44px, background: Surface elevated; clear icon on right; placeholder: "Search documents, projects or content..."
- Predictive suggestions: show up to 6 suggestions in a dropdown with icons and keyboard navigation (Up/Down + Enter)
- Results cards: card per doc with title (H3 16px), snippet (14px, 2 lines), metadata row (project badge, tag chips, last updated), and actions (open, copy link, delete)
- Card hover: elevation lift (translateY(-4px), stronger shadow) and show 'open' primary ghost button aligned right
- Empty search state: inline illustration (small) + text "No results for \"X\"" and suggestions: "Check spelling", "Try fewer words", "Search project name"

Modal dialogs
- New group modal: title "Create new group", input for name (required), textarea for optional description, Create (primary), Cancel (ghost)
- New project modal: title "Create new project", inputs: name (required), group selector (required), description (optional), Create
- New user modal (admin): email (required), role select (Admin / Member), Send invite (primary) — success toast "Invitation sent"
- Validation: inline validation under inputs with 12px red text

Admin panel
- Users table: columns: Avatar + name (left), Email, Role (select inline), Groups (chips), Actions (remove, resend invite)
- Group assignment: inline multi-select dropdown with search
- Danger actions (remove user): open confirm modal; on confirm, show success toast

Stats bar
- 4 small stat cards (Projects, Documents, Users, Storage) each 1/4 of width, height 64px
- Card content: large number (16px semibold), label (12px uppercase), small sparkline on right (muted)
- Background: Surface (#111118); border-left: 4px accent for highlighted stat on hover

Empty states
- No groups: centered card in sidebar and empty projects list with CTA primary
- No projects in group: show centered illustration + "No projects in this group" + button "Create project"
- No documents in project: show upload zone with helpful instructions and primary Upload button
- No search results: described above

Loading states
- Use skeletons that match final layout:
  - Sidebar: gray bars where group names will be (widths varying 60–90%) height 16–20px
  - Table rows: skeleton row blocks with animated shimmer
  - Cards: gray blocks for title and meta
- Global loader: small centered spinner in main area if entire page loading

Interaction spec
- After creating group:
  - API returns 201 + group object
  - Sidebar inserts new group at top with instant client-side optimistic state; highlight new group with subtle pulse ring (Accent) for 1.5s; set it active and open project creation modal for convenience
- After creating project:
  - Add to group's project list instantly and navigate to project page
- After upload:
  - Show in-progress upload card in upload zone with progress percent; on success, add document to top of project's document list with 2s highlight; no full page refresh
- After search:
  - Display results with 220ms staggered fade-in animation per result card and keyboard focus landing on first result
- Notifications and feedback:
  - Use non-blocking toast notifications bottom-right; duration 4000ms for info, 6000ms for undo-capable actions, sticky for errors until dismissed
  - Toast example: title (bold), one-line message, optional action button (Undo / View)
- Errors:
  - Inline error messages for validation; toasts for server errors. All server errors show a friendly short message and a details link that opens an expandable area with raw error (for debug mode only)
- Confirmations for destructive actions:
  - All deletes open modal with clear language ("This will permanently delete X. This cannot be undone.") and require pressing the Danger button. Also provide typed-confirm for severe actions (type resource name) when deleting groups.

Accessibility
- All interactive elements keyboard-focusable (tab order logical), focus rings use Accent with 3px outline
- Color contrast: primary text on surface must pass WCAG AA (meets with provided colors)
- Screen reader: meaningful ARIA labels on buttons, inputs have aria-describedby for helper text
- Modal dialogs trap focus; Esc closes modals

Developer Notes / Implementation hints
- Use CSS variables for colors and spacing so theme adjustments are easy
- Prefer data-driven lists (groups, projects) for easy optimistic updates
- Use a toast service / central store to manage notifications and undo actions
- Use accessible components from a design system (Radix UI or similar) for menus, dialogs and tooltips

Animations and timing
- Micro-interactions: 120–180ms ease (cubic-bezier(.2,.9,.3,1)) for hovers
- Modals, toasts: 160–220ms for entry/exit
- Staggered list animations: 60–90ms between items

What I inspected and test artifacts
- I opened the running dashboard at http://127.0.0.1:8001 and captured two screenshots: /tmp/ux-login.png and /tmp/ux-dashboard.png. These show the current login screen and the post-login dashboard.

Notes / Findings from inspection (brief)
- Login and dashboard reachable with admin/admin credentials; screenshots captured.
- Minor JS command returned error when exporting HTML with agent-browser CLI (get html requires selector). Screenshots are available and sufficient for visual audit.

End of spec.
