<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 snokvist -->

# Firmware handling & reverse-engineering policy

This repository does **not** contain, and will not accept, vendor firmware or anything
derived from it:

- No vendor firmware images — encrypted or decrypted, original or modified.
- No disassembly, decompilation output, or code extracted from vendor firmware.

It contains only our own work: the driver patch, SoapySDR source, tools, and our own MCU
firmware source (`firmware/`) written to run in place of the vendor firmware; register maps
and timing values we derived through observation; and our own measurements and notes.

Reverse engineering of the device is done only:

- on hardware we lawfully own;
- for interoperability with our own software and to understand the device's operation;
- limited to the parts necessary for that purpose;
- for our own use — dumps and disassembly are kept local, not committed here or otherwise
  distributed.

State read from the vendor firmware is read with the vendor firmware running, read-only.

**Basis (EU/Sweden):** lawful study/testing and interoperability decompilation — URL
26 g–26 h §§, Directive 2009/24 arts. 5–6, CJEU C‑406/10 (*SAS v WPL*) and C‑13/20
(*Top System*); trade-secret reverse engineering of a lawfully-held product —
Directive 2016/943 art. 3, prop. 2017/18:200. The distribution limit reflects RH 2006:80
and URL 26 h §. This is a project policy, not legal advice.

**Contributors:** do not open PRs containing any of the excluded material above. Describe
behaviour in your own words and contribute your own code.
