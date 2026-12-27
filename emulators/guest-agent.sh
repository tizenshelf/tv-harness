#!/bin/bash
# guest-agent.sh: runs commands as root inside the TV, over its second serial port (rootsh.py is the
# other end; patch-image.sh puts this into the image). Each request is one line:
#   Q <id> <seconds> <cksum of "id seconds text"> <text: the command as base64>
# The answer: B<id>, the output, E<id>:<exit code>:<cksum of the output>.
# While the TV boots, other programs open the same port and clear it, so bytes get lost both ways. A line
# that arrives damaged is answered with N and not run. An id that comes again gets its answer again, and
# runs only once. A command still running after its seconds is ended with every program that it started, and its
# output goes: nobody waits for it any more. Each command has an output file of its own, so a program that was left
# behind on purpose writes into no other answer. The port carries 30 to 60 KB in a second, and no other command gets
# an answer meanwhile: an output that would take longer than a minute is not sent.
stty raw -echo
rm -f /tmp/.tsroot*
last=
while true; do
  read -r tag id limit sum text || { sleep 1; continue; }
  [ -n "$tag" ] || continue
  set -- $(printf '%s %s %s' "$id" "$limit" "$text" | cksum)
  if [ "$tag" != Q ] || [ "$1" != "$sum" ]; then printf '\nN\n'; continue; fi
  if [ "$id" != "$last" ]; then
    rm -f "/tmp/.tsroot.$last"
    last=$id out=/tmp/.tsroot.$id
    printf %s "$text" | base64 -d > /tmp/.tsroot
    setsid bash /tmp/.tsroot </dev/null >"$out" 2>&1 &
    job=$!
    setsid bash -c 'sleep "$0"; : > /tmp/.tsroot.late; kill -9 -- "-$1"' "$limit" "$job" >/dev/null 2>&1 &
    guard=$!
    wait "$job" 2>/dev/null
    code=$?
    { kill -- "-$guard" || kill "$guard"; } 2>/dev/null # it leads its group as soon as setsid runs
    [ -e "$out" ] && [ ! -e /tmp/.tsroot.late ] || { rm -f /tmp/.tsroot.late; : > "$out"; } # or the command emptied /tmp
    size=$(wc -c < "$out")
    [ "$size" -le 2000000 ] || { code=1; echo "the command printed $size bytes, and a TV can send 2000000: print less, for example with | tail -n 5000" > "$out"; }
  fi
  stty raw -echo
  set -- $(cksum < "$out")
  printf '\nB%s\n' "$id"
  cat "$out"
  printf '\nE%s:%s:%s\n' "$id" "$code" "$1"
done
