# URL and open-tab workflow

## Browser routing

If connected browser tools are available, read their browser skill and use their supported runtime. Reuse a tab for the exact URL rather than navigating an unrelated user tab. Check visible role-marked messages and login state before extracting. Follow restrictions on evaluation, DOM mutation, downloads, and screenshots.

The in-app browser may not expose `locator.screenshot()`, file saving, writable evaluation, network routing, or full upstream Playwright. Don't call undocumented methods. Use supported element/clip capture from actual DOM rectangles. Scroll via supported interactions. Read-only evaluation may serialize the identified conversation DOM; don't reach into cookies, hidden framework stores, or other tabs.

When browser tools are absent, state that and use `scripts/export_url.py` as described in [commands.md](commands.md). Its standalone Playwright methods are separate from in-app capabilities. Public/shared links are the easiest entrypoint. Don't publish a real conversation as a test fixture.

## Connected tab has the only authorized session

Preserve its DOM/content with permitted tools. A practical handoff is local saved HTML + resources, then `export_chat.py`. Capture rendered components before losing Canvas/blob state. Never fall back to exporting a login page in another browser.

If creating a local snapshot, retain conversation hierarchy, roles/IDs, authoritative code attributes, TeX annotations, CSS and resource base. Store actual screenshots/original images locally and replace their nodes with `<img src="assets/...">` at the same positions before offline conversion. Suppress replaced descendants to avoid repeating card text. Never manufacture pixels for uncaptured components.

Serialization, resource copying or capture may not be exposed by a runtime. Use its available extraction/capture primitives to produce equivalent artifacts and checks, or request saved HTML after establishing the URL route is blocked. The offline helper can't recover visuals from plain text alone.

## Completeness and screenshots

Find the message list's scroll container, not a code editor or sidebar. Load history upward and inspect both ends. Keep stable source IDs. If virtualization removes messages, capture batches before they unmount and merge by IDs and observed order, checking gaps/overlaps. If recovery fails, mark the export partial and state why.

Capture outermost meaningful cards after fonts/layout settle. With only clipped viewport capture, bring the component into view and derive its rectangle. For taller components, use supported element capture or overlapping tiles, reporting limitations. Don't silently crop bottoms. Restore the user's scroll position when feasible.

Keep SVG as vector only when self-contained. CSS-dependent HTML cards remain screenshots. Cross-origin frames, tainted Canvas, missing blobs, unloaded lazy images and collapsed UI states may be inaccessible; report the specific loss.

If authentication blocks the chat, offer one actionable choice: shared link, saved complete HTML/resources, or login in a dedicated browser. Publishing a private chat is never automatic or a prerequisite.
