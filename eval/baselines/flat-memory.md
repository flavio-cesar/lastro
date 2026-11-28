# Memory

## A conversion never writes over its source

A script that converts or transforms files writes to a separate output folder. It never writes to a path it received as an argument without checking it first.

**Why:** A conversion script wrote its results back to the paths it had read and replaced three source files. One of them had no backup.

**How to apply:** Back up any source that is not under version control before a script touches it. Compare the hash of the source afterwards. If a file is lost, look in the history of earlier agent sessions before giving it up: what an agent wrote is still there.

## A new account warms up before it posts links

An account with no history spends its first days with no links and few interactions. An agent does not comment in volume from it, and does not repeat the same link.

**Why:** A test account run by an agent commented nine times and repeated the same link in several threads in its first week, and its profile on one network was hidden from everyone else.

**How to apply:** Start with a few interactions a day and no links.

## A test account may post from its first day

An account created for an agent to run may comment and send messages from its first day.

**Why:** The account existed to test how an agent runs a profile on its own.

**How to apply:** Keep to the subjects the account is about.

## Answer in the owner's language

Every reply to the owner is in Brazilian Portuguese. That includes one-line status notes, notices about other sessions and summaries of tool output.

**Why:** The instruction was already in the workspace file, and short replies still came out in English.

**How to apply:** Check the language of every message before sending it. Technical terms and code names stay as they are; the sentence around them is in Portuguese.

## Big research goes to the agent with spare quota

Large research, surveys and first drafts go first to the agent with quota to spare. The main agent plans, decides and reviews.

**Why:** One research job used up most of the main agent's usage allowance and left planning and review waiting for the reset.

**How to apply:** Ask for a source per fact and for an explicit 'not found' where there is none. For web research on a deadline, start a small sub-agent at the same time and use whichever answers first.

## Check before you repeat an external action

Before redoing a post, a reply, a comment, a message or a form, open the profile, the thread or the sent folder and look for the exact text. Redo it only if it is not there.

**Why:** A post went out twice because the agent took an error message for a failure and posted again without looking.

**How to apply:** After you click send, wait for the confirmation before leaving the page. Reload and wait about 30 seconds: a post can show up late. After redoing, check again that there is only one. Never report that something was posted once without having looked.

## Check free memory before a heavy render

Before a long render or an upload, check how much memory is free. Run one render at a time. With less than 2 GB free, tell the owner before you start.

**Why:** With memory almost full, more render browsers made the render slower, not faster: each frame took about twice as long because of paging.

**How to apply:** Read the free physical memory first. Close idle tabs and servers of your own, then decide how many render workers fit.

## Close what you opened as soon as you are done

Close every terminal, preview server, dev server, watcher and background script the moment you are done with it, not at the end of the session. Close only what this session opened.

**Why:** A workstation ran out of memory with idle processes from several agent sessions still alive.

**How to apply:** When a check needed a server, stop the server before the next step. At the end, look for anything this session started that is still running. A process another session or app opened is not yours to close: find out what started it and ask the owner.

## Calls to the code host go in one batch

Commit locally as often as you like. Push once per session, at the end or when the owner says so. No one-off calls to the code host just to check something. If the work needs several calls, put them in one request and say first how many there are.

**Why:** Every call opened an approval prompt, and the owner runs several sessions at once. A session that made a dozen small calls was more than the owner could keep up with.

**How to apply:** A push already prints the range it sent, so no remote listing is needed to confirm it. Creating a repository waits for a moment when the owner is already there. Do not change the app's permissions yourself.

## Every agent session adds its own set of tool servers

Every agent session starts its own copy of every tool server, several hundred megabytes in all, and there is no way to share them. Add that to the memory in use before opening another session.

**Why:** The slowdown was traced to several sessions each running the same browser and 3D tool servers.

**How to apply:** Before opening a new session, add that amount to the memory in use. Archive idle sessions first.

## Every short video also goes out in a second language

Every short video also goes out in a second language: script and voice in both.

**Why:** The channel is published for viewers in two languages.

**How to apply:** Produce the script and the voice in both languages.

## Heavy tool servers run as one shared instance, in the hub

