#!/bin/bash
# patch-image.sh <Samsung's image> <work folder>: makes <work folder>/disk.raw, a copy of the image with
#  - this computer's two test root certificates trusted, so that the TV installs apps signed by sign.py.
#    The distributor's is at "partner" level, which some privileges and app settings need;
#  - /usr/lib/tizen-extensions-crosswalk{,-service} linked to /usr/lib64 (Tizen 10): the image names the
#    first and has the second, and without it every web service gets empty tizen.* objects;
#  - root commands over the second serial port (guest-agent.sh);
#  - what a TV needs after each start of its system (settle.sh);
#  - round corners on Tizen 8 to 10, as on a TV;
#  - a window manager that waits for /run/tvs.go when the kernel was started with "tvs_hold" (tv.py, keep).
#    Such a TV has no /dev/yagl yet: Tizen 3.0 to 5.5 would choose an OpenGL library that draws nothing;
#  - a window manager on Tizen 5.0 that connects to D-Bus when that is there, and not in a thread of its own: the thread used
#    Samsung's libraries together with the main thread, and in one start of some hundreds both then waited for ever;
#  - a viewer of Live TV that waits for the window manager, and in such a TV until it is awake (tv.py, GO): before that it
#    ends. Tizen 3.0 and 4.0 then have no Home, and settle.sh waits two minutes for the viewer;
#  - no start picture on Tizen 10: Samsung shows it only in an emulator, and when Home was faster after a restart, the picture
#    stayed over it for more than a minute. Tizen 8 and 9 keep it: without it their restart takes 45 seconds, not 23 or 32;
#  - no copy of the TV's error log on the serial port: each byte of it leaves the virtual machine, 9 seconds of
#    processor in the first 40 of Tizen 9. "tvs log" reads another file;
#  - no AV1 in the TV's table of decoders (Tizen 6.0 to 10): the table is the one of a real TV's chip, the image has
#    no AV1 decoder, and a website that asks first, as YouTube does, got a yes and sent a film that stayed black;
#  - Tizen 10 plays a WebM file again: it has two programs that read WebM, and took the one that ends the file at
#    once. What a real TV with Tizen 10 does is not known;
#  - no smooth edges (multisampling) in the TV's own screens when the kernel was started with "tvs_plain" (run.sh): a
#    display without a card cannot do them, and Home of Tizen 9 ended at its start and left its loading sign for ever;
#  - with EMU_DNS=1, a name server that answers.
# The image itself is not changed. images.py calls it, with CERTIFICATES set.
set -euo pipefail
export PATH=$PATH:/usr/sbin:/sbin
E=$(cd "$(dirname "$0")" && pwd); BASE=$1; OUT=$2; mkdir -p "$OUT"; W=$(mktemp -d -p "$OUT"); trap 'rm -rf "$W"' EXIT
python3 -I "$E/disk.py" split "$BASE" "$W"
R=$W/p1 P=$W/p2 # the system, and /opt
# the image ships with a journal that was not written back: without this the TV replays it over our changes
for p in "$R" "$P"; do e2fsck -fy "$p" >/dev/null 2>&1 || [ $? -le 1 ]; done

FP=/usr/share/ca-certificates/fingerprint/fingerprint_list.xml
debugfs -R "dump $FP $W/fp.xml" "$R" 2>/dev/null
fp() { openssl x509 -in "$CERTIFICATES/$1-root.pem" -noout -fingerprint -sha1 | cut -d= -f2; }
python3 -I - "$W/fp.xml" "$(fp author)" "$(fp distributor)" <<'PY'
import sys; f,a,d=sys.argv[1:]; x=open(f).read()
if a not in x:
    for dom,v in (("tizen-developer",a),("tizen-partner",d)):
        k='<CertificateDomain name="%s">'%dom; assert k in x, dom
        x=x.replace(k,k+"\n\t\t<FingerprintSHA1>%s</FingerprintSHA1><!-- tv-harness test root -->"%v,1)
