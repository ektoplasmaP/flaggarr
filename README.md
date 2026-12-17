<p align="center"><picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/assets/logo-dark.png">
  <img src=".github/assets/logo-light.png" alt="flaggarr" width="380">
</picture></p>

flaggarr sets the audio track and the subtitle track that each film and episode
in Plex starts with. It uses rules that you set. The result is the same on each
TV, phone and browser, and it is not necessary to open a menu.

The rules are yours. You set these items:

- The languages that you understand, and the languages that you read.
- For each spoken language: no subtitles, subtitles in the same language, or
  subtitles in your language.
- If flaggarr can use forced subtitles, SDH subtitles, and Blu-ray and DVD
  picture subtitles, and in which order.
- The audio codec that flaggarr selects when a file has more than one.
- A second set of rules for titles that have a tag. For example, dubbed
  animation can use its own order.

Each person that you share your Plex server with can answer some questions and
get their own rules. The files stay yours.

Plex has no setting for this. Plex keeps the last track that a person selected
for a title. A new file comes with the default track that the release group
selected. flaggarr corrects the two problems. It sets the correct default tracks
in the file when the file arrives, and it corrects the selection that Plex keeps.

## What you need

- Plex, the media server. flaggarr sends requests to Plex to read new files
  again and to correct the saved track selection.
- Radarr (films) and Sonarr (series), the applications that download your
  library and put it in order. They tell flaggarr when a file arrives, and the
  original language of the file. Without them, flaggarr gets no new files and
  no original languages.
- Bazarr (optional), the application that gets subtitles for Radarr and Sonarr.
  When Bazarr tells flaggarr about each subtitle that it gets (step 9 below),
  Plex uses the new subtitle approximately 1 minute later. The cleanup job that
  removes subtitle files in unwanted languages also reads its tags from Bazarr.
- Docker. flaggarr operates as one container, next to your other containers.

The code is not specific to one type of host. But the default paths and the
time zone are for the host where flaggarr started. Change them as necessary
for your host.

[REFERENCE.md](REFERENCE.md) gives the details: what flaggarr does, the rules
and each script. [DEFAULTS.md](DEFAULTS.md) gives each setting, its default
value and its meaning.

## Install

A minimal `compose.yaml`:

```yaml
services:
  flaggarr:
    image: ghcr.io/ektoplasmap/flaggarr:latest
    container_name: flaggarr
    restart: unless-stopped
    ports:
      - 8899:8899
    volumes:
      - /path/to/flaggarr/config:/config
      - /path/to/media:/path/to/media
    environment:
      - TZ=Europe/Stockholm
      - PUID=1000
      - PGID=1000
```

| Line | Function |
|---|---|
| `image` | The ready-made image. `:latest` follows each release. |
| `container_name` | The name of the container. The `docker logs` and `docker exec` commands in this file use the name `flaggarr`. |
| `restart` | Docker starts flaggarr again after the host starts again. |
| `ports` | The web page and the webhook use port 8899. To use a different port on the host, change only the left number, for example `8080:8899`. |
| `/config` | The folder for the settings, the logs and the backups. flaggarr makes the contents when it starts for the first time. On Synology, for example `/volume1/docker/flaggarr/config`. |
| media | Your media library. Write the same path on the two sides of the colon, because Radarr and Sonarr send these paths in the webhook. On Synology, for example `/volume1/PlexMedia:/volume1/PlexMedia`. Add one line for each library folder. |
| `TZ` | Your time zone. The weekly scan starts at the time that you set, in this time zone. |
| `PUID`, `PGID` | The account that flaggarr uses. Use the account that your other *arr containers use. Over SSH, `id -u` and `id -g` show the numbers. 1000 is the first user on most Linux systems. On Synology, users start at 1026 and the group `users` is 100. On Unraid, use 99 and 100. Without these two lines, flaggarr operates as root. |

1. Make a folder for flaggarr with a `config` folder in it, and put a
   `compose.yaml` there. Give the account in `PUID` and `PGID` read and write
   access to `config` and to the media library.
2. Change the paths, `TZ`, `PUID` and `PGID` for your host.
3. Start flaggarr with `docker compose up -d`. On a NAS that has a container
   manager in its web interface, you can make a project for this folder instead.
4. Open `http://<the-host>:8899/`, for example `http://192.168.1.10:8899/`.
   Use your port if you changed it. First, flaggarr asks you to select a
   password. It shows nothing more until you do this. Then a **Quick start**
   wizard asks four questions. The other pages stay closed until you complete or
   skip the wizard.
5. Type the connection data under Connections (Plex, Radarr, Sonarr, Bazarr).
   flaggarr does not show a saved API key or token again. An empty field keeps
   the saved key. A new key replaces the saved key. **Remove** deletes the
   saved key.
