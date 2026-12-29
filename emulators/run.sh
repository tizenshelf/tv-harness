#!/bin/bash
# run.sh <TV folder> <number>: runs Samsung's emulator for one TV on a display that nobody sees, until it
# gets a signal. tv.py starts it and gives TVS_HOME, TVS_PROGRAM (the emulator's folder), TVS_KERNEL (words for the kernel: patch-image.sh, settle.sh) and TVS_SAVE.
TV=$1; BIN=$TVS_PROGRAM/bin; HERE=$(cd "$(dirname "$0")" && pwd)
. "$HERE/display.sh"
# It ends after the emulator, so that the ports are free for the next one. The emulator is not asked to end: all that
# a TV wrote is thrown away, and its own shutdown took 1.5 to 10 seconds.
trap '[ -z "$EMULATOR" ] || { kill -KILL $EMULATOR 2>/dev/null; wait $EMULATOR; } 2>/dev/null; hide_display; kill $SAVER 2>/dev/null' EXIT; trap 'exit 143' INT TERM
EMULATOR=; SAVER=; GRAPHICS=; show_display $((77 + $2)) "$TV" || exit 1
# The programs in a save were started for the card or for the processor: each has a save of its own (tv.py, start).
[ -z "$TVS_SAVE" ] || ln -s "$TVS_SAVE-$GRAPHICS" "$TV/save"
[ -z "$TVS_SAVE" ] || [ -d "$TV/save/" ] || { echo "there is no save for $GRAPHICS"; exit 1; }
PLAIN=; [ "$GRAPHICS" != software ] || PLAIN=tvs_plain # patch-image.sh
export LD_LIBRARY_PATH=$BIN:$TVS_HOME/programs/usr/lib VIGS_SYNC_READ_PIXELS=1 # as Samsung's emulator.sh
# The window at full size in the corner: the TV's screen is 1920x1080 at 12,12 (keys.py, view.py).
printf '[General]\ncontroller.dock=34\ncontroller.index=0\nwindow.ontop=false\nwindow.scale=100\nwindow.x=0\nwindow.y=0\n' > "$TV/gui.property"
# The processor's own clock where this computer trusts it too: each look at the hpet clock, which is Samsung's setting,
# leaves the virtual machine (Home was complete after 81 s and not 12). In a virtual machine, and so in Windows' Linux,
# this computer's clock has another name, and the host makes it from the processor's.
CLOCK=clocksource=hpet
case $(cat /sys/devices/system/clocksource/clocksource0/current_clocksource 2>/dev/null) in
  tsc|kvm-clock|hyperv_clocksource_tsc_page) CLOCK="clocksource=tsc tsc=reliable" ;;
esac
ulimit -c 0 # the emulator dumps a 400 MB core at every stop
cd "$BIN" || exit 1
# loglevel=3: the kernel writes only what stops it to the serial port, which waits for each letter. "dmesg" in the TV has all.
# No "ip=" here, which Samsung's own start has: emuld in the TV then sets the address that the TV has already, some seconds
# after Home. The network was gone for a moment, an app that was opened in it got the window "no network", and an install failed.
# Without it the TV asks QEMU for its address once, before Home.
TMPDIR=$TV nice -n 10 ./emulator-x86_64 --conf "$TV/vm.conf" -q -append "vm_name=${TV##*/} console=ttyS0 video=LVDS-1:1920x1080-32@60 dpi=254 host_ip=10.0.2.2 $CLOCK consoleblank=0 loglevel=3 $PLAIN $TVS_KERNEL" &
EMULATOR=$!
# Each minute that less than a third of this computer's memory is free, the TV gives back what it does not use (tv.py).
(trap 'kill $!' TERM; while sleep 60 & wait $!; do
  awk '/^MemTotal/ { all = $2 } /^MemAvailable/ { exit !($2 < all / 3) }' /proc/meminfo && [ -e "$TV/ready" ] && python3 "$HERE/tv.py" "${TV##*/}"
done) >/dev/null 2>&1 &
SAVER=$!
wait $EMULATOR