open(f,"w").write(x)
PY
cp "$E/settle.sh" "$W/settle.sh"
cat > "$W/settle.service" <<'EOF'
[Unit]
Description=What this TV needs after a start (tv-harness)
[Service]
SmackProcessLabel=System
ExecStart=/bin/bash /usr/lib/tvs-settle.sh
[Install]
WantedBy=basic.target
EOF
cp "$E/guest-agent.sh" "$W/tsroot-agent.sh"
cat > "$W/tsroot.service" <<'EOF'
[Unit]
Description=Root commands over ttyS1 (tv-harness)
[Service]
SmackProcessLabel=System
ExecStart=/bin/bash /usr/lib/tsroot-agent.sh
StandardInput=tty-force
StandardOutput=tty
StandardError=journal
TTYPath=/dev/ttyS1
Restart=always
RestartSec=1
[Install]
WantedBy=basic.target
EOF
{
  echo "rm $FP"; echo "write $W/fp.xml $FP"; echo "ea_set $FP security.SMACK64 _"; echo "sif $FP uid 0"; echo "sif $FP gid 0"
  for r in author distributor; do
    h=$(openssl x509 -in "$CERTIFICATES/$r-root.pem" -noout -subject_hash)
    t=/usr/share/ca-certificates/tizen/tv-harness-$r-root.pem
    echo "write $CERTIFICATES/$r-root.pem $t"; echo "ea_set $t security.SMACK64 _"; echo "sif $t uid 0"; echo "sif $t gid 0"
    echo "write $CERTIFICATES/$r-root.pem /usr/share/ca-certificates/certs/$h.0"
    echo "ea_set /usr/share/ca-certificates/certs/$h.0 security.SMACK64 _"; echo "sif /usr/share/ca-certificates/certs/$h.0 uid 0"; echo "sif /usr/share/ca-certificates/certs/$h.0 gid 0"
  done
  echo "write $W/tsroot-agent.sh /usr/lib/tsroot-agent.sh"; echo "sif /usr/lib/tsroot-agent.sh uid 0"; echo "sif /usr/lib/tsroot-agent.sh gid 0"
  echo "write $W/tsroot.service /usr/lib/systemd/system/tsroot.service"; echo "sif /usr/lib/systemd/system/tsroot.service uid 0"; echo "sif /usr/lib/systemd/system/tsroot.service gid 0"
  put() { echo "write $W/$1 $2"; echo "sif $2 uid 0"; echo "sif $2 gid 0"; echo "ea_set $2 security.SMACK64 _"; }
  put settle.sh /usr/lib/tvs-settle.sh
  put settle.service /usr/lib/systemd/system/tvs-settle.service
  echo "symlink /usr/lib/systemd/system/basic.target.wants/tvs-settle.service /usr/lib/systemd/system/tvs-settle.service"
  for d in tizen-extensions-crosswalk tizen-extensions-crosswalk-service; do
    grep -q "not found" <<<"$(debugfs -R "stat /usr/lib/$d" "$R" 2>&1)" && grep -q Inode <<<"$(debugfs -R "stat /usr/lib64/$d" "$R" 2>&1)" && echo "symlink /usr/lib/$d /usr/lib64/$d"
  done
  echo "symlink /usr/lib/systemd/system/basic.target.wants/tsroot.service /usr/lib/systemd/system/tsroot.service"
  is_5_0() { grep -q '^VERSION_ID="\?5\.0' <<<"$(debugfs -R "cat /etc/os-release" "$R" 2>/dev/null)"; }
  WM=/usr/bin/run_enlightenment.sh
  { echo 'if grep -q tvs_hold /proc/cmdline; then while [ ! -e /run/tvs.go ]; do sleep 0.05; done; fi'; debugfs -R "cat $WM" "$R" 2>/dev/null; } > "$W/wm.sh"
  if is_5_0; then
    grep -q '^export E_DBUS_CONN_USE_THREAD_INIT=' "$W/wm.sh" || { echo "the start of the window manager has a new form" >&2; exit 1; }
    sed -i -e '/^export E_DBUS_CONN_USE_THREAD_INIT=/d' -e '1a until [ -S /run/dbus/system_bus_socket ]; do sleep 0.05; done' "$W/wm.sh"
  fi
  echo "rm $WM"; echo "write $W/wm.sh $WM"; echo "sif $WM mode 0100755"; echo "sif $WM uid 0"; echo "sif $WM gid 0"; echo "ea_set $WM security.SMACK64 _"
  VIEWER=/usr/bin/tv-viewer.sh
  debugfs -R "cat $VIEWER" "$R" 2>/dev/null | sed '1a while [ ! -e /run/.wm_ready ]; do sleep 0.05; done; if grep -q tvs_hold /proc/cmdline; then while [ ! -e /run/tvs.awake ]; do sleep 0.05; done; fi' > "$W/viewer.sh"
  echo "rm $VIEWER"; echo "write $W/viewer.sh $VIEWER"; echo "sif $VIEWER mode 0100755"; echo "sif $VIEWER uid 0"; echo "sif $VIEWER gid 0"; echo "ea_set $VIEWER security.SMACK64 _"
  SPLASH=/usr/bin/launch_splash.sh
  if grep -q '^VERSION_ID="\?10' <<<"$(debugfs -R "cat /etc/os-release" "$R" 2>/dev/null)"; then
    printf '#!/bin/bash\nexit 0\n' > "$W/splash.sh"
    echo "rm $SPLASH"; echo "write $W/splash.sh $SPLASH"; echo "sif $SPLASH mode 0100755"; echo "sif $SPLASH uid 0"; echo "sif $SPLASH gid 0"; echo "ea_set $SPLASH security.SMACK64 _"
  fi
  GL=/etc/profile.d/opengl-es-setup-yagl-env.sh
  if grep -q Inode <<<"$(debugfs -R "stat $GL" "$R" 2>&1)"; then
    debugfs -R "cat $GL" "$R" 2>/dev/null | sed 's#if \[ -e /dev/yagl \]#if [ -e /dev/yagl ] || grep -q tvs_hold /proc/cmdline#' > "$W/gl.sh"
    grep -q tvs_hold "$W/gl.sh" || { echo "the choice of OpenGL has a new form" >&2; exit 1; }
    echo "rm $GL"; echo "write $W/gl.sh $GL"; echo "sif $GL mode 0100770"; echo "sif $GL uid 0"; echo "sif $GL gid 0"; echo "ea_set $GL security.SMACK64 _"
  fi
  EDGES=/etc/profile.d/dali.sh
  if debugfs -R "cat $EDGES" "$R" 2>/dev/null > "$W/edges.sh" && grep -q '^export DALI_MULTI_SAMPLING_LEVEL=' "$W/edges.sh"; then
    # 0 is not enough: it still asks for a display that can
    sed -i '/^export DALI_MULTI_SAMPLING_LEVEL=/a if grep -q tvs_plain /proc/cmdline; then unset DALI_MULTI_SAMPLING_LEVEL; fi' "$W/edges.sh"
    chmod "$(debugfs -R "stat $EDGES" "$R" 2>/dev/null | grep -oE 'Mode: +[0-9]+' | grep -oE '[0-9]+$')" "$W/edges.sh"
    echo "rm $EDGES"; echo "write $W/edges.sh $EDGES"; echo "sif $EDGES uid 0"; echo "sif $EDGES gid 0"; echo "ea_set $EDGES security.SMACK64 _"
  fi
  for T in /prd/etc/config/resource_information.xml /etc/config/resource_information.xml; do
    S=$(debugfs -R "stat $T" "$R" 2>/dev/null); grep -q Inode <<<"$S" || continue
    L=$(sed -n 's/^Fast link dest: "\(.*\)"$/\1/p' <<<"$S") # the table is a link to the table of one chip
    case $L in /*) T=$L ;; ?*) T=${T%/*}/$L ;; esac
    debugfs -R "cat $T" "$R" 2>/dev/null > "$W/table.xml"
    grep -qi av1 "$W/table.xml" || break
    sed -i -e '/<category [^>]*type="video-decoder-av1\//,/<\/category>/d' -e '/<decoding codec="dual-decoding-AV1">/,/<\/decoding>/d' "$W/table.xml"
    if grep -qiE '(type|codec)="[^"]*av1' "$W/table.xml" || ! python3 -I -c 'import sys, xml.dom.minidom; xml.dom.minidom.parse(sys.argv[1])' "$W/table.xml" 2>/dev/null; then
      echo "the table of decoders has a new form" >&2; exit 1
    fi
    # the label stays "_": with another one no app can read the table, and the TV refuses every adaptive film
    chmod "$(debugfs -R "stat $T" "$R" 2>/dev/null | grep -oE 'Mode: +[0-9]+' | grep -oE '[0-9]+$')" "$W/table.xml"
    echo "rm $T"; echo "write $W/table.xml $T"; echo "sif $T uid 0"; echo "sif $T gid 0"; echo "ea_set $T security.SMACK64 _"
    break
  done
  # The player reads this when it starts: 63 is one under the rank of the other program that reads WebM.
  U=/usr/lib/systemd/system/muse-server.service
  if grep -q Inode <<<"$(debugfs -R "stat $U" "$R" 2>&1)"; then
    printf '[Service]\nEnvironment=GST_PLUGIN_FEATURE_RANK=ffdemux_dash_webm_tiny:63\n' > "$W/webm.conf"
    echo "mkdir $U.d"; echo "write $W/webm.conf $U.d/tvs.conf"; echo "sif $U.d/tvs.conf uid 0"; echo "sif $U.d/tvs.conf gid 0"; echo "ea_set $U.d/tvs.conf security.SMACK64 _"
  fi
  # EMU_DNS=1 (Tizen 3 and 4): the image's connman writes only fec0::3, which this emulator does
  # not answer. Every process then reads a fixed file naming
  # QEMU's own DNS, 10.0.2.3, from boot on.
  if [ "${EMU_DNS:-}" = 1 ]; then
    echo "nameserver 10.0.2.3" > "$W/resolv.emu"
    echo "rm /etc/resolv.conf"; echo "write $W/resolv.emu /etc/resolv.emu"; echo "ea_set /etc/resolv.emu security.SMACK64 _"
    echo "sif /etc/resolv.emu uid 0"; echo "sif /etc/resolv.emu gid 0"; echo "symlink /etc/resolv.conf /etc/resolv.emu"
  fi
} > "$W/r.cmd"
debugfs -w -f "$W/r.cmd" "$R" 2>&1 | grep -iv '^debugfs [0-9]' | grep -v '^$' || true
# immutable (EXT2_IMMUTABLE_FL 0x10, added to the flags it has): connman writes through the link,
# and its fec0::3 alone came back over 10.0.2.3
if [ "${EMU_DNS:-}" = 1 ]; then
  F=$(debugfs -R "stat /etc/resolv.emu" "$R" 2>/dev/null | grep -oE 'Flags: 0x[0-9a-f]+' | cut -d' ' -f2)
  debugfs -w -R "set_inode_field /etc/resolv.emu flags $(printf '0x%x' $((F | 0x10)))" "$R" >/dev/null 2>&1
fi
{ for r in author distributor; do h=$(openssl x509 -in "$CERTIFICATES/$r-root.pem" -noout -subject_hash)
  echo "symlink /etc/ssl/certs/$h.0 /usr/share/ca-certificates/certs/$h.0"; done
  echo "write /dev/null /etc/disable_dlogutil"; } > "$W/p.cmd"
# Samsung's emulator is "local set 1" in the TV's feature settings, where round corners are off: Home of
# Tizen 8 to 10 then draws its white button and its tiles as hard boxes. Set 0 has them on. The file
# keeps its mode and label, else the TV shows "FMS Error" and goes back to the defaults.
F=/data/fconfig/fconfig.db; debugfs -R "dump $F $W/fconfig.db" "$P" 2>/dev/null
if [ -s "$W/fconfig.db" ] && python3 -I - "$W/fconfig.db" <<'PY'
import sqlite3, sys
db = sqlite3.connect(sys.argv[1])
with db:
    if '1' not in [c[1] for c in db.execute("pragma table_info(fc_table)")]:
        sys.exit(1)
    n = db.execute("""update fc_table set "1" = 'true' where key = 'com.samsung/featureconf/uifw.round_corner_support'""").rowcount
sys.exit(n != 1)
PY
then
  M=$(debugfs -R "stat $F" "$P" 2>/dev/null | grep -oE 'Mode: +[0-9]+' | grep -oE '[0-9]+$'); chmod "$M" "$W/fconfig.db"
  printf '%s\n' "rm $F" "write $W/fconfig.db $F" "ea_set $F security.SMACK64 System" "sif $F uid 0" "sif $F gid 0" >> "$W/p.cmd"
fi
debugfs -w -f "$W/p.cmd" "$P" 2>&1 | grep -iv '^debugfs [0-9]' | grep -v '^$' || true
for p in "$R" "$P"; do e2fsck -fn "$p" >/dev/null 2>&1 || { echo "fsck failed on $p"; exit 1; }; done
grep -q "tv-harness test root" <<<"$(debugfs -R "cat $FP" "$R" 2>/dev/null)" || { echo "the certificates are not in the image"; exit 1; }
grep -q enlightenment <<<"$(debugfs -R "cat /usr/bin/run_enlightenment.sh" "$R" 2>/dev/null)" || { echo "the window manager is not in the image"; exit 1; }
grep -q app_launcher <<<"$(debugfs -R "cat /usr/bin/tv-viewer.sh" "$R" 2>/dev/null)" || { echo "the start of the viewer is not in the image"; exit 1; }
grep -q Inode <<<"$(debugfs -R "stat /usr/lib/systemd/system/basic.target.wants/tsroot.service" "$R" 2>&1)" || { echo "the root shell is not in the image"; exit 1; }
grep -q Inode <<<"$(debugfs -R "stat /usr/lib/systemd/system/basic.target.wants/tvs-settle.service" "$R" 2>&1)" || { echo "settle.sh is not in the image"; exit 1; }
python3 -I "$E/disk.py" join "$W" "$OUT/disk.raw"
