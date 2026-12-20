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
that stays black.

Samsung's emulators have such faults, and `tvs` repairs what it can on the disk that a TV starts from:

- From Tizen 6.0 on the image says yes to AV1 and has no decoder for it. `tvs` takes AV1 out of the image's table of
  decoders. The TV then refuses AV1, and YouTube sends VP9.
- Tizen 5.5 says yes to AV1 too, and the cause is not known. An app that asks with `isTypeSupported` gets a yes there.
- On every version `canPlayType` still answers "probably" for AV1. Ask with `MediaSource.isTypeSupported`.
- Tizen 10 did not play a WebM file: it has two programs that read WebM and took the wrong one. `tvs` makes the player
  take the other one. We do not know if a real TV with Tizen 10 plays a WebM file.
- Tizen 7 has no sound in adaptive streaming, with AAC and with Opus. Its player looks only for the sound decoder of a
  real TV, which the emulator does not have. A video with sound stops there with an error, so no YouTube video
  plays on Tizen 7. A file with sound (MP4, WebM) plays. We found no repair.

These are not faults of your app.

## What the emulators play

As tested in December 2026:

| Tizen | MP4 H.264 | WebM VP9 | adaptive H.264 | adaptive VP9 | with AAC sound          | adaptive AV1            |
| ----- | --------- | -------- | -------------- | ------------ | ----------------------- | ----------------------- |
| 3.0   | plays     | plays    | plays          | refused      | plays                   | refused                 |
| 4.0   | plays     | plays    | plays          | plays        | plays                   | refused                 |
| 5.0   | plays     | plays    | plays          | plays        | plays                   | refused                 |
| 5.5   | plays     | plays    | plays          | plays        | plays                   | says yes, does not play |
| 6.0   | plays     | plays    | plays          | plays        | plays                   | refused                 |
| 6.5   | plays     | plays    | plays          | plays        | plays                   | refused                 |
| 7     | plays     | plays    | plays          | plays        | says yes, does not play | refused                 |
| 8     | plays     | plays    | plays          | plays        | plays                   | refused                 |
| 9     | plays     | plays    | plays          | plays        | plays                   | refused                 |
| 10    | plays     | plays    | plays          | plays        | plays                   | refused                 |

YouTube (youtube.com/tv, signed out) played a video for 60 seconds on every version but 5.5 and 7. On 5.5 it sends AV1.

## Test the video of a website's app

To test the video of a website's app on such a TV, give its id:

```sh
./tvs check --video AbCdEfGhIj.App 9      # then choose a video: tvs view, or tvs key 9 OK
```

`tvs` opens the app with DevTools, waits 120 seconds (`--wait`) and says whether a video played. The page is only
asked; it also works when the app shows the website in a frame, if the app's page may look into that frame.

Tizen 5.5 is different: there `tvs` makes the page answer "no" to AV1, as a TV without AV1 does, so that the website
sends a kind of film that the emulator can play. The answer is changed only in this command: every other command,
and `tvs check` without `--video`, leaves the page as the TV made it.

The first video after a start waits until `tvs` has stopped Live TV, which holds the TV's video scaler for some
seconds after the start.

While `tvs check --video` waits, do not use `tvs eval` or `tvs devtools` on that TV: its developer port has room for one
program.