Each browser and 3D tool server runs as a single instance, in a shared hub, and every session connects to it over HTTP. Do not start a private copy of one of them.

**Why:** After the workstation ran out of memory, the heavy servers were moved to a single hub, so a new session no longer adds its own set.

**How to apply:** If a hub tool is missing or refuses the connection, check the hub's status and start it. Do not fall back to launching the server yourself. A server that keeps state per session stays out of the hub.

## Long videos are horizontal

A long video is rendered horizontal, 16:9, 1920x1080. Vertical is for short videos only.

**Why:** A long video was rendered with the vertical preset of the short video made just before it, and the mistake was only caught in review.

**How to apply:** If a request for a long video says vertical, confirm before producing. Titles, captions and the thumbnail are laid out for a wide screen.

## Make git fail fast in a shell with no window

In a shell with no window, run git so that it never waits for a person: turn off the terminal prompt and the credential helper's interactive mode. An agent never asks the credential helper for a token.

**Why:** A git command run by an agent opened a login window on the owner's screen and sat waiting for an answer until it timed out.

**How to apply:** Set GIT_TERMINAL_PROMPT=0 and GCM_INTERACTIVE=never. Read a public repository with the credential helper switched off. When a token is needed, pass it in an environment variable for that one command and keep it out of URLs and arguments.

## Measure one folder at a time

Do not run a recursive size scan over a large tree. Measure one folder at a time, only when you need the number, with a tool that lists without reading the files.

**Why:** A recursive scan kept the disk busy for most of an hour on a machine that was already short of memory, and was cancelled before it finished.

**How to apply:** Start from the folders you already suspect. Skip dependency and cache folders, or measure them alone.

## Music sits lower in long videos

In a long video the music sits 4 dB lower than in a short video and ambience 3 dB lower. Before rendering, the voice must be at least 6 dB over everything else in the worst 10% of speech.

**Why:** On a TV the voice of a long video was hard to follow: music, ambience and effects together ran over it in the hardest passages.

**How to apply:** Measure the voice against music, ambience and effects together, second by second, and go on only if the 10th percentile is at least +6 dB. Long videos are often watched on a TV, and a desk monitor is not what that audience hears.

## Music stays audible in short videos

In a short video the music bed has to be heard on a phone: keep it about 13 dB under the voice. Do not push it further down.

**Why:** With the bed mixed too far under the voice, the video sounded as if it had no music.

**How to apply:** Pick the track for the mood of each part of the story, from the tracks the owner approved. Let the strong moment land on the turn of the story, after a short silence.

## Never sync in mirror mode

Never copy folders with a mode that removes what is missing from the source: robocopy /MIR or /PURGE, rsync --delete, or wiping the destination first. Copy over the top and remove by hand what left the source.

**Why:** A mirror sync erased generated files a build step had written straight to the destination. The source never had them, and there was no recycle bin.

**How to apply:** Before any sync, list the destination and ask: is there anything here that exists only here? Count the files in the destination before and after. Tell the owner when you remove anything, even a generated file.

## Never use the emulator's clipboard

Never write to the clipboard inside the Android emulator, and never set the host's clipboard as a shortcut. To type accented text or emoji, set the text of the field through the accessibility interface.

**Why:** The emulator syncs its clipboard with the host. A caption the agent pasted replaced what the owner had just copied, and that cannot be undone.

**How to apply:** Use the project's helper that sets the field text directly. Touch only the emulator instance assigned to the agent.

## No wildcard internal certificate on the reverse proxy

Never add a wildcard site with an internal certificate to the reverse proxy. Previews live under one fixed address, and a site that goes live gets an exact entry of its own.

**Why:** A wildcard certificate policy covers every name that matches it. It was served to a second site on the same test server until the entry was removed.

**How to apply:** After every reload of the proxy, read the issuer of the live site's certificate and undo the change if it is not the public authority.

## One debug browser for everything

Browse only through the debug browser. The accounts used for work are signed in there.

**Why:** The agent had opened a fresh browser, where nothing was signed in.

**How to apply:** If the debug browser is closed, open it with its script. If that fails, say so instead of switching browsers.

## One debug browser per project

Each project has a debug browser of its own, with its own profile. Use the one that belongs to the project you are working on, and never sign an account of one project into the browser of another.