6. Go to Media. **Media root** shows the library folders that `compose.yaml`
   mounts. Set **Movies root** and **Series root**, or click **Fetch from
   Radarr** and **Fetch from Sonarr** to set them. flaggarr ignores imports and files outside these folders.
7. Set your languages under Languages. Set the track types and codecs under
   Tracks.
8. In Radarr and Sonarr, add the webhook address from Automation, with the
   triggers On Import and On Upgrade. On Rename also works, and it is useful
   after you reorganize the library. Click Test in Radarr or Sonarr. When the
   message arrives, **Last heard** under Automation -> Listener shows "just
   now" for Radarr or Sonarr.
   Before you copy the addresses, set **Require a key** to on and save. Then
   other devices on the network cannot send false imports. If you set it to on
   later, paste the new addresses again.
9. If you use Bazarr, copy the command from Automation -> Listener -> Bazarr.
   Paste it into Bazarr -> Settings -> Subtitles -> Post-processing, and set it
   to on. Bazarr often finds subtitles some hours after the import. With this
   command, Plex uses each new subtitle approximately 1 minute after Bazarr
   gets it.

You can do a dry run of each job before it writes to your library. The cleanup
jobs obey the **Use quarantine** switch on the Cleanup page. When the switch is
on (the default), a job moves a file to the quarantine folder with a manifest,
and you can restore the file. When the switch is off, the cleanup jobs delete
files permanently. If **Clean up first** under Automation is on, the weekly scan
also does this without supervision.

The application is in `app/`, and the build copies it into the image. `config/`
contains the data of this installation: `settings.json`, `log/`, `backup/`,
`undo/`, `tag_map.json` and the password-reset files. flaggarr makes `config/` when it starts for the first time. git ignores `config/`, so a clone starts with the default settings.

## Update

Get the new image and start the container again. In Container Manager, go to
Project flaggarr -> Build. When there is nothing to build, this gets the new
image. On other hosts, use this command:

    docker compose pull && docker compose up -d

flaggarr reads the settings at each event, so it is not necessary to restart after you change a setting. But the code is in the image, so a new version
comes only with the new image.

To use a clone of this repository, change the `image:` line in `compose.yaml`
to `build: .`, as `compose.example.yaml` shows. Then build again after each pull. git
ignores your `compose.yaml`, so your own paths do not go into the repository.

## How it works

When Radarr or Sonarr adds a new download to the library, it sends a message (a
webhook) to flaggarr. Then flaggarr does these steps:

1. It sets the correct default audio track and subtitle track in the file. This
   step is for mkv files only, because other file formats cannot keep this mark.
2. It tells Plex to read the folder again.
3. It corrects the track that Plex keeps for the title.

Step 3 covers what the mark in the file cannot do. It covers external .srt
files, mp4, m4v and mov files, and titles that already have a selection in Plex.

The mark in the file is the same for all persons. But Plex keeps the track
selection for each account. flaggarr sets it one time for you, and one time for
each person that you share your server with, by the rules of that person. Thus,
four persons can watch the same film, and each person gets their own audio and
subtitles.

Each week, flaggarr does a scan of the full library and finds files that it did
not set before. The weekly scan can also set the Plex selections again for each
title. Two cleanup jobs remove subtitle files in unwanted languages, and subtitle
files that have no video file or that are copies.

All settings are on a web page on port 8899. The file `compose.yaml` contains
the items that the web page cannot set: the mounts, the port and the user.

## Each person who shares your Plex server

Each person that you share your server with can have their own rules.
flaggarr applies these rules for that account after it applies your rules. For
example, a child can get only dubbed audio, and a parent can get subtitles for
all titles.

Each person does their own setup. On the sign-in page, **Continue with Plex**
uses a PIN from plex.tv. Thus, no password goes to flaggarr. The person sees
one page of their own and nothing more. The page asks six questions:

1. Hearing: Is the person hard of hearing? If yes, subtitles are on for all
   languages, and the hearing-impaired version is first when there is one.
2. Languages: the languages that the person understands, in order.
3. Audio: the original language, or a version dubbed in the language of the
   person.
4. Subtitles: only for a foreign film, always, or never.
5. Forced: forced subtitles only when there is no full subtitle track, or also
   for languages that the person understands.
6. Finish: a summary, with *I'm happy with this* or *Fine-tune*.

**Fine-tune** opens the full editor. The editor has the same per-language
tables, subtitle types and codec rules that you have, and the answers of the
person are already in it. A link on the first screen, *Just use the
administrator's defaults*, keeps the profile of the person off. Then the person
uses your settings. When the person opens the page again later, the page shows
the saved settings, with *Start over*, *View summary* and *Fine-tune*.

The **Users** page shows all of this to you. It shows each account that you
share the server with, the accounts that did their own setup and when, and the
profile of each account. You can edit a profile. flaggarr asks you to confirm
first, because the account does not get a message about the change. You can
also reset one profile or all profiles to your settings.

