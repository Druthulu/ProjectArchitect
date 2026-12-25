# Team and Enterprise

This page is for you if you sign in to Claude Code with a Team or Enterprise login, or if your computer has managed
settings (an admin installed a `managed-settings.json` or `managed-mcp.json` file), on any plan. On a Pro, Max or Ultra
login on a computer without managed settings, none of this applies.

## Why Project Architect needs your admin

On those logins and computers, Claude Code loads a built-in guard, `cc-plugin-sec-default`. You can't turn it off. It
passes over some hooks of the mods you install yourself, and Project Architect's two mods, `pa` and `pa-watch`, need
those hooks:

- refusing `/compact` and auto-compact
- the display trim that keeps Claude Code's memory down
- picking up again after `/clear` or a resume
- update notices
- `/model` switches
- tracking permission dialogs
- pasted images

Without them Project Architect can't work as designed: its display trim would turn into a real model compaction,
which could fill the main session until every message failed with "Context limit reached" (GitHub #28). So it doesn't
run there until your admin sets it up ([If it isn't set up](#if-it-isnt-set-up)).

## The supported setup: Project Architect's mods as your organization's

Ask your admin to add these keys to your organization's managed settings. Claude Code then counts Project Architect's
mods as your organization's and runs all of their hooks:

```json
{
  "extraKnownMarketplaces": {
    "pa3": { "source": { "source": "directory", "path": "~/.claude/pa3/mod" } }
  },
  "enabledPlugins": { "pa@pa3": true, "pa-watch@pa3": true },
  "appendPlugins": ["pa@pa3", "pa-watch@pa3"]
}
```

- **One value for everyone.** Claude Code turns a leading `~/` in this path into each person's own home folder, on
  Windows, macOS, Linux and WSL, so the same keys work for every Project Architect user in your organization, sent
  from the claude.ai admin console or placed by device management. Write `~/` with a forward slash; `$HOME` and
  `~\` are not expanded. Tested on Claude Code 2.1.337: with `~/.claude/pa3/mod` both mods load as the organization's;
  with a wrong path, or with no marketplace in managed settings, Claude Code does not treat them as the organization's
  and skips their hooks.
- **Project Architect in its default place.** `~/.claude/pa3/mod` is where the installer puts it. If someone
  installed it with `CLAUDE_CONFIG_DIR` set, their copy is in `<that folder>/pa3/mod` instead: the path is wherever
  Project Architect itself is installed, whatever profile folder Claude Code later runs with. That person needs a
  policy with their absolute path.
- **The folder stays writable.** Claude Code's guide suggests a folder only an administrator can write to.
  Project Architect updates itself in this folder, so the person who runs it must be able to write there. That
  trade-off is your organization's call.
- **`appendPlugins` leaves the built-in guard as it is** for every other mod. If you use `prependPlugins` instead,
  also list `sec-default@builtin` in it, or the guard is removed.

Claude Code's guide for admins: [Manage mods for your organization](https://code.claude.com/docs/en/plugins/mods/admin).

## What your admin is trusting

As your organization's, Project Architect's mods run all of their hooks with your access to files, processes and the
network, as any mod does. It installs and updates only to a release tag signed with one of the developer's two keys,
which are pinned in its installed code; it fetches only from its public repository, and checks the clone's source
before every fetch. Each release is scanned on VirusTotal before it's published, and the signed tag carries the
build's SHA-256 and the scan's link. A release that fails any of these checks is refused, and Project Architect says
so. The details, the keys and every release's report are on the [Security](Security) page. Signing covers what it
downloads; it doesn't stop someone who can already write to your Project Architect folder from changing it, which is
why Claude Code's guide asks who can write there.

## On a computer your company doesn't manage

If your organization's admin console sends no managed settings (`/status` in Claude Code, `Setting sources`), you can
put the same three keys in the local managed settings file yourself, with admin rights on your computer:
`/Library/Application Support/ClaudeCode/managed-settings.json` on macOS, `/etc/claude-code/managed-settings.json` on
Linux and WSL, `C:\Program Files\ClaudeCode\managed-settings.json` on Windows. Then restart Claude Code. Know what it
means first:

- It declares Project Architect to be your organization's software when only you approved it. Tell your admin.
- Claude Code reads the first managed source that has any settings, and the admin console comes first: if your
  organization later sends any, this file is ignored and Project Architect goes back to its "not set up" message.
- The file applies to every login on that computer, not only the Team or Enterprise one.

Thanks to marcoabreu for this route and for testing the setup on an Enterprise login (GitHub #28).

## Check that it worked

Open `/plugin`: the note "Its hooks on … do not run here" is gone for `pa` and `pa-watch`. Or start `claude --debug`
and find the line `hooks module pa@pa3 loaded` with `tier append`.

## Not supported

`allowManagedHooksOnly`. It also stops the hooks in your own settings file, and Project Architect's session start,
updates and checks run there.

## If it isn't set up

Project Architect checks at every session start. Where the guard is loaded and its mods aren't your organization's,
or where `allowManagedHooksOnly` is on, it does nothing in that session and answers every message with what's wrong
and a link to this page, instead of running half-working. Once your admin has made the change, start Claude Code
again (`/exit`, then `claude`). Project Architect also refuses any compaction that reaches Claude Code itself, so a
display trim that nobody answered is skipped instead of run on a model.