**Why:** A site would not keep two accounts logged in under one profile, and each login for one project dropped the session another project's scheduled check depended on.

**How to apply:** Look up the project's browser before you navigate. Several agents share these browsers: touch only the tabs you opened.

## One video, with other languages as extra audio tracks

Never render a second video for another language. Each video is rendered once, and every other language is an extra audio track fitted to the length of the original.

**Why:** Four second-language videos were rendered for nothing: the platform takes one video with extra audio tracks.

**How to apply:** For the other language produce only the script, the voice and the mixed audio file. Keep one folder per video, with the extra track in it. Check that the track is there before scheduling.

## Parallel agents work in separate worktrees

Agents that write code in parallel each get a git worktree of their own. Never run two of them in the same worktree at the same time, even on different files.

**Why:** Two agents committed at the same moment in one worktree and one commit absorbed the other's staged files under the wrong message.

**How to apply:** Add one worktree per agent and merge afterwards, or run them one after the other. If they already collided, the files are in the last commit: do not rewrite history while another agent is still committing.

## Preview locally, publish on the project's own server

Do not publish a page as a hosted artifact on a third-party service, not even as a private version for review. A preview runs locally, and the delivery goes to the project's own server.

**Why:** A draft published on a third-party host stayed public after the review until someone remembered to take it down.

**How to apply:** Skip the hosted option even when the tool suggests it. Ask where to publish only if the project has no server.

## Publish on the photo network through its business suite

Post and schedule on the photo network through its official business suite, never through the regular web app or an unofficial client. The regular app is for research.

**Why:** The regular web version cannot schedule, and the owner wants everything planned and measured in one place.

**How to apply:** Schedule at least 10 minutes ahead and check the planner afterwards. Never click publish a second time without checking the profile.

## Save the work to the cloud at the end of every session

At the end of every session, and before any long pause, save every folder that changed to the cloud: code and text to a private repository, media and raw files to the cloud drive. Secrets are never uploaded.

**Why:** A disk failed, and what existed only there was gone.

**How to apply:** Run the backup script on each folder that changed and check that the hashes match. A push is not a deploy. Removing anything from the cloud needs the owner's word.

## See whether the account already answered

Before replying to someone from an account that more than one session runs, search for what the account already sent to that person, in public replies and in direct messages. If there is anything, do not reply and do not message.

**Why:** Two sessions ran the same test account, and one replied to a comment the other had answered an hour before.

**How to apply:** Search by sender and recipient, newest first, and open the list of conversations. The profile's reply tab is not enough: it loads only a few items. If a reply is already there, say so and at most suggest the next step.

## See which process uses a folder before removing it

Before removing a folder under the application-data or profile directories, check whether a running process uses it. If one does, do not remove it.

**Why:** A disk cleanup removed a folder that looked like a leftover cache and was the profile of a running application.

**How to apply:** List the processes whose command line mentions the folder. A folder's name does not say what it is. To close a browser whose profile matters, ask it to close cleanly instead of ending the process.

## At most two agent tabs per browser

Keep at most two tabs of your own open in each browser. Before opening a third, close the oldest one you have finished with. Never close a tab in the middle of an upload, a scheduling step or a generation.

**Why:** Forgotten work tabs and idle preview servers filled the memory, and the machine froze while it paged to disk.

**How to apply:** Tabs the owner opened stay. Keep track of the tabs you opened and touch only those.

## Work frames stay off the cloud drive

Extracted frames, cut-outs, masks and review stills stay on the local disk. Only the final project, the raw footage, the code and the documents go to the cloud drive.

**Why:** Tens of thousands of work images and whole virtual environments were uploaded because the backup script sends everything version control ignores.

**How to apply:** Leave frame folders out of every upload. A project that is no longer active goes up as one compressed archive. Keep the raw footage before removing frames: frames are rebuilt from it.

## Write the time zone on every deadline

On every deadline, schedule or log entry with a time, write the time zone out. Do not take the system clock for the time the owner means: work it out from UTC.

**Why:** The system clock and the owner's deadlines are in different time zones, and a note written from the system clock carried the wrong hour.

**How to apply:** For a critical time, give it in the owner's zone, in UTC and on the system clock.