Two settings under Tracks apply to all accounts, whatever their profiles
contain: **Never use image-based subtitles** and **Use tag rules for all
users**. **Demo mode** shows the guest page in a test area that saves nothing.

A profile has an effect only when it is on. If a profile is off, its answers
have no effect, and that account uses your settings.

## Sign-in

flaggarr writes to your media files, so it never operates without a password.

When you open the page for the first time, it asks you to select a password. It
shows nothing more: no settings, no jobs and no data until a password is set.
There is no user name. The password is the full sign-in. Imports continue to
work during this time, because the webhook from Radarr and Sonarr is not part of
the page.

After this, flaggarr asks for the password from all networks, the home network
also. **Require sign-in on local network** on the Security page is on by
default. Set it to off, and flaggarr does not ask for a password on the home
network. All other networks must still use the password.

flaggarr finds the home network from the address that the request came from. It
reads this address from the socket, never from a header, because the sender
writes `X-Forwarded-For` and `X-Real-IP`. Private address ranges, loopback and
overlay networks such as Tailscale are local. A public address is not local.
Thus, if your router sends port 8899 directly to the container, flaggarr treats
the requests as remote and asks for the password.

flaggarr cannot see one case. If Docker publishes the port through its userland
proxy, all requests come from the bridge gateway, and they look local. Because
of this, the switch is on by default.

After five incorrect passwords in sequence, flaggarr locks that address for five
minutes. When incorrect passwords come from many addresses at the same time, the
sign-in closes for all addresses for five minutes. The two locks are on by
default. You set them under Security.

**Log out** ends that session permanently. A copy of the cookie also becomes
invalid. **Sign out everyone** under Security ends all sessions at the same
time, on all devices and for all Plex accounts. A sign-in with Plex completes
only in the browser that started it.

If you forget the password, make an empty file `config/RESET_PASSWORD`. At the
next request, flaggarr sets a new random password and writes it to
`config/NEW_PASSWORD.txt`.

## The user that flaggarr uses

The container starts as root. It gives `/config` to the user in `PUID` and
`PGID`, and changes to that user before the application starts. Without
`PUID` and `PGID`, flaggarr operates as root. This works on all hosts, but it
gives flaggarr more access than necessary.

The account must have read and write access to the media library, because
mkvpropedit writes to the files and the cleanup jobs move them.

On a network share, the file owner is not always sufficient. A folder that you
make in the file manager of the host often uses an ACL, not the Unix owner. In
this case, flaggarr cannot write to `/config`, although the files have the
correct owner. Give the user read and write access in that file manager, for the
folder and all items in it. Do the same for the media share.

## The version

`VERSION` in `app/ui.py` is the only location of the version number. The footer
of the page reads it directly, so the footer is always correct. The build also
writes the number to the image as OCI metadata. `docker inspect` and Container
Manager show this value.

The published image gets the version from the same file. Each push to `main`
makes `:latest` and a tag with the number, for example `:0.86.13.0`. A new
number also gets a GitHub Release with a list of the merged changes. A security
repair has the label `critical` on its pull request.

The number has four parts:

| Part | Goes up for |
|---|---|
| 4th | repairs, security repairs and small corrections |
| 3rd | a new function or a clear improvement. The 4th part starts again at 0 |
| 2nd | a large rebuild. The parts after it start again at 0 |
| 1st | a new generation. 1.0.0.0 when flaggarr is stable |

To stay on one version, write that number in `compose.yaml`. `:latest` follows
each release. A push to the `dev` branch makes only `:dev`, so you can try a
change before the release.

Do not write the version in an image tag manually when you build the image
yourself. A manual tag does not change, and later it shows a different version
than the code. Because of this, `compose.example.yaml` has no version number,
and a usual build gives the image the label `dev`. To write the correct number,
let the build read the file:

    docker compose build --build-arg VERSION="$(sed -n 's/^VERSION *= *"\([^"]*\)".*/\1/p' app/ui.py)"

## Notes

- When the page shows Overview, Run, Log, Cleanup or Statistics, it keeps one
  event stream open. It gets new data only when the server tells it that
  something changed: a job starts or stops, an import arrives, or an undo
  operates. If the stream stops, the page gets new data every 5 seconds during a
  job, and one time each minute at other times. The **Refresh** link at the
  bottom of the menu gets new data when you click it.
- `docker logs -f flaggarr` shows what the listener does. The Log page shows the
  same lines.
- You start the weekly scan and the cleanup jobs from the Run page. To start a
  job from a shell, use this command:

      docker exec flaggarr sh /app/run_trashfiles_cleanup.sh apply

  `apply` moves files to quarantine. `delete` removes them permanently. All
  other values do a dry run. The job uses the same settings as the page.

## License

MIT. Refer to [LICENSE](LICENSE).
