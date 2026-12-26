#!/bin/bash
# on the Radxa, as root: its 8812BU listens at 5825 MHz, 20 MHz wide, for SECS; receives only
cd "$(dirname "$0")"; O=gainrx; rm -rf $O; mkdir $O
IF=$(for x in /sys/bus/usb/devices/*; do [ "$(cat $x/idVendor 2>/dev/null):$(cat $x/idProduct 2>/dev/null)" = 0bda:b812 ] && basename $x; done); BUS=$(cat /sys/bus/usb/devices/$IF/busnum); DRV=$(readlink -f /sys/bus/usb/devices/$IF/$IF:1.0/driver)
trap '[ -d "$DRV" ] && echo $IF:1.0 > $DRV/bind; chown -R snokvist: $O; systemctl start wsdr-node; echo "node $(systemctl is-active wsdr-node)"; echo JOB-END' EXIT; systemctl stop wsdr-node; [ -d "$DRV" ] && echo $IF:1.0 > $DRV/unbind
DEVOURER_PID=0xb812 DEVOURER_USB_BUS=$BUS DEVOURER_USB_PORT=${IF#*-} DEVOURER_CHANNEL=165 DEVOURER_STREAM_OUT=1 DEVOURER_RX_DUMP_ALL=1 timeout $1 ./rxdemo > $O/chip.log 2>&1
