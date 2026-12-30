#!/bin/bash
# Isolated test WiFi for the camera with packet capture. Stop with Ctrl+C.
# Usage: sudo lab_ap.sh <wifi interface> [--internet] [--sigserver]
set -euo pipefail

parent=${1:?usage: sudo lab_ap.sh <wifi interface> [--internet] [--sigserver]}
shift
internet=
sigserver=
for arg in "$@"; do
  case "$arg" in
    --internet) internet=--internet ;;
    --sigserver) sigserver=1 ;;
    *) echo "unknown option $arg" >&2; exit 2 ;;
  esac
done
ap=ziotlab0
profile=ziota-lab
table=ziotlab
user=${SUDO_USER:?run this with sudo}
captures=$(realpath "$(dirname "$0")/..")/captures
sig_dns=/etc/NetworkManager/dnsmasq-shared.d/ziota-sig.conf
capture_pid=
watch_pid=

watch_devices() {
  # Poll the station list and track each station's "connected time". A reassociation
  # resets that counter, so a power-cycle of the same MAC is detected as a reconnect even
  # when the AP keeps the station entry across the gap (which the plain MAC-set diff missed).
  local mac t
  declare -A ct now
  while sleep 2; do
    now=()
    while read -r mac t; do
      now[$mac]=$t
      if [ -z "${ct[$mac]:-}" ]; then
        echo "$(date +%T)  connected     $mac"
      elif [ "$t" -lt "${ct[$mac]}" ]; then
        echo "$(date +%T)  reconnected   $mac"
      fi
    done < <(iw dev "$ap" station dump 2>/dev/null | awk '/^Station/{m=$2} /connected time:/{print m, $3}')
    for mac in "${!ct[@]}"; do
      [ -z "${now[$mac]:-}" ] && echo "$(date +%T)  disconnected  $mac"
    done
    ct=()
    for mac in "${!now[@]}"; do ct[$mac]=${now[$mac]}; done
  done
}

cleanup() {
  trap - EXIT
  trap '' INT TERM
  set +e
  if [ -n "$watch_pid" ]; then pkill -P "$watch_pid"; kill "$watch_pid"; fi
  if [ -n "$capture_pid" ]; then kill -INT "$capture_pid"; wait "$capture_pid"; fi
  rm -f "$sig_dns"
  nmcli connection delete "$profile"
  iw dev "$ap" del
  nft delete table inet "$table"
  iptables -D DOCKER-USER -i "$ap" -j ACCEPT
  iptables -D DOCKER-USER -o "$ap" -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT
  echo "Cleaned up. Captures are in $captures"
} 2>/dev/null

if [ -e "/sys/class/net/$ap" ]; then echo "$ap already exists, is the lab still running?" >&2; exit 1; fi

# The radio supports only one channel at a time, so the test WiFi must share the channel of an active connection.
freq=$(iw dev "$parent" link | awk '/freq:/{print int($2)}')
freq=${freq:-2412}
[ "$freq" -lt 2473 ] || { echo "camera hotspot is not on channel 1 to 13" >&2; exit 1; }
channel=$(( (freq - 2407) / 5 ))

uplink=$(ip -4 route show default | awk '{print $5; exit}')
uplink_net=$(ip -4 route show dev "$uplink" scope link | awk '{print $1; exit}')
if [ "$internet" = "--internet" ]; then
  forward_rule="ip daddr { 10.0.0.0/8, 100.64.0.0/10, 169.254.0.0/16, 172.16.0.0/12, 192.168.0.0/16 } counter drop
    iifname $ap ip daddr $uplink_net counter drop"
else
  forward_rule="counter drop"
fi
# --sigserver opens TCP 8882 to this host so the camera can reach a local signaling server.
if [ -n "$sigserver" ]; then sig_rule="iifname $ap tcp dport 8882 accept"; else sig_rule=; fi

trap cleanup EXIT
trap 'exit 130' INT TERM

nft -f - <<RULES
table inet $table {
  chain forward {
    type filter hook forward priority -10; policy accept;
    iifname $ap $forward_rule
    iifname $ap meta nfproto ipv6 counter drop
    oifname $ap ct state new counter drop
  }
  chain input {
    type filter hook input priority -10; policy accept;
    iifname $ap udp dport { 53, 67 } accept
    iifname $ap tcp dport 53 accept
    iifname $ap ct state established,related accept
    iifname $ap meta l4proto icmp accept
    iifname $ap meta l4proto udp accept
    $sig_rule
    iifname $ap counter drop
  }
}
RULES
# Docker drops forwarded packets by default, which would also block the lab in internet mode.
if iptables -nL DOCKER-USER >/dev/null 2>&1; then
  iptables -I DOCKER-USER -i "$ap" -j ACCEPT
  iptables -I DOCKER-USER -o "$ap" -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT
fi

install -d -o "$user" -m 700 "$captures"
# The password is kept between runs so that the camera reconnects on its own.
password_file=$captures/lab_password
if [ ! -s "$password_file" ]; then
  (umask 077; python3 -c 'import secrets; print("".join(secrets.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(12)))' > "$password_file")
  chown "$user" "$password_file"
fi
password=$(cat "$password_file")
iw dev "$parent" interface add "$ap" type managed addr 02:5a:49:4f:54:01
nmcli device set "$ap" managed yes
sleep 2
nmcli connection add save no type wifi con-name "$profile" ifname "$ap" ssid "$profile" autoconnect no \
  802-11-wireless.mode ap 802-11-wireless.band bg 802-11-wireless.channel "$channel" \
  802-11-wireless.cloned-mac-address permanent \
  wifi-sec.key-mgmt wpa-psk wifi-sec.proto rsn wifi-sec.pairwise ccmp wifi-sec.group ccmp \
  wifi-sec.pmf disable wifi-sec.psk "$password" ipv4.method shared ipv6.method disabled >/dev/null
# --sigserver: resolve the camera's signaling server to this host, so it reaches a local
# sigserver on 8882 instead of China. The shared-mode dnsmasq reads this on connection up.
if [ -n "$sigserver" ]; then
  install -d /etc/NetworkManager/dnsmasq-shared.d
  printf 'address=/sig.gps555.net/10.42.0.1\naddress=/stun.gps555.net/10.42.0.1\n' > "$sig_dns"
fi
nmcli --wait 30 connection up "$profile"

file=$captures/$(date +%Y%m%d_%H%M%S)$([ -n "$internet" ] && echo _internet || echo _offline).pcap
tcpdump -i "$ap" -s 0 -U -Z "$user" -w "$file" &
capture_pid=$!

cat <<INFO

  SSID:      $profile  (channel $channel)
  Password:  $password
  Internet:  $([ -n "$internet" ] && echo "ALLOWED" || echo "blocked, only DNS lookups are answered")
  Sigserver: $([ -n "$sigserver" ] && echo "TCP 8882 open + sig.gps555.net -> 10.42.0.1 (local signaling server)" || echo "blocked")
  Capture:   $file

  Stop with Ctrl+C.
INFO
watch_devices &
watch_pid=$!
wait "$capture_pid"
