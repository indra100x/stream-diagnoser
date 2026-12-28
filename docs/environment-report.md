# Environment Report

- Application version: `0.1.0`
- Python: `3.14.4` (>=3.12: yes)
- Platform: `Linux-7.0.0-48-generic-x86_64-with-glibc2.43`
- FFmpeg: `8.0.1-3ubuntu2` at `/usr/bin/ffmpeg`
- FFprobe: `8.0.1-3ubuntu2` at `/usr/bin/ffprobe`

## Capabilities

- `mpegts_analysis`: yes
- `ffmpeg_available`: yes
- `ffprobe_available`: yes
- `hls`: yes
- `dash`: yes
- `rtsp_rtp`: NO
- `rtmp`: yes
- `srt`: yes
- `aac_decode`: yes
- `h264_decode`: yes

## FFmpeg input protocols

amqp, async, bluray, cache, concat, concatf, crypto, data, fd, ffrtmphttp, file, ftp, gopher, gophers, hls, http, httpproxy, https, ipfs, ipns, mmsh, mmst, pipe, rist, rtmp, rtmps, rtmpt, rtmpts, rtp, sctp, sftp, srt, srtp, subfile, tcp, tls, udp, udplite, unix, zmq

## Optional Python packages

- `PySide6`: missing
- `pyqtgraph`: missing
- `av`: missing
- `pytest`: installed
- `sqlalchemy`: installed

## Platform limitations and notes

- FFmpeg build is missing input protocols: rtsp
- PySide6 not installed: desktop UI cannot start in this environment (diagnostic core and CLI still work)
- PyAV not installed: optional independent decoder path unavailable; FFmpeg subprocess decoding is still used
- Environment is not Windows: packaging and clean-machine checks must still be verified on Windows
- Learning labs use clearly labeled synthetic data and are offline-only
