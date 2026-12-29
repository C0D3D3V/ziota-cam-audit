#!/bin/bash
# Summarize what one device sent and received in a capture.
# Usage: traffic_summary.sh capture.pcap <device MAC>
set -euo pipefail
file=$(realpath "$1")
mac=$2
fields() { local filter=$1; shift; tshark -n -r "$file" -Y "$filter" -T fields "$@" 2>/dev/null; }
from="eth.src==$mac"
not_local='!(ip.addr==224.0.0.0/4) && !(ip.addr==255.255.255.255)'

echo "Capture length: $(fields frame -e frame.time_relative | tail -1) s"
echo "DNS lookups:"
fields "$from && dns" -e dns.qry.name | sort | uniq -c
echo "WiFi joins (DHCP requests) at second:"
fields "$from && dhcp.option.dhcp==3" -e frame.time_relative | cut -d. -f1 | uniq | paste -sd' '
echo "New TCP connections:"
fields "$from && tcp.flags.syn==1 && tcp.flags.ack==0 && !tcp.analysis.retransmission" -e ip.dst -e tcp.dstport | sort | uniq -c
echo "Bytes per peer (sent by device / received by device):"
fields "eth.addr==$mac && ip && $not_local" -e eth.src -e ip.src -e ip.dst -e frame.len |
  awk -v mac="$mac" 'BEGIN { mac = tolower(mac) }
    $1 == mac { sent[$3] += $4; peer[$3] } $1 != mac { received[$2] += $4; peer[$2] }
    END { for (p in peer) printf "%12d %12d  %s\n", sent[p], received[p], p }' | sort -rn
