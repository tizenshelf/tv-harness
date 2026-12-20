# Which video a TV plays

For a person whose app plays video: which kinds of film each of Samsung's emulators plays, and how to test
it. A black video is often a fault of the emulator, not of your app.

```sh
./tvs check --video 5.0 9
```

`tvs check --video` installs a small app that plays six films of 3 seconds, made on this computer with `ffmpeg`:
MP4 with H.264, WebM with VP9, and as adaptive streaming (Media Source Extensions) H.264, VP9, H.264 with AAC sound, and
AV1. Only that one film has sound. For each TV it prints one line. Each film **plays**, is **refused** (the TV says that it cannot play it), or the TV **says yes,
does not play**. The last one is a fault of the TV: a website that asks first, as YouTube does, then sends a film
that stays black. Samsung's emulators from Tizen 5.5 say yes to AV1 and have no decoder for it, so YouTube's
player stays black there. Tizen 7 says yes to sound in adaptive streaming, and its player then looks only for the sound
decoder of a real TV, which the emulator does not have. These are not faults of your app.

## What the emulators play

As tested in December 2026:

| Tizen | MP4 H.264 | WebM VP9                | adaptive H.264 | adaptive VP9 | with AAC sound          | adaptive AV1            |
| ----- | --------- | ----------------------- | -------------- | ------------ | ----------------------- | ----------------------- |
| 3.0   | plays     | plays                   | plays          | refused      | plays                   | refused                 |
| 4.0   | plays     | plays                   | plays          | plays        | plays                   | refused                 |
| 5.0   | plays     | plays                   | plays          | plays        | plays                   | refused                 |
| 5.5   | plays     | plays                   | plays          | plays        | plays                   | says yes, does not play |
| 6.0   | plays     | plays                   | plays          | plays        | plays                   | says yes, does not play |
| 6.5   | plays     | plays                   | plays          | plays        | plays                   | says yes, does not play |
| 7     | plays     | plays                   | plays          | plays        | says yes, does not play | says yes, does not play |
| 8     | plays     | plays                   | plays          | plays        | plays                   | says yes, does not play |
| 9     | plays     | plays                   | plays          | plays        | plays                   | says yes, does not play |
| 10    | plays     | says yes, does not play | plays          | plays        | plays                   | says yes, does not play |

## Test the video of a website's app

To test the video of a website's app on such a TV, give its id:

```sh
./tvs check --video AbCdEfGhIj.App 9      # then choose a video: tvs view, or tvs key 9 OK
```

`tvs` opens the app with DevTools and makes its page answer "no" to AV1, as a TV without AV1 does. The website
then sends a kind of film that the emulator can play. `tvs` waits 120 seconds (`--wait`) and says whether a video
played. The answer is changed only in this command: every other command, and `tvs check` without `--video`, leaves
the page as the TV made it. It also works when the app shows the website in a frame, if the app's page may look into
that frame. On Tizen 7 no YouTube video plays, also with this answer, because of the sound.

While `tvs check --video` waits, do not use `tvs eval` or `tvs devtools` on that TV: its developer port has room for one
program.
