# display.sh, read by run.sh: gives a TV a display of its own that nobody sees, 2200x1300, drawn by the
# graphics card when that works here and by the processor when not.
#   show_display <number> <TV folder>    sets DISPLAY and GRAPHICS, and writes who draws and why
#   hide_display                         ends it
# The emulator needs the card's own OpenGL driver. Xvfb does not offer that driver, so the hidden display
# is Xwayland inside Weston, which has no screen. (Mesa's other way to the card, Zink on Xvfb, flashed
# grey boxes.) It is used only after gpu-probe.py has drawn on it. TVS_GRAPHICS=software or gpu decides
# by hand. Where nothing can be installed, weston and Xwayland may be in $TVS_HOME/programs/usr.
PARTS=
E=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
MINE=$TVS_HOME/programs
OWN=$MINE/usr/lib:$MINE/usr/lib/weston
program() { # <name>: the system's program, else the copy in programs/
  command -v "$1" || { [ -x "$MINE/usr/bin/$1" ] && echo "$MINE/usr/bin/$1"; }
}

run_part() { # <log> <program> ...: a program of programs/ gets its own libraries, the system's none
  local log=$1; shift
  case " $* " in
    *" $MINE/"*) local modules; modules=$(for m in "$MINE"/usr/lib/libweston-*/*.so "$MINE"/usr/lib/weston/*.so; do printf '%s=%s;' "${m##*/}" "$m"; done)
      LD_LIBRARY_PATH=$OWN WESTON_MODULE_MAP=$modules "$@" >"$log" 2>&1 & ;;
    *) "$@" >"$log" 2>&1 & ;;
  esac
  PARTS="$! $PARTS"
}

appears() { # <socket> <pid>: waits for the socket, at most 10 s, or until the program has ended
  # Windows' Linux gives a socket folder of X that nobody can write to: there X listens on the name only
  for _ in $(seq 500); do { [ -S "$1" ] || grep -q "@$1\$" /proc/net/unix; } && return 0; kill -0 "$2" 2>/dev/null || return 1; sleep 0.02; done; return 1
}

