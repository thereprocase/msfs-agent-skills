---
name: agent-collaboration-for-scenery
description: Coordinate scenery work between an orchestrating agent, a second modelling agent and the owner, and publish the result. Use when briefing another agent, relaying owner feedback, reporting progress or failure, or preparing a public repository.
---

# Collaboration and publishing

Terms: `<project>` is the scenery project folder and `<package>` the package name. "The owner" is the person
the scenery is made for; decisions marked as the owner's are not the agent's to make.

## Briefing a modelling agent

- One brief file per topic, in the agent's working folder, written to be read cold: the goal, what is
  already known, the references to read, the rules, the deliverables.
- Deliverables are concrete: script paths, output paths, render names and cameras, LOD limits, a comparison
  document, a commit.
- Ask for rounds (build, render, compare, fix) and a minimum number of them.
- Give numbers with their origin: the owner's dimension, a drawing's dimension, or the briefing agent's own
  default. Label defaults as such and ask for them to be checked.
- Limits go in every brief: work only in this folder, no installs, no accounts, no push, reference only.
- Relay owner feedback the same turn, in the owner's terms plus the concrete fix. Clarify which element is
  meant before sending a broad correction.
- When the owner narrows scope (bare interior before furniture), replace the earlier instruction explicitly.

## Verify, do not relay

- Open the renders before describing them. Say which were opened and which were only forwarded.
- Count triangles and file sizes from the files. Label the other agent's estimates as estimates.
- Read the agent's own notes for what it flagged as unresolved.
- Check claims of fit ("within a percent") before repeating them as fact.
- State the limit as a number before the work starts, and check the result by a measurement or a run. A helper's own "passed"
  is not a check: in one trial its tests held the same guessed number as its code, and passed (observed).

## Working with the owner

- Send images early and often; a render answers faster than a description.
- Lead with what changed and what is still wrong. Do not call something fixed from a distant capture.
- Report failures plainly, with the dead ends, so they are not retried.
- When the owner's eye disagrees with a conclusion, re-check close up before answering. In one project a
  feature reported absent was visible in the capture the owner pointed at.
- Record standing rules the owner states; when one is contradicted, say old rule, new input, new rule.
- Ask before anything hard to reverse or outward-facing. A go-ahead covers the action named, not the next one.

## Shared machine hygiene

- Stop only processes you started, by process ID. Never kill by name pattern.
- Move superseded generator scripts that you created into `<project>/_archive/`, listing them first. Ask the owner before moving anything else. In one project a stale generator run overwrote hand-made output.
- One build at a time in the simulator; do not edit files a running build is reading.
- Temporary experiments stay uncommitted; say so.

## Publishing a repository

- Publish from a separate working copy with a fresh history, not the working repository.
- Leave out: reference material of any kind, briefs and conversation notes, binary scene files that can
  embed local paths, caches.
- Scan every file, including hidden folders, with a text search for `@`, phone-number patterns, personal
  names, backslashes and drive-letter patterns, user folders, IPv4 patterns, session links and tool names.
  Remove third-party contact details too.
- Strip metadata from images; render outputs can carry the local project path and a timestamp.
- Use a no-reply author address. Check commit messages and files for tool or session attribution and
  remove it unless the owner wants it.
- If the owner wants sources left out, remove source lists and strip citations from documents and code
  comments; confirm the code still compiles.
- Choose the licence with the owner; add the full official text and a one-paragraph summary of how to credit.
- Do not rewrite published history on your own. If the owner asks for something to be removed after the
  first push, confirm it with them first, do it only while the repository is new, force-push only after the owner names that action, and say that it
  was done.
- State what is not included and what has not been tested.
