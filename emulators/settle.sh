#!/bin/bash
# What a TV needs after each start of its system, also after a restart from inside. It runs in the TV, as the service
# tvs-settle (patch-image.sh). When it has made /run/tvs.settled, no window of the start comes any more, and an app can be
# installed, opened and play a film. tv.py waits for that file before it does something in the TV for a person.
#   /run/tvs.live-tv, or tvs_live_tv for the kernel: Live TV stays on (tvs start --live-tv)

# The program that sets the picture and the sound (avocd) waits for sound card 0, and the emulator's is card 2. Without this
# name each film kept the video scaler for 25 seconds, and the next app that wanted it got the window "Resource Allocation
# Failure". On Tizen 3.0 and 4.0 no film played.
[ -e /dev/snd/controlC0 ] || ln -s controlC2 /dev/snd/controlC0

# Samsung's library looks for the tuner ten times a second, and gives up after 5 to 15 seconds, in each program that asks which
# tuner the TV has: on Tizen 6.5 to 10 also in the one that opens Home. The emulator has no tuner. This name ends the wait.
# Not on Tizen 4.0: its Live TV service then tries to tune for ever, with a whole processor and a full log.
if ! grep -q '^VERSION_ID=4' /etc/os-release; then
  mkdir -p /dev/dvb/adapter0
  [ -e /dev/dvb/adapter0/frontend0 ] || ln -s /dev/null /dev/dvb/adapter0/frontend0
fi

# Samsung's images of Tizen 7 to 10 are muted, and the TV shows its sign for that over every app.
until vconftool set -t int file/private/sound/volume/MasterMuteOn 0 -f >/dev/null 2>&1; do sleep 0.2; done &

# A TV that waits to be saved has no screen yet (tv.py, keep).
if grep -q tvs_hold /proc/cmdline; then while [ ! -e /run/tvs.go ]; do sleep 0.1; done; fi

# The TV's log in a file, for "tvs log".
dlogutil -v time -f /opt/usr/home/owner/share/boot.log -r 16384 -n 2 >/dev/null 2>&1 &

# A name server that answers, when the image names none.
grep -q "^nameserver [0-9]" /etc/resolv.conf || echo nameserver 10.0.2.3 > /etc/resolv.conf

# The emulator gives these old kernels nothing to make random numbers from, and they let a reader of /dev/random wait for
# it: an app then hung in its start.
ln -f /dev/urandom /dev/random

# Samsung's Home reads the emulator's model from this file. In the images of Tizen 9 and 10 only system programs may read
# it, and the side bar of Home ended at each of its starts. The image of Tizen 6.0 lets every program read it, as here.
[ ! -e /etc/prd_info.ini ] || chsmack -a _ /etc/prd_info.ini

# The images list DRM systems (Widevine, PlayReady, on some versions ClearKey) whose library is missing or an empty one:
# the TV's loader finds no EntryFn_getFactory in it. The browser then crashes when a page asks for such a system (Tizen
# 4.0) or makes a session in it (5.0 to 10), which YouTube does in some of its starts. Without them in the list the TV
# refuses the page, as a TV without that DRM system does.
for f in /opt/usr/apps/ieme/plugin/*.so; do grep -q EntryFn_getFactory "$f" 2>/dev/null || rm -f "$f"; done

# Samsung's own server for the REST port and the remote (3.0 to 5.0; later images have none) waits in a part of the start
# that a fast start leaves out.
[ ! -x /usr/bin/msf-server ] || systemctl start --no-block remote-server msf-server

# sdbd tells the emulator every second that it is there, and each of these packets leaves a thread in the emulator. After
# some hours with ten TVs this computer had no threads left, and TVs crashed. (Tizen 3.0 loads the rules of its own
# firewall later, and only these stay.)
rule="OUTPUT -d 10.0.2.2 -p udp --dport 26100:26299 -j DROP" rules=/etc/nether/nether.rules
iptables -C $rule 2>/dev/null || iptables -I $rule
[ ! -e $rules ] || grep -q 26100:26299 $rules || sed -i "/^\*filter/,/^COMMIT/s/^COMMIT/-I $rule\n&/" $rules

# The TV starts its installer up to a minute after Home, and sometimes starts it again.
installer() { [ -e /run/was_ready ] && pidof webappservice; }
until first=$(installer) && sleep 2 && [ "$(installer)" = "$first" ]; do
  systemctl start --no-block org.tizen.webappservice
  sleep 0.5
done

# The start of a TV ends with two windows: Home (csfs, on Tizen 3.0 firstscreen) and the viewer of Live TV, behind it or over it.
# An app that was opened before them was covered.
shown() { # the command lines of all programs with a window on the screen
  cat /dev/null $(enlightenment_info -topvwins 2>/dev/null | awk '/EC list/ { exit } { for (i = 9; i <= NF; i++) if ($i == "V") print "/proc/" $4 "/cmdline" }') 2>/dev/null | tr '\0' ' '
}
# Without the window manager nothing is ever drawn. That of Tizen 5.0 can hang in its own start (patch-image.sh), and then it answers
# nobody: tv.py says so in place of "settled". One that runs answers in some milliseconds, also under load.
answers() {
  dbus-send --system --print-reply --reply-timeout=5000 --dest=org.enlightenment.wm / org.freedesktop.DBus.Peer.Ping >/dev/null 2>&1
}
answered=$SECONDS
for _ in $(seq 600); do
  windows=$(shown)
  [[ $windows == *tv-viewer* && $windows =~ csfs|firstscreen ]] && break
  if answers; then answered=$SECONDS; fi
  if [ $((SECONDS - answered)) -ge 10 ]; then touch /run/tvs.no-window-manager; break; fi
  sleep 0.2
done

# Live TV only shows a test picture here, and uses the processor and the video scaler. It goes only now: without it Tizen 3.0 and
# 4.0 have no Home and no Apps.
if [ ! -e /run/tvs.live-tv ] && ! grep -q tvs_live_tv /proc/cmdline; then
  # To Tizen 6.0 Home is a bar over the viewer, and the Home key needs it. From 6.5 Home fills the screen, and opens the viewer
  # over the app that is open. Until the next start of the system the viewer is then a program that only sleeps: the TV starts
  # one that has ended again and again.
  if ! grep -qE '^VERSION_ID=([345]|6\.0)' /etc/os-release; then
    printf '#!/bin/sh\nexec sleep 1000000\n' > /run/tvs.viewer
    chmod 755 /run/tvs.viewer
    chsmack -a _ /run/tvs.viewer
    mount --bind /run/tvs.viewer /usr/apps/org.tizen.tv-viewer/bin/tv-viewer
    kill $(pidof tv-viewer)
  fi
  # The new service plays nothing. There must be one: Home asks it something when an app covers it, and without an answer it hangs for
  # 100 seconds, with the Home key.
  systemctl try-restart tvs_deamon aaa_tvs_deamon
fi 2>/dev/null

# An app that is opened without a network gets a window of the TV over it that says so. The TV asks QEMU for its address.
until awk '$2 == "00000000" { found = 1 } END { exit !found }' /proc/net/route; do sleep 0.2; done

touch /run/tvs.settled
wait # the log is a part of this service