card_draws() { # <number> <program> ...: draws a test picture on the display. Sets WHY to the card, or to why not and returns 1
  # It takes half of the time that a display needs, so a good answer holds until this computer starts again, or the card,
  # these programs or the drivers change: an update of a driver changes the time of its folder.
  local mark drawn known=$TVS_HOME/.card number=$1; shift
  mark=$({ cat /proc/sys/kernel/random/boot_id; env | grep -E '^(MESA|LIBGL|GALLIUM|DRI|__GL|__EGL|AMD|INTEL|VK|LD_)' | sort
    stat -L -c '%n %i %Y %Z %s' "$@" "$E/gpu-probe.py" /dev/dri/renderD* /usr/lib /usr/lib64 /usr/lib*/dri /usr/lib/*-linux-gnu /usr/lib/*-linux-gnu/dri 2>/dev/null; } | cksum)
  if [ "$(head -n 1 "$known" 2>/dev/null)" = "$mark" ]; then WHY=$(tail -n 1 "$known"); return; fi
  drawn=$(env -u LIBGL_ALWAYS_SOFTWARE DISPLAY=":$number" timeout 20 python3 -I "$E/gpu-probe.py" 2>&1) ||
    { WHY="the graphics card failed a test picture: $(grep -m 1 'X Error' <<<"$drawn" || tail -n 1 <<<"$drawn")"; return 1; }
  drawn=$(tail -n 1 <<<"$drawn")
  case $drawn in *llvmpipe*|*softpipe*|*swrast*|*"Software Rasterizer"*) WHY="the only OpenGL driver here draws with the processor"; return 1 ;; esac
  WHY=${drawn%% |*}
  printf '%s\n' "$mark" "$WHY" > "$known.$$" && mv "$known.$$" "$known"
  return 0
}

lacks() { # <program> <its output> <else>: sets WHY to the library that a program did not find, or to the third word
  local library; library=$(grep -oE '[^ :/]+\.so[^ :]*: cannot open' <<<"$2" | head -n 1)
  WHY=$3; [ -z "$library" ] || WHY="$1 needs ${library%%:*}, which this computer does not have"
  [ -z "$library" ] || [[ $(program "$1") != "$MINE"/* ]] || WHY="the copy of $1 in the folder programs needs ${library%%:*}, which this computer does not have"
}

hide_display() { # gone when it returns: the next TV can have the display. One that hangs gets 2 seconds
  [ -z "$PARTS" ] || { kill $PARTS; (sleep 2; kill -KILL $PARTS) >/dev/null & wait $PARTS; kill $!; } 2>/dev/null; PARTS=
}

card_display() { # <number> <folder>: sets WHY and returns 1 when the card cannot be used
  local number=$1 log=$2/logs weston xwayland node
  for node in /dev/dri/renderD*; do [ -r "$node" ] && [ -w "$node" ] && break; node=; done
  [ -n "$node" ] || { WHY="no graphics card that this user may use"; return 1; }
  weston=$(program weston); xwayland=$(program Xwayland)
  [ -n "$weston" ] && [ -n "$xwayland" ] || { WHY="weston or Xwayland is not installed"; return 1; }
  # the help is kept first: grep -q ends early, and pipefail would take that for a failure
  local help; help=$(LD_LIBRARY_PATH=$([[ $xwayland = "$MINE"/* ]] && echo "$OWN") "$xwayland" -help 2>&1)
  grep -q -- '-geometry' <<<"$help" || { lacks Xwayland "$help" "Xwayland is older than 23.1"; return 1; }
  help=$(LD_LIBRARY_PATH=$([[ $weston = "$MINE"/* ]] && echo "$OWN") "$weston" --help 2>&1)
  local gl=--use-gl; grep -q -- '--renderer' <<<"$help" && gl=--renderer=gl
  export XDG_RUNTIME_DIR=${XDG_RUNTIME_DIR:-$(mktemp -d)}
  rm -f "$XDG_RUNTIME_DIR/tvs-$number" "$XDG_RUNTIME_DIR/tvs-$number.lock"
  run_part "$log/weston.log" env -u DISPLAY -u WAYLAND_DISPLAY "$weston" --no-config --backend=headless "$gl" --width=2200 --height=1300 \
    --shell=kiosk-shell.so --socket="tvs-$number" --idle-time=0
  appears "$XDG_RUNTIME_DIR/tvs-$number" "${PARTS%% *}" || { lacks weston "$(<"$log/weston.log")" "weston did not start"; return 1; }
  run_part "$log/xwayland.log" env WAYLAND_DISPLAY="tvs-$number" "$xwayland" ":$number" -geometry 2200x1300 -noreset
  appears "/tmp/.X11-unix/X$number" "${PARTS%% *}" || { lacks Xwayland "$(<"$log/xwayland.log")" "Xwayland did not start"; return 1; }
  card_draws "$number" "$weston" "$xwayland"
}

show_display() {
  mkdir -p "$2/logs"; unset LIBGL_ALWAYS_SOFTWARE
  if [ "${TVS_GRAPHICS:-auto}" = software ]; then WHY="asked for with TVS_GRAPHICS"
  elif [ "${TVS_GRAPHICS:-auto}" = failed ]; then rm -f "$TVS_HOME/.card"; WHY="the emulator ended when the graphics card drew this TV"
  elif card_display "$1" "$2"; then GRAPHICS=gpu
  else
    hide_display
    [ "${TVS_GRAPHICS:-auto}" != gpu ] || { echo "graphics: $WHY"; return 1; }
    for _ in $(seq 100); do [ -S "/tmp/.X11-unix/X$1" ] || break; sleep 0.05; done
  fi
  if [ "${GRAPHICS:=software}" = software ]; then
    export LIBGL_ALWAYS_SOFTWARE=1
    # Xvfb 26.1 keeps the pointer inside a monitor of 1280 points, and the TV's remote (keys.py) is to the right of
    # it, unless it is told how large the monitor is. Older versions have no monitor and do not know the option.
    local whole=(); [[ $(Xvfb -help 2>&1) != *-crtcs* ]] || whole=(-crtcs 1@2200x1300)
    run_part "$2/logs/xvfb.log" Xvfb ":$1" -screen 0 2200x1300x24 +extension GLX "${whole[@]}"
    appears "/tmp/.X11-unix/X$1" "${PARTS%% *}" || { echo "graphics: Xvfb did not start, see $2/logs/xvfb.log"; return 1; }
  fi
  export DISPLAY=:$1; echo "$GRAPHICS: $WHY" | tee "$2/graphics"
}
