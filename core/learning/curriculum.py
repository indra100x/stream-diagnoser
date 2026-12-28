from __future__ import annotations

from core.learning.concept_graph import CONCEPTS, validate_concept_graph
from core.learning.lesson_models import (
    ContentBlock,
    GlossaryTerm,
    KnowledgeCheck,
    Lesson,
    LessonModule,
)


def _b(kind: str, title: str, text: str, bullets: tuple[str, ...] = (), data: dict | None = None) -> ContentBlock:
    return ContentBlock(kind=kind, title=title, text=text, bullets=bullets, data=dict(data or {}))


def _t(term: str, expansion: str, definition: str, example: str = "") -> GlossaryTerm:
    return GlossaryTerm(term=term, expansion=expansion, definition=definition, example=example)


def _q(
    check_id: str,
    question: str,
    options: tuple[str, ...],
    answer_index: int,
    explanation: str,
    concept_ids: tuple[str, ...],
) -> KnowledgeCheck:
    return KnowledgeCheck(
        check_id=check_id,
        question=question,
        options=options,
        answer_index=answer_index,
        explanation=explanation,
        concept_ids=concept_ids,
    )


_LESSONS: tuple[Lesson, ...] = (
    Lesson(
        lesson_id="lesson.foundations.streaming-media",
        module_id="module.foundations",
        title="What is a media stream? Bits, samples, codecs, containers, and tracks",
        summary=(
            "Start from zero: learn how sound and pictures become digital data, why codecs and "
            "containers are different, and what an audio or video track is."
        ),
        difficulty="beginner",
        objectives=(
            "Explain what a bit, byte, bitrate, sample, codec, container, and track mean.",
            "Distinguish a codec (how media is compressed) from a container (how media and timing are carried).",
            "Describe why audio and video are handled as separate tracks with separate measurements.",
            "Recognize that a container can be structurally valid while a codec or track still has problems.",
        ),
        prerequisite_concepts=(),
        concept_ids=(
            "foundations.bits_bytes",
            "foundations.sampling",
            "foundations.digital_media",
            "media.containers",
            "media.tracks",
            "audio.frames",
            "video.frames",
        ),
        content_blocks=(
            _b(
                "plain_language",
                "Start with everyday ideas",
                (
                    "Imagine recording a song and a video of someone singing. A microphone measures the "
                    "sound many times each second, and a camera captures still pictures many times each "
                    "second. Each measurement becomes a number, and numbers are stored as bits. A bit "
                    "is one 0-or-1 choice; eight bits together are one byte. A stream is simply a "
                    "sequence of this digital data arriving over time. To make the data smaller, a "
                    "codec compresses it. To keep audio, video, and timing organized, a container "
                    "wraps the compressed pieces into one or more tracks. This lesson gives you the "
                    "vocabulary to read the rest of the diagnostics without guessing."
                ),
                bullets=(
                    "More samples per second can preserve more detail, but usually creates more data.",
                    "A codec is the compression method; a container is the package that carries its output.",
                    "One program can have one video track and one or more audio tracks.",
                ),
            ),
            _b(
                "plain_language",
                "Words you will see in the analyzer",
                (
                    "A file size or packet size is measured in bytes. A bitrate (bits per second) "
                    "describes how much data represents each second of media or crosses a link. "
                    "Audio sample rate is in hertz (Hz, measurements per second), and video frame "
                    "rate is in frames per second (fps). A codec such as AAC (Advanced Audio Coding) "
                    "or H.264 (Advanced Video Coding) defines how frames are compressed. A container "
                    "such as MP4 (MPEG-4 Part 14) or MPEG-TS (Moving Picture Experts Group Transport "
                    "Stream) defines how tracks and timing are stored or packetized."
                ),
            ),
            _b(
                "formal_definition",
                "Technical definitions and units",
                (
                    "Digital media represents a continuous signal by sampling and quantization. A bit "
                    "is a binary digit; a byte is 8 bits. Sample rate is f_s in hertz (Hz = samples/s); "
                    "video frame rate is frames/s (fps). A codec encodes an elementary stream from "
                    "samples/frames and decodes it back. A container multiplexes one or more timed "
                    "tracks, each with a media kind, codec, and timing metadata. Bitrate is data per "
                    "unit time (bit/s or byte/s), while file/packet sizes are data quantities (bits/bytes)."
                ),
            ),
            _b(
                "worked_example",
                "Worked example: one second of stereo audio",
                (
                    "Suppose audio is sampled at 48,000 Hz with 2 channels and 16 bits per sample. "
                    "One second contains 48,000 x 2 = 96,000 samples, or 96,000 x 16 = 1,536,000 bits = "
                    "192,000 bytes before compression. If an AAC encoder stores that second in about "
                    "16,000 bytes, its approximate encoded audio bitrate is (16,000 bytes x 8 bits) / "
                    "1 second = 128,000 bits/s = 128 kb/s. Notice that the sample rate, channels, and "
                    "encoded bitrate describe different things."
                ),
                data={
                    "sample_rate_hz": 48000,
                    "channels": 2,
                    "bits_per_sample": 16,
                    "raw_bytes_per_second": 192000,
                    "encoded_bytes_per_second": 16000,
                    "encoded_kilobits_per_second": 128,
                },
            ),
            _b(
                "visual",
                "Diagram: from microphone/camera to a playable stream",
                (
                    "Follow the layers from left to right. Raw audio/video is sampled, a codec compresses "
                    "it into elementary streams, and a container or transport format carries those "
                    "elementary streams as tracks with timing. The analyzer measures at several layers: "
                    "container metadata, track timing, codec decoding, and packet structure."
                ),
                data={
                    "stages": [
                        "sound/light",
                        "sampling (Hz / fps)",
                        "codec (AAC / H.264)",
                        "elementary streams",
                        "container tracks + timing",
                        "packets / file / delivery",
                    ],
                    "layers": {
                        "codec": "how media is compressed/decompressed",
                        "container": "how tracks and timing are organized",
                    },
                },
            ),
            _b(
                "practical_relevance",
                "Why this matters when diagnosing a stream",
                (
                    "If a video plays with sound missing, the container might still contain a valid audio "
                    "track while the codec or transport loses audio data. If the whole file fails to "
                    "open, the container or manifest may be damaged. If one track shows gaps but the "
                    "other does not, comparing track-specific observations helps narrow the cause. "
                    "Keeping the words codec, container, and track separate prevents jumping to the "
                    "wrong conclusion from a single error message."
                ),
                bullets=(
                    "A container error does not automatically mean the codec is broken.",
                    "A codec decoder error does not automatically mean the network lost packets.",
                    "Track-specific evidence is stronger than assuming all tracks share one cause.",
                ),
            ),
            _b(
                "lab",
                "Guided lab: inspect a synthetic MPEG-TS packet",
                (
                    "Open the offline lab 'lab.ts_packet_fields'. It builds a clearly labeled synthetic "
                    "188-byte packet (not a live measurement) and shows the sync byte, Packet Identifier "
                    "(PID), and continuity counter. You do not need to memorize bit positions yet; the "
                    "goal is to see that a stream is made of inspectable, structured bytes."
                ),
                data={"lab_id": "lab.ts_packet_fields", "simulated": True},
            ),
            _b(
                "recap",
                "Recap and next steps",
                (
                    "You learned that bits and bytes carry sampled media, codecs compress elementary "
                    "streams, containers wrap tracks with timing, and bitrate/sample-rate/frame-rate are "
                    "different measurements. Next, follow the stream from encoder to player so you can "
                    "see where captures and faults fit in the pipeline."
                ),
            ),
        ),
        glossary=(
            _t("bit", "binary digit", "A 0 or 1; the smallest digital unit."),
            _t("byte", "8 bits", "A group of 8 bits; packet sizes are often in bytes."),
            _t("bitrate", "bits per second", "Data quantity per second; 128 kb/s means 128,000 bits each second."),
            _t("sample rate (Hz)", "samples/measurements per second", "Audio sampling frequency; 48 kHz = 48,000 samples/s."),
            _t("frame rate (fps)", "frames per second", "Video picture rate; 25 fps = 25 pictures/s."),
            _t("codec", "coder/decoder", "Compression format such as AAC or H.264."),
            _t("container", "media wrapper", "Format such as MP4 or MPEG-TS that carries tracks and timing."),
            _t("track", "timed media sequence", "One audio, video, or data stream inside a container."),
            _t("AAC", "Advanced Audio Coding", "A common compressed audio codec (ISO/IEC 14496-3)."),
            _t("H.264", "ITU-T H.264 / ISO/IEC 14496-10 (AVC)", "A common compressed video codec."),
            _t("MP4", "MPEG-4 Part 14", "A widely used media container."),
            _t("MPEG-TS", "Moving Picture Experts Group Transport Stream", "A packetized transport format using 188-byte packets."),
        ),
        knowledge_checks=(
            _q(
                "check.foundations.codec-vs-container",
                "Which statement best separates a codec from a container?",
                (
                    "A codec is the compression method for audio/video; a container stores tracks, timing, and metadata.",
                    "A codec is a playlist and a container is a network cable.",
                    "They are the same thing because both end in file extensions.",
                    "A container compresses pixels and a codec stores timestamps.",
                ),
                0,
                (
                    "Correct. AAC/H.264 describe how media is compressed; MP4/MPEG-TS describe how tracks "
                    "and timing are packaged. A container can be readable while a codec inside it is "
                    "unsupported or damaged. The other choices confuse packaging, networking, and coding."
                ),
                ("foundations.digital_media", "media.containers"),
            ),
            _q(
                "check.foundations.units",
                "A stream labeled 128 kb/s delivers about how many bits per second?",
                (
                    "128 bits per second",
                    "128,000 bits per second",
                    "128 bytes per second",
                    "128,000 bytes per second",
                ),
                1,
                (
                    "kb/s here means kilobits per second: 128 x 1,000 = 128,000 bits/s. If it said "
                    "kB/s (kilobytes per second), that would be 128,000 bytes/s = 1,024,000 bits/s. "
                    "Paying attention to b versus B prevents factor-of-eight mistakes."
                ),
                ("foundations.bits_bytes",),
            ),
            _q(
                "check.foundations.tracks",
                "Why does the analyzer keep audio and video tracks separate?",
                (
                    "Because each track has its own codec/timing, and a defect may affect only one track.",
                    "Because audio tracks do not have timestamps.",
                    "Because containers can only hold one type of media at a time.",
                    "Because video is always sent over a different network.",
                ),
                0,
                (
                    "Tracks are independent timed sequences, so measuring them separately preserves "
                    "evidence such as 'audio timestamp gap on audio track 1 while video frames were "
                    "normal.' Audio also has timestamps and several tracks can share one container/network."
                ),
                ("media.tracks", "audio.frames", "video.frames"),
            ),
        ),
        lab_ids=("lab.ts_packet_fields",),
        next_lesson_id="lesson.foundations.streaming-path",
        references=(
            "ISO/IEC 14496-3 (AAC audio coding)",
            "ISO/IEC 14496-10 / ITU-T H.264 (Advanced Video Coding)",
            "ISO/IEC 13818-1 (MPEG-2 Systems: MPEG-TS packetization)",
        ),
    ),
    Lesson(
        lesson_id="lesson.foundations.streaming-path",
        module_id="module.foundations",
        title="How streaming works: encoder, origin, delivery path, and player",
        summary=(
            "Follow a stream from live media to playback, and see why capture location and buffering "
            "change what a diagnosis can prove."
        ),
        difficulty="beginner",
        objectives=(
            "Describe each stage of a streaming pipeline and what can go wrong there.",
            "Explain the difference between source/upstream, delivery-path, and decoder/player faults.",
            "Explain why a single receiver capture cannot always locate the origin of a defect.",
        ),
        prerequisite_concepts=("foundations.digital_media",),
        concept_ids=("streaming.architecture",),
        content_blocks=(
            _b(
                "plain_language",
                "The journey of a live stream",
                (
                    "An encoder turns raw sound and pictures into compressed data. An origin server "
                    "publishes it. The delivery path carries it across the network to a receiver. The "
                    "receiver stores some data in a buffer, decodes it, and plays it. A problem at any "
                    "stage can look like 'bad audio' or 'buffering' at the player, so knowing where a "
                    "capture was taken is essential."
                ),
            ),
            _b(
                "formal_definition",
                "Pipeline stages and fault domains",
                (
                    "The pipeline is capture/encoding -> packaging/origin -> network delivery -> client "
                    "buffering/decoding -> presentation. Fault domains classify a suspected fault as "
                    "source/upstream, between capture points, decoder/player, or inconclusive. Latency "
                    "is end-to-end delay; buffering trades added delay for tolerance to arrival variation."
                ),
            ),
            _b(
                "visual",
                "Diagram: one symptom, several possible origins",
                (
                    "A receiver shows an audio gap. The same observation could originate from missing "
                    "audio at the encoder, packet loss on the network, a capture drop at the receiver, "
                    "or a decoder issue. A source capture and a second receiver capture split the path "
                    "into smaller regions."
                ),
                data={
                    "stages": ["encoder/source", "origin", "delivery path", "receiver capture", "player"],
                    "reasoning": "Compare captures at different points to narrow the interval containing the fault.",
                },
            ),
            _b(
                "worked_example",
                "Worked example: where did the missing audio go?",
                (
                    "Suppose a receiver capture shows an audio transport gap. If a trustworthy source "
                    "reference covering the same interval is clean and aligned, the evidence points to "
                    "the delivery path between capture points. If the source reference has the same "
                    "gap, it points upstream of the source capture. If alignment is bad or the source "
                    "has captured drops, the honest conclusion is inconclusive."
                ),
            ),
            _b(
                "practical_relevance",
                "Why capture points matter",
                (
                    "The analyzer can measure only what is present at a capture point. Delivered data, "
                    "player logs, and source captures answer different questions. When only one receiver "
                    "capture exists, the report should say which additional capture or test would "
                    "reduce uncertainty instead of guessing."
                ),
            ),
            _b(
                "recap",
                "Recap and next steps",
                (
                    "You can now place encoder, origin, network, and player in the pipeline and explain "
                    "why source-versus-path certainty needs multiple evidence points. Next, learn how "
                    "HTTP, playlists, and segments package a stream for delivery."
                ),
            ),
        ),
        glossary=(
            _t("encoder", "compresses raw media", "Turns sampled audio/video into encoded streams."),
            _t("origin", "publishing server", "Makes stream manifests/segments or packets available."),
            _t("receiver", "client/player side", "Receives, buffers, decodes, and plays media."),
            _t("latency", "delay", "Time from media capture/encoding to playback/receipt."),
            _t("buffer", "temporary waiting store", "Data queued before decoding/playback."),
            _t("fault domain", "location class of a fault", "Source/upstream, between capture points, decoder/player, or inconclusive."),
        ),
        knowledge_checks=(
            _q(
                "check.foundations.pipeline",
                "A receiver sees a gap. What is the most honest single-capture conclusion?",
                (
                    "The network definitely lost packets.",
                    "The gap is observed at the receiver, but its origin cannot be proven from one capture alone.",
                    "The encoder is definitely broken.",
                    "The player buffer is definitely too small.",
                ),
                1,
                (
                    "A receiver observation establishes what reached the receiver. Packet loss, upstream "
                    "loss, capture drops, and other causes can produce similar gaps. Additional capture "
                    "points or capture-drop metadata are needed to localize the origin."
                ),
                ("streaming.architecture", "diagnosis.uncertainty"),
            ),
            _q(
                "check.foundations.buffering",
                "What does a playback buffer mainly trade for smoother playback?",
                (
                    "Lower media quality in exchange for smaller files",
                    "Added delay (latency) in exchange for tolerance to arrival variation",
                    "More codecs in exchange for fewer tracks",
                    "Encryption in exchange for lower bitrate",
                ),
                1,
                (
                    "A buffer holds data ahead of playback so a short stall or late arrival does not "
                    "immediately stop the picture. Waiting for more data adds startup/playback delay."
                ),
                ("streaming.architecture",),
            ),
        ),
        next_lesson_id="lesson.protocols.http-packaging",
    ),
    Lesson(
        lesson_id="lesson.protocols.http-packaging",
        module_id="module.protocols",
        title="HTTP and packaging: manifests, segments, and requests",
        summary=(
            "Learn how HTTP resources, playlists/manifests, and segments deliver adaptive streams, "
            "and why packaging errors differ from media packet errors."
        ),
        difficulty="beginner",
        objectives=(
            "Explain what HTTP is used for in streaming and what status codes mean.",
            "Distinguish a manifest from media segments and from the media codec.",
            "Explain why a packaging observation does not prove a network fault.",
        ),
        prerequisite_concepts=("streaming.architecture", "media.containers"),
        concept_ids=("protocols.http", "protocols.packaging"),
        content_blocks=(
            _b(
                "plain_language",
                "Files fetched by request",
                (
                    "HTTP (Hypertext Transfer Protocol) is how a player asks a server for resources. "
                    "In adaptive streaming, the player first fetches an index document called a "
                    "manifest (or playlist), then fetches short media pieces called segments. A 404 "
                    "status means 'not found'; a 500 status means 'server error'. Those are HTTP "
                    "responses, separate from whether the media inside a segment decodes correctly."
                ),
            ),
            _b(
                "formal_definition",
                "Packaging layer",
                (
                    "Packaging converts encoded media into bounded delivery units (segments or byte "
                    "ranges) and describes ordering/timing/URLs in a manifest. HTTP request/response "
                    "semantics (RFC 9110 family) carry manifests and segments. A manifest/playlist is "
                    "not the container traffic itself; it is metadata describing how to obtain media."
                ),
            ),
            _b(
                "visual",
                "Diagram: manifest then segments",
                (
                    "Player -> GET master manifest -> GET media playlist -> GET segment 1, segment 2, ... "
                    "Each segment may contain audio and video tracks in a container. A gap in the "
                    "manifest's segment list can leave a hole before any packet is inspected."
                ),
                data={"steps": ["manifest request", "segment requests", "decode segment", "display"]},
            ),
            _b(
                "worked_example",
                "Worked example: manifest gap vs damaged packet",
                (
                    "A media playlist lists segments 1, 2, and 4 (segment 3 missing). That is a "
                    "packaging/ordering observation. It does not tell you whether the server removed "
                    "segment 3, retention expired, or an operator skipped it. By contrast, an MPEG-TS "
                    "continuity gap inside segment 2 is a packet-level observation inside delivered data. "
                    "Keep the two evidence types separate."
                ),
            ),
            _b(
                "practical_relevance",
                "What to check",
                (
                    "Check the exact URL/response status, the manifest syntax, and the segment list "
                    "before blaming packet loss. Report source URLs only after credentials and tokens "
                    "are redacted."
                ),
            ),
            _b(
                "recap",
                "Recap and next steps",
                (
                    "HTTP fetches resources; packaging organizes media into manifests and segments. "
                    "Next, compare the two common adaptive formats HLS and DASH."
                ),
            ),
        ),
        glossary=(
            _t("HTTP", "Hypertext Transfer Protocol", "Request/response protocol used to fetch web resources."),
            _t("manifest", "index document", "Metadata listing available media/segments/tracks."),
            _t("segment", "bounded media piece", "A short media resource fetched by an adaptive player."),
            _t("status code", "HTTP response result", "Three-digit code such as 200 (success), 404 (not found), 500 (server error)."),
        ),
        knowledge_checks=(
            _q(
                "check.protocols.http-segment",
                "A media playlist skips from segment 2 to segment 4. What kind of observation is that?",
                (
                    "A packaging/ordering observation in the playlist",
                    "Direct proof that a router dropped a packet",
                    "Direct proof that the audio codec is unsupported",
                    "A timestamp wraparound in MPEG-TS",
                ),
                0,
                (
                    "The manifest/playlist is packaging metadata. A missing entry tells us what the "
                    "player is being offered, not why it is missing or whether packets were lost."
                ),
                ("protocols.packaging", "protocols.http"),
            ),
        ),
        lab_ids=(),
        next_lesson_id="lesson.protocols.adaptive-streaming",
        references=("RFC 9110 HTTP Semantics",),
    ),
    Lesson(
        lesson_id="lesson.protocols.adaptive-streaming",
        module_id="module.protocols",
        title="HLS and DASH: adaptive streaming formats",
        summary=(
            "Compare HLS playlists and DASH XML manifests, and see how versioned metadata and "
            "segments let a player switch quality."
        ),
        difficulty="intermediate",
        objectives=(
            "Introduce HLS (HTTP Live Streaming) and DASH (Dynamic Adaptive Streaming over HTTP) by full name.",
            "Describe how playlists/manifests list variants and segments.",
            "Explain why segment numbering and manifest parsing are separate from media packet checks.",
        ),
        prerequisite_concepts=("protocols.http", "protocols.packaging"),
        concept_ids=("protocols.hls", "protocols.dash"),
        content_blocks=(
            _b(
                "plain_language",
                "Two ways to describe adaptive streaming",
                (
                    "HLS (HTTP Live Streaming) uses text playlists (M3U8). A master playlist lists "
                    "quality variants, and each variant's media playlist lists media segments with "
                    "durations. DASH (Dynamic Adaptive Streaming over HTTP) uses an XML document called "
                    "an MPD (Media Presentation Description) listing periods, Adaptation Sets, "
                    "Representations, and segment URLs/templates. Both let a player choose among quality levels."
                ),
            ),
            _b(
                "formal_definition",
                "Standards and structure",
                (
                    "HLS is specified in RFC 8216 and commonly transports MPEG-TS or fragmented MP4 "
                    "segments. DASH is specified in ISO/IEC 23009-1 with XML MPD documents. Media "
                    "sequence numbers in HLS provide ordering; DASH timing attributes and segment "
                    "templates define timeline addressing. A malformed manifest or missing segment "
                    "is a packaging observation, not by itself a codec or network packet observation."
                ),
            ),
            _b(
                "visual",
                "Diagram: master -> variants -> segments",
                (
                    "Master manifest -> low/medium/high variants -> ordered segments -> media tracks. "
                    "The player may switch variants at segment boundaries, so measured bitrate can "
                    "change legitimately."
                ),
            ),
            _b(
                "worked_example",
                "Worked example: why a bitrate change may be normal",
                (
                    "A player fetches a 500 kb/s variant segment followed by a 2 Mb/s variant segment. "
                    "The bitrate increased, but the playlist intentionally offered multiple variants. "
                    "That observation alone is not an encoding fault; correlate with the manifest and "
                    "playback policy."
                ),
            ),
            _b(
                "practical_relevance",
                "What the analyzer reports",
                (
                    "The analyzer reports malformed playlists/manifests and segment-sequence gaps as "
                    "protocol/packaging observations. It preserves the exact evidence and avoids "
                    "claiming a network cause without packet-level or server-side evidence."
                ),
            ),
            _b(
                "recap",
                "Recap and next steps",
                (
                    "HLS and DASH are segmented HTTP approaches with different manifest formats. "
                    "Next, learn about real-time session protocols RTSP/RTP and contribution protocols "
                    "RTMP/SRT."
                ),
            ),
        ),
        glossary=(
            _t("HLS", "HTTP Live Streaming", "Segmented HTTP streaming protocol using M3U8 playlists (RFC 8216)."),
            _t("M3U8", "MPEG audio/video playlist", "Text playlist format used by HLS."),
            _t("DASH", "Dynamic Adaptive Streaming over HTTP", "Segmented HTTP streaming standard using XML MPD documents."),
            _t("MPD", "Media Presentation Description", "The XML manifest used by DASH."),
            _t("variant", "quality rendition", "One encoding version listed in an adaptive manifest."),
            _t("Representation", "encoded content version", "A DASH term for one encoding version within an Adaptation Set."),
        ),
        knowledge_checks=(
            _q(
                "check.protocols.hls-dash",
                "Which pairing is correct?",
                (
                    "HLS commonly uses M3U8 playlists; DASH uses XML MPD manifests.",
                    "HLS uses XML MPD manifests; DASH uses M3U8 playlists.",
                    "Both use only raw MPEG-TS with no manifests.",
                    "Both are video codecs rather than delivery formats.",
                ),
                0,
                (
                    "HLS playlists are M3U8 text files; DASH manifests are XML MPD documents. "
                    "Neither is a codec, and adaptive streaming relies on manifest metadata."
                ),
                ("protocols.hls", "protocols.dash"),
            ),
        ),
        next_lesson_id="lesson.protocols.realtime-transports",
        references=("RFC 8216 HTTP Live Streaming", "ISO/IEC 23009-1 Dynamic Adaptive Streaming over HTTP (DASH)"),
    ),
    Lesson(
        lesson_id="lesson.protocols.realtime-transports",
        module_id="module.protocols",
        title="Real-time transports: RTSP, RTP, RTMP, and SRT",
        summary=(
            "Compare session control, real-time packet delivery, and reliable contribution transports "
            "without assuming they expose the same measurements."
        ),
        difficulty="intermediate",
        objectives=(
            "Introduce RTSP, RTP, RTMP, and SRT by full name and role.",
            "Explain the difference between session control and media packet transport.",
            "Explain how retransmission can hide loss while adding latency.",
        ),
        prerequisite_concepts=("streaming.architecture",),
        concept_ids=("protocols.rtsp_rtp", "protocols.rtmp_srt"),
        content_blocks=(
            _b(
                "plain_language",
                "Different tools for different jobs",
                (
                    "RTSP (Real-Time Streaming Protocol) sets up and controls a media session, like "
                    "pressing play/pause on a remote stream. RTP (Real-time Transport Protocol) carries "
                    "the media packets themselves, with sequence numbers and timestamps. RTMP "
                    "(Real-Time Messaging Protocol) is a TCP-based live streaming protocol often used "
                    "from encoders to servers. SRT (Secure Reliable Transport) is a UDP-based protocol "
                    "that can retransmit lost data to improve reliability, at the cost of extra delay."
                ),
            ),
            _b(
                "formal_definition",
                "Control plane versus media plane",
                (
                    "RTSP (RFC 7826) is a control protocol; RTP (RFC 3550) is the media packet format "
                    "with sequence number, timestamp, and SSRC (Synchronization Source identifier). "
                    "RTMP is TCP-based; SRT uses UDP with configurable Automatic Repeat Request (ARQ) "
                    "retransmission and encryption. Protocol capabilities and statistics differ."
                ),
            ),
            _b(
                "visual",
                "Diagram: packet numbering and retransmission",
                (
                    "RTP packets 1,2,4 arrive: sequence 3 is missing unless it arrives later out of "
                    "order. With retransmission, the sender may resend 3; playback waits longer, so "
                    "loss may disappear from the final content while delay increases."
                ),
            ),
            _b(
                "worked_example",
                "Worked example: loss hidden by retransmission",
                (
                    "An RTP capture shows sequence 10 then 12. That is a sequence gap observation. If "
                    "SRT retransmits the missing data before the receiver consumes it, decoded media "
                    "may be clean while latency increased. Report the sequence observation and the "
                    "recovery possibility rather than declaring decoded media corrupt."
                ),
            ),
            _b(
                "practical_relevance",
                "Choosing the next test",
                (
                    "Record the protocol, sequence numbers, timestamps, and capture timing. If the "
                    "capture tool does not preserve raw packets, packet-level checks may be unavailable; "
                    "that is a coverage limitation to report."
                ),
            ),
            _b(
                "recap",
                "Recap and next steps",
                (
                    "RTSP controls sessions, RTP carries packets, RTMP uses TCP, and SRT can retransmit "
                    "over UDP. Next, examine the fixed 188-byte MPEG-TS packet format used by many "
                    "live streams."
                ),
            ),
        ),
        glossary=(
            _t("RTSP", "Real-Time Streaming Protocol", "Control protocol for setting up/controlling a streaming session (RFC 7826)."),
            _t("RTP", "Real-time Transport Protocol", "Packet format for real-time media with sequence numbers/timestamps (RFC 3550)."),
            _t("RTMP", "Real-Time Messaging Protocol", "TCP-based live contribution/delivery protocol."),
            _t("SRT", "Secure Reliable Transport", "UDP-based transport with optional retransmission and encryption."),
            _t("SSRC", "Synchronization Source identifier", "Identifier for one RTP media source."),
            _t("ARQ", "Automatic Repeat Request", "Retransmission after feedback; adds reliability and delay."),
        ),
        knowledge_checks=(
            _q(
                "check.protocols.rtp-seq",
                "RTP packets arrive with sequence numbers 10 then 12. What is the direct observation?",
                ("Sequence number 11 was not observed between them.", "The AAC decoder is broken.", "The HTTP server returned 500.", "PTS wraparound definitely happened."),
                0,
                (
                    "The sequence gap is directly observable. Possible causes include network loss, "
                    "reordering, capture drops, or retransmission not yet arrived; packet order and "
                    "timestamps help interpret it."
                ),
                ("protocols.rtsp_rtp",),
            ),
        ),
        references=("RFC 7826 RTSP", "RFC 3550 RTP", "SRT Alliance protocol specification"),
        next_lesson_id="lesson.mpegts.packets-pids",
    ),
    Lesson(
        lesson_id="lesson.mpegts.packets-pids",
        module_id="module.mpegts",
        title="MPEG-TS packets: sync byte, PID, and header fields",
        summary=(
            "Open a simplified MPEG-TS packet field by field and learn what PID, sync byte, flags, "
            "and continuity counter mean."
        ),
        difficulty="intermediate",
        objectives=(
            "Explain why MPEG-TS uses fixed 188-byte packets.",
            "Identify the sync byte (0x47), PID, header flags, and continuity counter fields.",
            "Explain what PID 0 and null PID 0x1FFF are used for.",
        ),
        prerequisite_concepts=("media.containers", "protocols.packaging"),
        concept_ids=("mpegts.packets", "mpegts.sync", "mpegts.pid"),
        content_blocks=(
            _b(
                "plain_language",
                "Fixed boxes with labels",
                (
                    "MPEG-TS (Moving Picture Experts Group Transport Stream) sends data in fixed boxes "
                    "of 188 bytes. Each box begins with byte 0x47 (hexadecimal 47), called the sync "
                    "byte. The next bytes identify a PID (Packet Identifier): a number telling which "
                    "substream the box belongs to. A 4-bit continuity counter counts payload packets "
                    "on that PID modulo 16. If the sync byte is missing where expected, the analyzer "
                    "has lost packet alignment (sync loss) and searches for the next plausible packet."
                ),
            ),
            _b(
                "formal_definition",
                "188-byte header layout",
                (
                    "The 4-byte MPEG-TS header is: sync byte 0x47; 1 bit transport_error_indicator "
                    "(TEI), 1 bit payload_unit_start_indicator (PUSI), 1 bit transport_priority, and "
                    "13-bit PID; 2 bits scrambling control, 2 bits adaptation_field_control, 4-bit "
                    "continuity counter. The remaining 184 bytes hold an adaptation field and/or payload. "
                    "PID 0 carries PSI (PAT); PID 0x1FFF is null padding."
                ),
                data={
                    "packet_bytes": 188,
                    "sync_byte_hex": "0x47",
                    "header_bytes": 4,
                    "pid_bits": 13,
                    "continuity_bits": 4,
                },
            ),
            _b(
                "visual",
                "Packet layout",
                (
                    "Byte 0 | Bytes 1-2 | Byte 3 | Bytes 4-187\n"
                    "0x47   | flags + 13-bit PID | scrambling/AFC/CC | adaptation + payload"
                ),
                data={
                    "fields": [
                        {"offset": 0, "field": "sync byte", "bits": 8, "example": "0x47"},
                        {"offset": 1, "field": "TEI/PUSI/priority/PID high", "bits": 8},
                        {"offset": 2, "field": "PID low", "bits": 8},
                        {"offset": 3, "field": "scrambling/AFC/continuity", "bits": 8},
                    ]
                },
            ),
            _b(
                "worked_example",
                "Worked example: inspect a synthetic packet",
                (
                    "Suppose the first header bytes are 47 40 40 13 (hex). The sync byte is 0x47. Byte 1 "
                    "has PUSI set and PID high bits 0; byte 2 is 0x40, giving PID 0x040 (64). Byte 3 "
                    "0x13 means payload-only adaptation control (01) and continuity counter 3. This is "
                    "a synthetic teaching example, not a live measurement."
                ),
                data={"hex": "47 40 40 13", "pid": 0x040, "continuity_counter": 3},
            ),
            _b(
                "practical_relevance",
                "Why offsets are kept",
                (
                    "The analyzer stores raw byte offsets and packet indexes so findings are "
                    "reproducible. A sync loss at byte offset X or a packet on PID Y can be inspected "
                    "again. Packet identity matters for comparing captures."
                ),
            ),
            _b(
                "lab",
                "Guided lab",
                (
                    "Run 'lab.ts_packet_fields' to parse a synthetic packet, then 'lab.controlled_fault' "
                    "to flip a sync byte and observe what changes. Both are labeled simulated."
                ),
                data={"lab_ids": ["lab.ts_packet_fields", "lab.controlled_fault"], "simulated": True},
            ),
            _b(
                "recap",
                "Recap and next steps",
                (
                    "MPEG-TS packets are 188 bytes with sync byte 0x47, PID, flags, and continuity "
                    "counter. Next, learn how tables (PAT/PMT) and PES headers describe programs and media."
                ),
            ),
        ),
        glossary=(
            _t("MPEG-TS", "Moving Picture Experts Group Transport Stream", "Packetized transport format (ISO/IEC 13818-1)."),
            _t("sync byte", "0x47", "Byte marking the start of a standard 188-byte packet."),
            _t("PID", "Packet Identifier", "13-bit label for one substream in the multiplex."),
            _t("hexadecimal", "base 16", "Notation where 0x47 equals decimal 71."),
            _t("TEI", "transport error indicator", "Flag marking a packet as errored by transport."),
            _t("PUSI", "payload unit start indicator", "Flag indicating a payload unit (PES/section) starts here."),
        ),
        knowledge_checks=(
            _q(
                "check.mpegts.packet-size",
                "What is the size and sync byte of a standard MPEG-TS packet?",
                ("188 bytes, sync byte 0x47", "512 bytes, sync byte 0x00", "188 bits, sync byte 0x11", "64 bytes, no fixed marker"),
                0,
                "Standard MPEG-TS packets are 188 bytes (4-byte header + 184 bytes adaptation/payload) and begin with 0x47. Hexadecimal 0x47 is decimal 71.",
                ("mpegts.packets",),
            ),
            _q(
                "check.mpegts.sync-vs-loss",
                "The analyzer is at an expected packet boundary and byte 0x47 is absent. What does that indicate?",
                ("Packet framing alignment was lost; it searches forward and records a sync-loss observation.", "The audio is silent.", "The timestamp wrapped.", "The HTTP manifest is malformed."),
                0,
                "A missing sync byte breaks packet alignment. The analyzer resynchronizes by searching for the next plausible sync byte and records the skipped bytes; it does not prove the original cause of the missing bytes.",
                ("mpegts.sync",),
            ),
        ),
        lab_ids=("lab.ts_packet_fields", "lab.controlled_fault"),
        next_lesson_id="lesson.mpegts.tables-pes",
        references=("ISO/IEC 13818-1 MPEG-2 Systems",),
    ),
    Lesson(
        lesson_id="lesson.mpegts.tables-pes",
        module_id="module.mpegts",
        title="PAT, PMT, and PES: program directory and media units",
        summary=(
            "Learn how a receiver discovers PIDs/tables and how PES headers carry elementary stream "
            "units and timestamps."
        ),
        difficulty="intermediate",
        objectives=(
            "Introduce PSI, PAT, PMT, and PES by full name.",
            "Explain how PAT/PMT map programs to PMT PIDs and elementary stream PIDs.",
            "Explain why PSI CRC errors, missing PAT, and malformed PES headers are distinct observations.",
        ),
        prerequisite_concepts=("mpegts.packets", "mpegts.pid", "media.tracks"),
        concept_ids=("mpegts.psi", "mpegts.pes"),
        content_blocks=(
            _b(
                "plain_language",
                "The directory and the payload labels",
                (
                    "MPEG-TS uses PSI (Program Specific Information) tables to tell a receiver which "
                    "PIDs belong to which program. The PAT (Program Association Table) is on PID 0 and "
                    "points to PMT PIDs. Each PMT (Program Map Table) lists the elementary PIDs and "
                    "their stream types, such as H.264 video or AAC audio. Inside an elementary PID, "
                    "a PES (Packetized Elementary Stream) header marks the start of a media unit and "
                    "may carry its presentation/decoding timestamps."
                ),
            ),
            _b(
                "formal_definition",
                "Section CRC and PES header checks",
                (
                    "PAT table_id 0x00 maps program_number to PMT PID; PMT table_id 0x02 carries the "
                    "PCR PID and elementary stream entries (stream_type, elementary_PID, descriptors). "
                    "PSI sections carry CRC-32; a mismatch is a CRC error. PES starts on payload_unit_start "
                    "packets and begins with start code 00 00 01, stream_id, optional PTS/DTS (33-bit, "
                    "90 kHz), and length fields. Malformed headers are reported separately from payload corruption."
                ),
            ),
            _b(
                "visual",
                "Directory tree",
                (
                    "PID 0 (PAT) -> Program 1 -> PMT PID 0x1000 -> video PID 0x100, audio PID 0x101. "
                    "PES on PID 0x100 carries video units and PTS/DTS; PES on PID 0x101 carries audio units."
                ),
            ),
            _b(
                "worked_example",
                "Worked example: missing PAT",
                (
                    "If packets exist but no PAT was observed, the analyzer can still see packets/PIDs "
                    "but cannot build the reliable program table mapping from PAT. It reports 'PAT "
                    "missing' with packet counts and evidence. That is not the same as a malformed PMT "
                    "or a corrupt CRC in a section that was observed."
                ),
            ),
            _b(
                "practical_relevance",
                "Why both layers matter",
                (
                    "A PMT CRC error may prevent a receiver from discovering an audio stream even though "
                    "audio packets are present on the wire. A malformed PES header may affect one "
                    "media unit. Separating table errors from payload-unit errors helps target the next test."
                ),
            ),
            _b(
                "recap",
                "Recap and next steps",
                (
                    "PAT/PMT describe programs and PIDs; PES headers frame media units and timestamps. "
                    "Next, examine continuity counters, which track packet sequence per PID."
                ),
            ),
        ),
        glossary=(
            _t("PSI", "Program Specific Information", "Tables describing programs and elementary streams in MPEG-TS."),
            _t("PAT", "Program Association Table", "PID 0 table pointing to PMT PIDs."),
            _t("PMT", "Program Map Table", "Table listing stream types/PIDs for one program."),
            _t("PES", "Packetized Elementary Stream", "Header/packet wrapper for one elementary stream with optional timestamps."),
            _t("CRC-32", "32-bit cyclic redundancy check", "Checksum in PSI sections for detecting corruption."),
            _t("PUSI", "payload unit start indicator", "Header flag for the packet starting a new PES/section."),
        ),
        knowledge_checks=(
            _q(
                "check.mpegts.pat-pmt",
                "What does the PAT point to?",
                ("PMT PIDs for each program", "AAC decoder binaries", "Network routers", "Audio PCM samples"),
                0,
                "The PAT (on PID 0) maps each program number to the PID carrying its PMT. The PMT then lists the elementary stream PIDs/types.",
                ("mpegts.psi",),
            ),
            _q(
                "check.mpegts.pes-start",
                "What should a PES header start with?",
                ("PES start code 00 00 01", "MPEG-TS sync byte 0x47 repeated four times", "HTTP status 200", "AAC sample rate only"),
                0,
                "A PES header begins with start code prefix 00 00 01 followed by a stream_id. The payload_unit_start_indicator marks packets where this can appear.",
                ("mpegts.pes",),
            ),
        ),
        next_lesson_id="lesson.mpegts.continuity",
        references=("ISO/IEC 13818-1 MPEG-2 Systems",),
    ),
    Lesson(
        lesson_id="lesson.mpegts.continuity",
        module_id="module.mpegts",
        title="Continuity counters: gaps, duplicates, repeats, and discontinuities",
        summary=(
            "Run a synthetic counter sequence, distinguish allowed duplicates from suspicious repeats, "
            "and see why a gap is not automatic proof of network loss."
        ),
        difficulty="intermediate",
        objectives=(
            "Explain how the 4-bit continuity counter advances for payload packets.",
            "Distinguish gap, allowed duplicate, suspicious repeat, and discontinuity indicator.",
            "Explain why capture drops and upstream loss can both explain a counter gap.",
        ),
        prerequisite_concepts=("mpegts.packets", "mpegts.pid"),
        concept_ids=("mpegts.continuity",),
        content_blocks=(
            _b(
                "plain_language",
                "A modulo-16 packet counter",
                (
                    "Packets with payload on a PID have a 4-bit continuity counter: 0,1,...,15, then "
                    "back to 0. If the analyzer sees 5 then 8, it expects 6 and records 2 missing "
                    "payload packets. If it sees 5 then 5 with identical payload once, that can be an "
                    "allowed duplicate; repeating again or repeating with different payload is "
                    "suspicious. Adaptation-only packets do not advance the counter. A discontinuity "
                    "indicator explicitly resets expectations and should not be treated as packet loss "
                    "by itself."
                ),
            ),
            _b(
                "formal_definition",
                "Tracking rules",
                (
                    "Continuity counter is 4 bits modulo 16. Payload packets advance by one; "
                    "adaptation-only packets do not. A single repeated counter with identical payload "
                    "is a legal duplicate (recorded, not counted as loss). Repeats with changed payload, "
                    "multiple repeats, or gaps are suspicious. Transport error indicator and "
                    "discontinuity indicator reset tracking for that PID; null PID 0x1FFF is ignored."
                ),
            ),
            _b(
                "visual",
                "Two sequences on PID 0x100",
                (
                    "Valid: 13, 14, 15, 0, 1 (wraps modulo 16).\n"
                    "Gap: 5, 8 -> expected 6, saw 8 => missing 2 payload packets.\n"
                    "Allowed duplicate: 5, 5 same payload -> info observation, not loss."
                ),
                data={"valid": [13, 14, 15, 0, 1], "gap": [5, 8], "duplicate": [5, 5]},
            ),
            _b(
                "worked_example",
                "Worked example: gap evidence and alternatives",
                (
                    "Counter jumps from 5 to 8 on audio PID 0x101 during a capture. The observer "
                    "records expected=6, actual=8, missing=2, raw offset, and payload hashes. Possible "
                    "explanations include packet loss before the capture, capture drops, or a sender "
                    "omission. Check capture drop counts and a source reference before blaming the network."
                ),
            ),
            _b(
                "practical_relevance",
                "Don't double-count legal behavior",
                (
                    "An allowed duplicate is informational; the analyzer should not score it as packet "
                    "loss. A discontinuity indicator is also not itself loss evidence. When transport "
                    "gaps and timestamp jumps occur together, keep both observations and evaluate "
                    "alternatives rather than assuming one explanation."
                ),
            ),
            _b(
                "lab",
                "Guided lab",
                (
                    "Run 'lab.continuity_counters' with sequences [1,2,3,4], [1,2,5], and [1,2,2]. The "
                    "lab clearly labels itself as a simulation and shows which analyzer rules fire."
                ),
                data={"lab_id": "lab.continuity_counters", "simulated": True},
            ),
            _b(
                "recap",
                "Recap and next steps",
                (
                    "Continuity counters find numbered gaps/repeats on a PID modulo 16, but their cause "
                    "is not automatic. Next, build the timing picture with PTS, DTS, PCR, and wraparound."
                ),
            ),
        ),
        glossary=(
            _t("continuity counter", "4-bit modulo-16 counter", "Payload packet sequence counter for each PID."),
            _t("gap", "skipped counter value", "One or more expected payload packet numbers absent."),
            _t("allowed duplicate", "same counter, identical payload, first repeat", "A legal repeated packet."),
            _t("discontinuity indicator", "adaptation-field flag", "Explicit signal that continuity/timing changes."),
            _t("TEI", "transport error indicator", "Header bit marking an errored packet."),
        ),
        knowledge_checks=(
            _q(
                "check.mpegts.continuity-wraparound",
                "Counters on a PID go 15 then 0. What does a correct tracker expect?",
                ("This is normal modulo-16 wrap; 0 is the next value.", "This is always a 15-packet gap.", "This means PTS wrapped.", "The PID changed."),
                0,
                "The counter is 4 bits (0-15), so after 15 the next payload packet is 0. This is ordinary counter wraparound, not a gap.",
                ("mpegts.continuity", "foundations.bits_bytes"),
            ),
            _q(
                "check.mpegts.continuity-cause",
                "A counter gap is observed in a receiver capture. What can be concluded?",
                ("Payload packet numbering skipped values; cause (loss/capture/upstream) needs more evidence.", "The decoder is unsupported.", "Silence in audio is proven.", "The manifest is malformed."),
                0,
                "The direct observation is skipped counter values. Network loss, capture drops, and sender omissions can all produce it; capture-drop stats and another capture point help distinguish them.",
                ("mpegts.continuity", "diagnosis.uncertainty"),
            ),
        ),
        lab_ids=("lab.continuity_counters",),
        next_lesson_id="lesson.timing.clock-timestamps",
        references=("ISO/IEC 13818-1 MPEG-2 Systems",),
    ),
    Lesson(
        lesson_id="lesson.timing.clock-timestamps",
        module_id="module.timing",
        title="PTS, DTS, PCR: clocks, ticks, and wraparound",
        summary=(
            "Learn the three MPEG-TS timing values, their units, and why wraparound is not a backward jump."
        ),
        difficulty="intermediate",
        objectives=(
            "Explain PTS, DTS, and PCR by full name and what each controls.",
            "Convert 90 kHz PTS ticks to seconds and explain 27 MHz PCR.",
            "Explain how 33-bit wraparound differs from an unexplained backward move.",
        ),
        prerequisite_concepts=("mpegts.pes", "mpegts.packets", "mpegts.pid"),
        concept_ids=("timestamps.pts", "timestamps.dts", "timestamps.pcr", "timestamps.wraparound"),
        content_blocks=(
            _b(
                "plain_language",
                "Three clocks on the label",
                (
                    "PTS (Presentation Timestamp) says when a frame/sample should be presented. DTS "
                    "(Decoding Timestamp) says when it must be decoded; DTS can be earlier than PTS "
                    "because some video frames are reordered. PCR (Program Clock Reference) samples the "
                    "program clock in transport packets. PTS/DTS count 90,000 ticks per second in 33 "
                    "bits; PCR counts 27,000,000 ticks per second. Because the counters have a maximum, "
                    "they wrap back to zero after enough time. A recognized wrap is normal, not a "
                    "backward jump or missing packet."
                ),
            ),
            _b(
                "formal_definition",
                "Units and modular arithmetic",
                (
                    "PTS/DTS are 33-bit fields at 90 kHz (tick = 1/90,000 s; wrap period 2^33 ticks ~ "
                    "26.5 hours). PCR is a 42-bit value: 33-bit base at 90 kHz plus 9-bit extension at "
                    "27 MHz. The analyzer unwraps modular values and treats a transition beyond half "
                    "the modulus with a reduction as wraparound; smaller negative deltas are backward "
                    "moves unless explained by discontinuity."
                ),
            ),
            _b(
                "visual",
                "Timeline and modular circle",
                (
                    "PTS timeline: 0 s -> 1 s -> 2 s -> ... -> 95443.7 s -> wraps to 0 s. DTS may be "
                    "slightly earlier than PTS for reordered video. PCR is sampled periodically on the "
                    "PCR PID."
                ),
                data={"pts_clock_hz": 90000, "pcr_clock_hz": 27000000, "pts_bits": 33, "pcr_bits": 42},
            ),
            _b(
                "worked_example",
                "Worked example: PTS ticks to seconds",
                (
                    "A PTS of 8,100,000 ticks divided by 90,000 ticks/s equals 90.0 seconds. A PTS of "
                    "270,000 ticks equals 3.0 seconds. If consecutive PTS values are 8,100,000 then "
                    "8,550,000, the difference is 450,000 ticks = 5.0 seconds, which exceeds a 0.5 s gap "
                    "threshold and would be recorded as a PTS-gap observation (assuming same PID and no "
                    "discontinuity explanation)."
                ),
                data={"pts_a": 8100000, "pts_b": 8550000, "seconds_a": 90.0, "seconds_b": 95.0, "delta_s": 5.0},
            ),
            _b(
                "practical_relevance",
                "Timing is not packet numbering",
                (
                    "A PTS gap is about presentation time; a continuity gap is about packet numbering. "
                    "They can occur together, but a timestamp jump alone does not prove packet loss, and "
                    "a packet gap does not always produce a timestamp gap in short captures."
                ),
            ),
            _b(
                "lab",
                "Guided lab",
                (
                    "Run 'lab.timestamp_timeline' to see a synthetic PTS/DTS progression, a gap, and a "
                    "recognized wrap. The lab uses the analyzer's actual timestamp logic on simulated "
                    "inputs and labels them as simulations."
                ),
                data={"lab_id": "lab.timestamp_timeline", "simulated": True},
            ),
            _b(
                "recap",
                "Recap and next steps",
                (
                    "PTS controls presentation, DTS decoding, PCR the program clock; fixed-width counters "
                    "wrap normally. Next, examine A/V sync offsets and explicit/implicit timestamp "
                    "discontinuities."
                ),
            ),
        ),
        glossary=(
            _t("PTS", "Presentation Timestamp", "33-bit 90 kHz timestamp for presentation timing."),
            _t("DTS", "Decoding Timestamp", "33-bit 90 kHz timestamp for decoding timing; may precede PTS."),
            _t("PCR", "Program Clock Reference", "42-bit (33-bit base + 9-bit extension) 27 MHz program clock sample."),
            _t("tick", "timestamp unit", "One count; 90,000 PTS ticks = 1 second."),
            _t("wraparound", "modular rollover", "A fixed-width counter returning to zero after its maximum."),
            _t("modulus", "wrap period", "For 33-bit PTS, 2^33 ticks."),
        ),
        knowledge_checks=(
            _q(
                "check.timing.pts-conversion",
                "How many seconds is 540,000 PTS ticks?",
                ("6 seconds", "0.6 seconds", "540 seconds", "90 seconds"),
                0,
                "PTS ticks are at 90,000 Hz: 540,000 / 90,000 = 6.0 seconds. Dividing units consistently avoids confusing ticks with seconds.",
                ("timestamps.pts",),
            ),
            _q(
                "check.timing.wrap",
                "A 33-bit PTS goes from near its maximum to a small value. What should a tracker consider?",
                ("A normal wraparound if the modular difference matches the wrap; recorded as informational.", "Definitely a network packet loss event.", "Definitely a decoder failure.", "An HTTP status error."),
                0,
                "Fixed-width clocks wrap. The analyzer checks the modular transition; a wrap is an informational observation and not by itself loss or a fault.",
                ("timestamps.wraparound", "timestamps.pts"),
            ),
        ),
        lab_ids=("lab.timestamp_timeline",),
        next_lesson_id="lesson.timing.sync-discontinuity",
        references=("ISO/IEC 13818-1 MPEG-2 Systems",),
    ),
    Lesson(
        lesson_id="lesson.timing.sync-discontinuity",
        module_id="module.timing",
        title="A/V synchronization and timestamp discontinuities",
        summary=(
            "Compare audio and video timelines and learn why explicit discontinuity flags change how "
            "a timestamp jump should be interpreted."
        ),
        difficulty="advanced",
        objectives=(
            "Explain how audio/video PTS offset is measured and what alternatives remain.",
            "Distinguish an explicit discontinuity indicator from an unexplained backward jump.",
            "Explain why discontinuity and packet loss can both be present or competing explanations.",
        ),
        prerequisite_concepts=("timestamps.pts", "timestamps.dts", "timestamps.pcr", "mpegts.continuity"),
        concept_ids=("timestamps.sync", "timestamps.discontinuity"),
        content_blocks=(
            _b(
                "plain_language",
                "Do sound and picture point to the same moment?",
                (
                    "Audio PTS and video PTS should describe the same presentation timeline. A large "
                    "persistent difference (audio PTS minus video PTS beyond tolerance) becomes an A/V "
                    "offset observation. That might come from muxing delay, sparse compared samples, "
                    "or timestamp errors. A discontinuity is a deliberate or recognized break in the "
                    "timeline, often signaled by the MPEG-TS discontinuity indicator. A jump next to "
                    "such a flag should not automatically be called packet loss."
                ),
            ),
            _b(
                "formal_definition",
                "Offset and discontinuity handling",
                (
                    "A/V offset compares latest audio PTS and video PTS with configurable tolerance "
                    "and cooldown. Discontinuities are explicit (adaptation_field discontinuity_indicator) "
                    "or implicit (backward/jump candidates). The analyzer keeps discontinuity flags and "
                    "timestamp jumps as separate observation families and correlates them without hiding "
                    "coincident transport corruption."
                ),
            ),
            _b(
                "visual",
                "Two timelines and a break flag",
                (
                    "Video PTS: 10.0, 10.4, 10.8 s. Audio PTS: 9.5, 9.9, 10.3 s -> offset about -0.5 s. "
                    "A discontinuity flag at 20.0 s followed by PTS restarting near 0 s resets the "
                    "timeline; the jump is not evidence of missing packets on its own."
                ),
            ),
            _b(
                "worked_example",
                "Worked example: flag plus jump plus transport gap",
                (
                    "If a timestamp jump occurs near an explicit discontinuity flag, the likely "
                    "explanation is a timeline discontinuity. If a continuity-counter gap also occurs on "
                    "the same PID in the same interval, transport corruption cannot be excluded; report "
                    "both evidence sets and keep the conclusion appropriately uncertain."
                ),
            ),
            _b(
                "practical_relevance",
                "Why context prevents false loss claims",
                (
                    "Real streams perform splices and resets. Reporting a discontinuity as packet loss "
                    "would be wrong, but ignoring simultaneous packet gaps would also be wrong. Evidence "
                    "correlation lets both hypotheses coexist with their supporting/contradicting evidence."
                ),
            ),
            _b(
                "recap",
                "Recap and next steps",
                (
                    "A/V offset compares presentation timelines; discontinuities explain some jumps but "
                    "do not erase coincident transport observations. Next, measure audio decoding, gaps, "
                    "and silence."
                ),
            ),
        ),
        glossary=(
            _t("A/V sync", "audio/video synchronization", "Matching audio and video presentation timelines."),
            _t("offset", "timeline difference", "Audio PTS minus video PTS at compared samples."),
            _t("discontinuity", "timeline break", "A break/reset in timestamp continuity, explicit or implicit."),
            _t("splice", "content transition", "Joining content, often with a timeline discontinuity."),
        ),
        knowledge_checks=(
            _q(
                "check.timing.discontinuity",
                "A PTS jump occurs immediately after an explicit discontinuity indicator. What is the best first interpretation?",
                ("A timeline discontinuity is a likely explanation; check for coincident transport corruption.", "It is definitely packet loss.", "It is definitely a decoder bug.", "It must be silence."),
                0,
                "The flag explicitly signals a discontinuity, so the jump alone is not loss evidence. If transport gaps also exist nearby, both explanations remain relevant.",
                ("timestamps.discontinuity", "timestamps.sync"),
            ),
        ),
        next_lesson_id="lesson.audio.codecs-measurement",
        references=("ISO/IEC 13818-1 MPEG-2 Systems",),
    ),
    Lesson(
        lesson_id="lesson.audio.codecs-measurement",
        module_id="module.audio-video",
        title="Audio diagnosis: AAC decoding, gaps, and silence",
        summary=(
            "Separate audio frame timing gaps, decoded PCM level (silence), and decoder errors so "
            "you do not confuse missing data with quiet content."
        ),
        difficulty="intermediate",
        objectives=(
            "Explain AAC frames, sample rate, channels, and decoding.",
            "Distinguish an audio frame-timestamp gap, decoded silence, and a decoder error.",
            "Explain why very low dBFS is not automatically a fault.",
        ),
        prerequisite_concepts=("audio.frames", "timestamps.pts"),
        concept_ids=("audio.aac", "audio.decoding", "audio.gaps", "audio.silence"),
        content_blocks=(
            _b(
                "plain_language",
                "Sound, frames, and quiet samples",
                (
                    "AAC (Advanced Audio Coding) compresses audio into frames. A decoder turns those "
                    "frames into PCM (Pulse-Code Modulation) samples. Three measurements are different: "
                    "(1) frame timestamps can jump, creating an audio gap; (2) decoded samples can have "
                    "very low level, called silence and measured in dBFS (decibels relative to full "
                    "scale); (3) a decoder can log an error when it rejects or cannot parse data. "
                    "Silence can be intentional quiet content, not necessarily missing audio."
                ),
            ),
            _b(
                "formal_definition",
                "Independent audio evidence channels",
                (
                    "Audio frame gap detection compares successive decoded frame timestamps against a "
                    "threshold. Decoded silence measures windowed RMS (root mean square) level in dBFS "
                    "below a threshold for a minimum duration. Decoder errors are decoder-emitted "
                    "messages from checking decode of the capture. These are recorded separately and "
                    "must not be collapsed into one 'bad audio' conclusion."
                ),
            ),
            _b(
                "visual",
                "Three rows of evidence",
                (
                    "Timestamps: frame at 1.0 s -> next at 1.05 s (normal) vs 2.0 s (gap).\n"
                    "PCM level: -22 dBFS (sound) vs -100 dBFS (near silence).\n"
                    "Decoder: no errors vs reported malformed AAC frame."
                ),
            ),
            _b(
                "worked_example",
                "Worked example: gap vs silence",
                (
                    "Audio frames at 1.0 s and 1.05 s have continuous timing and decoded PCM around "
                    "-90 dBFS for 2 seconds. That is a silence observation on continuous audio, which "
                    "could be an intentional pause. If instead the next frame timestamp jumps from "
                    "1.05 s to 2.05 s, that is a 1.0 s audio gap observation; decoded level alone cannot "
                    "tell you why the timeline jumped."
                ),
            ),
            _b(
                "practical_relevance",
                "What next test to choose",
                (
                    "For a gap, look for coincident MPEG-TS continuity/timestamp evidence and a source "
                    "capture. For silence, verify source content or another decoder/player. For decoder "
                    "errors, test an independent decoder and confirm codec/profile support."
                ),
            ),
            _b(
                "recap",
                "Recap and next steps",
                (
                    "Audio gaps are missing timeline intervals; silence is low decoded level; decoder "
                    "errors are decoder reports. Next, examine video frames, codecs, and decoding."
                ),
            ),
        ),
        glossary=(
            _t("AAC", "Advanced Audio Coding", "Compressed audio codec (ISO/IEC 14496-3)."),
            _t("PCM", "Pulse-Code Modulation", "Uncompressed audio samples."),
            _t("dBFS", "decibels relative to full scale", "Digital level where 0 is maximum and very negative values are near silence."),
            _t("RMS", "root mean square", "Windowed signal magnitude measure."),
            _t("audio gap", "missing audio timeline interval", "A jump between consecutive audio frame timestamps."),
            _t("decoder error", "reported decoding failure", "Decoder log/message that data could not be decoded."),
        ),
        knowledge_checks=(
            _q(
                "check.audio.silence-vs-gap",
                "Decoded audio is near -90 dBFS for 2 seconds, but frame timestamps continue smoothly every 20 ms. What is observed?",
                ("Decoded silence with continuous timing (not a timestamp gap).", "A 2-second audio timestamp gap.", "A transport continuity gap.", "A PTS wraparound."),
                0,
                "Smooth frame timestamps and very low decoded level describe silence on continuous audio. It might be real quiet content; a timestamp gap would require missing timeline intervals.",
                ("audio.silence", "audio.gaps", "audio.decoding"),
            ),
        ),
        lab_ids=(),
        next_lesson_id="lesson.video.frames-decoding",
        references=("ISO/IEC 14496-3 AAC",),
    ),
    Lesson(
        lesson_id="lesson.video.frames-decoding",
        module_id="module.audio-video",
        title="Video diagnosis: codecs, frames, and decoding",
        summary=(
            "Understand frame timing, codec dependence, and why a decoder error can reflect "
            "compatibility rather than network damage."
        ),
        difficulty="intermediate",
        objectives=(
            "Explain frame rate, keyframes, and inter-frame dependence.",
            "Explain the difference between container timestamps and decoder errors.",
            "Explain why comparing independent decoders helps isolate compatibility.",
        ),
        prerequisite_concepts=("video.frames", "timestamps.pts"),
        concept_ids=("video.codecs", "video.decoding"),
        content_blocks=(
            _b(
                "plain_language",
                "Pictures that depend on other pictures",
                (
                    "Video is a sequence of pictures at a frame rate in fps (frames per second). "
                    "H.264 (Advanced Video Coding) compresses video by storing some full keyframes and "
                    "other frames as changes relative to reference pictures. If a reference picture is "
                    "missing or damaged, the decoder may show errors for later frames too. A decoder "
                    "error can also occur when a player does not support the codec/profile even though "
                    "the bits arrived intact."
                ),
            ),
            _b(
                "formal_definition",
                "Timing versus decoding",
                (
                    "Video frames have presentation timestamps; frame-timestamp gaps measure missing "
                    "timeline intervals. A video decoder reconstructs pictures and reports parse/"
                    "reconstruction errors. H.264 profiles/levels define supported tools/constraints; "
                    "compatibility failures are decoder/player-domain hypotheses, distinct from transport "
                    "continuity gaps and timestamp offsets."
                ),
            ),
            _b(
                "visual",
                "Reference chain",
                (
                    "Keyframe I0 -> predicted P1 -> predicted P2. If P1 data is missing, P2 may also "
                    "fail to decode even if its own bytes arrived. That creates a burst of decoder "
                    "errors that can outlast the original lost packet."
                ),
            ),
            _b(
                "worked_example",
                "Worked example: same file, two decoders",
                (
                    "Saved capture decodes cleanly with decoder A but reports errors with decoder B. "
                    "The file has no observed transport/timestamp defects. That pattern points toward "
                    "decoder/player compatibility for B (codec/profile/implementation) rather than a "
                    "confirmed source defect. If both decoders fail and transport evidence is clean, "
                    "the next test is another decoder or source comparison."
                ),
            ),
            _b(
                "practical_relevance",
                "Avoiding overclaiming",
                (
                    "A single decoder error is a decoder-specific observation. Report which decoder "
                    "produced it, what evidence was found elsewhere, and what comparison is needed "
                    "before naming the fault domain."
                ),
            ),
            _b(
                "recap",
                "Recap and next steps",
                (
                    "Video frames have timing and dependence; decoder errors need compatibility context. "
                    "Next, examine network throughput, latency, and packet loss."
                ),
            ),
        ),
        glossary=(
            _t("H.264", "ITU-T H.264 / ISO/IEC 14496-10 (AVC)", "A common compressed video codec."),
            _t("fps", "frames per second", "Video frame rate unit."),
            _t("keyframe", "independent reference picture", "A picture decodable without earlier pictures."),
            _t("reference frame", "prediction source picture", "A previously decoded picture used to reconstruct another."),
            _t("profile", "codec tool subset", "A defined set of codec features a decoder may support."),
        ),
        knowledge_checks=(
            _q(
                "check.video.decoder-compat",
                "A capture has no transport/timestamp defects. Decoder A succeeds, decoder B reports errors. What is the best next interpretation?",
                ("Compare decoder/player compatibility; B's error alone does not prove source corruption.", "The network definitely lost video packets.", "PTS must have wrapped.", "The audio must be silent."),
                0,
                "One failing decoder on a clean capture is a decoder-specific observation. Testing another independent decoder/player helps isolate compatibility; transport loss is not supported by the clean checks.",
                ("video.decoding", "diagnosis.uncertainty"),
            ),
        ),
        next_lesson_id="lesson.network.path-symptoms",
        references=("ISO/IEC 14496-10 / ITU-T H.264",),
    ),
    Lesson(
        lesson_id="lesson.network.path-symptoms",
        module_id="module.network",
        title="Network symptoms: throughput, latency, jitter, loss, and retransmission",
        summary=(
            "Tell apart delivery rate, delay, delay variation, and loss, and see which symptoms "
            "can look alike in a capture."
        ),
        difficulty="beginner",
        objectives=(
            "Define throughput, latency, jitter, packet loss, and retransmission with units.",
            "Explain why low throughput, stalls, and packet loss are related but not identical.",
            "Explain why capture drops can mimic network loss.",
        ),
        prerequisite_concepts=("streaming.architecture",),
        concept_ids=("network.throughput", "network.latency", "network.packet_loss"),
        content_blocks=(
            _b(
                "plain_language",
                "Four different network measurements",
                (
                    "Throughput is how much data arrives per second (bits or bytes per second). "
                    "Latency is delay from sender to receiver. Jitter is how much that delay varies. "
                    "Packet loss means some data units never arrive. Retransmission sends missing data "
                    "again, which can fix content but adds delay. A stream can have high average "
                    "throughput and still stall if data arrives in bursts with long gaps."
                ),
            ),
            _b(
                "formal_definition",
                "Measurement definitions",
                (
                    "Throughput = delivered bytes/bits divided by interval time. Latency = receive time "
                    "minus send/request time. Jitter = variation in delay/arrival intervals. Packet "
                    "loss = missing transmitted units, sometimes visible as sequence/continuity gaps. "
                    "Timeouts/stalls are observations that progress did not occur within a configured "
                    "window; they identify a symptom point, not the failing component."
                ),
            ),
            _b(
                "visual",
                "Three delivery traces",
                (
                    "High throughput with stall: bytes arrive fast, then nothing for 3 s, then fast "
                    "again. Low throughput: bytes trickle steadily. Loss: sequence numbers skip 7, 8. "
                    "All three could cause a playback problem, but the measurements differ."
                ),
            ),
            _b(
                "worked_example",
                "Worked example: average rate hides a stall",
                (
                    "A 10 s capture delivers 2 MB total: average = 1.6 Mb/s (since 1 byte = 8 bits), "
                    "but all bytes arrived in the first 2 s with an 8 s stall after. Average throughput "
                    "looks fine, yet a player with a small buffer may underrun during the stall. Keep "
                    "timing windows, not just a total average."
                ),
            ),
            _b(
                "practical_relevance",
                "Capture quality and loss",
                (
                    "If the capture tool reports dropped capture data, a continuity gap in the artifact "
                    "could have happened during capture rather than in the network. Capture drop "
                    "statistics reduce confidence in network-loss conclusions; an incomplete capture "
                    "must not be treated as a faithful reference."
                ),
            ),
            _b(
                "lab",
                "Guided lab",
                (
                    "Run 'lab.buffer_fill' to simulate arrival/consumption rates and 'lab.network_symptoms' "
                    "to compare simulated low throughput, stall, and loss traces. Both are visibly "
                    "labeled simulations."
                ),
                data={"lab_ids": ["lab.buffer_fill", "lab.network_symptoms"], "simulated": True},
            ),
            _b(
                "recap",
                "Recap and next steps",
                (
                    "Throughput, latency, jitter, loss, and retransmission answer different questions. "
                    "Next, model playback buffering as a producer/consumer queue."
                ),
            ),
        ),
        glossary=(
            _t("throughput", "delivered data per second", "Bits or bytes received per unit time."),
            _t("latency", "delay", "Time from send/request to receive/response."),
            _t("jitter", "delay variation", "Change/variation in packet arrival timing."),
            _t("packet loss", "missing transmitted data units", "Packets sent but not received."),
            _t("retransmission", "resending missing data", "Recovery that adds delay."),
            _t("stall", "no progress interval", "No new data arriving for longer than a threshold."),
        ),
        knowledge_checks=(
            _q(
                "check.network.definitions",
                "Which statement describes jitter?",
                ("Variation in packet delay/arrival timing over time.", "Total bytes received per second.", "The number of codecs in a manifest.", "The decoded audio level in dBFS."),
                0,
                "Jitter is variation in delay/arrival timing, distinct from average throughput (data per second) and from loss (missing data).",
                ("network.throughput", "network.latency"),
            ),
        ),
        lab_ids=("lab.network_symptoms",),
        next_lesson_id="lesson.playback.buffer-behavior",
    ),
    Lesson(
        lesson_id="lesson.playback.buffer-behavior",
        module_id="module.playback",
        title="Playback buffering: fill levels, underruns, and rate changes",
        summary=(
            "Model a player buffer as a fill level changed by arrivals and playback consumption, "
            "then see how underrun risk differs from missing packets."
        ),
        difficulty="intermediate",
        objectives=(
            "Explain how buffer fill changes with producer (arrival) and consumer (playback) rates.",
            "Explain buffer underrun and why average bitrate alone does not rule it out.",
            "Explain why bitrate changes can be legitimate content/adaptive behavior.",
        ),
        prerequisite_concepts=("streaming.architecture", "network.throughput"),
        concept_ids=("buffering.playback", "buffering.underrun", "buffering.rate"),
        content_blocks=(
            _b(
                "plain_language",
                "A waiting area for bits",
                (
                    "A player stores some stream data in a buffer before playing. If data arrives "
                    "faster than playback consumes it, buffer fill grows; if playback consumes faster "
                    "than data arrives, fill drops. If fill reaches zero, playback underruns and "
                    "stutters. Adding buffer size helps absorb stalls, but delays playback. Bitrate "
                    "can change naturally with scene complexity (variable bitrate) or quality switching."
                ),
            ),
            _b(
                "formal_definition",
                "Producer/consumer queue",
                (
                    "Let B(t) be buffered data/playback-time, A(t) arrival rate, C(t) consumption rate. "
                    "dB/dt = A - C while playing. Underrun occurs when B would reach zero; a large "
                    "enough stall or A < C period triggers it. Underrun risk from capture is an inference "
                    "using delivery windows; internal player buffer telemetry is usually not observable "
                    "from a single capture."
                ),
            ),
            _b(
                "visual",
                "Fill level simulation",
                (
                    "Buffer starts at 2 s. Arrival 0.5x consumption for 4 s drains it; arrival 1.5x "
                    "consumption refills it. The exact outcome depends on buffer capacity, start level, "
                    "and content bitrate."
                ),
                data={"initial_buffer_s": 2.0, "consumption_rate": 1.0, "stall_arrival_rate": 0.5},
            ),
            _b(
                "worked_example",
                "Worked example: burst then stall",
                (
                    "A 4 s buffer receives 4 s of media immediately, then no data for 6 s while playback "
                    "continues at 1x. After 4 s of playback the buffer is empty, leaving 2 s of stall "
                    "before new data arrives. The average arrival over a long window can look adequate "
                    "even though the burst/stall pattern causes underrun."
                ),
            ),
            _b(
                "practical_relevance",
                "Rate-change caveats",
                (
                    "A bitrate change measured in chunks can be adaptive player switching or variable "
                    "content complexity. Report the window/rate evidence and note that legitimate "
                    "changes exist; use manifest/player policy to interpret."
                ),
            ),
            _b(
                "lab",
                "Guided lab",
                (
                    "Run 'lab.buffer_fill' to change arrival rate and observe simulated fill/underrun. "
                    "The result is a simplified teaching model, clearly labeled simulated, not a "
                    "measurement of your player."
                ),
                data={"lab_id": "lab.buffer_fill", "simulated": True},
            ),
            _b(
                "recap",
                "Recap and next steps",
                (
                    "Buffers turn rate differences into fill changes; underrun is a queue-empty event; "
                    "bitrate changes often need context. Next, connect evidence to hypotheses and "
                    "uncertainty."
                ),
            ),
        ),
        glossary=(
            _t("buffer", "temporary waiting store", "Queued media data/playback time."),
            _t("underrun", "buffer empty during playback", "Playback needs data but the queue is empty."),
            _t("consumption rate", "playback media rate", "How fast playback uses buffered data."),
            _t("VBR", "Variable Bit Rate", "Encoding where bitrate varies with content complexity."),
            _t("window", "measurement interval", "Time span used for rate calculations."),
        ),
        knowledge_checks=(
            _q(
                "check.playback.underrun",
                "Can a stream with high long-term average throughput still underrun?",
                ("Yes, if arrivals are bursty with long stalls and buffering is exhausted.", "No, average throughput always prevents underrun.", "Only if the video codec is H.264.", "Only if HTTP status is 200."),
                0,
                "Playback consumes continuously. A burst followed by a stall can drain the buffer even if the long-term average rate is high.",
                ("buffering.underrun", "network.throughput", "buffering.playback"),
            ),
        ),
        lab_ids=("lab.buffer_fill",),
        next_lesson_id="lesson.diagnosis.evidence-correlation",
    ),
    Lesson(
        lesson_id="lesson.diagnosis.evidence-correlation",
        module_id="module.diagnosis",
        title="Evidence, uncertainty, and observation correlation",
        summary=(
            "Keep measured observations separate from hypotheses, group related evidence, and "
            "explain what remains unknown."
        ),
        difficulty="advanced",
        objectives=(
            "Separate observations (facts) from hypotheses (interpretations).",
            "Explain correlation scope/time grouping and why correlation is not causation.",
            "Explain why missing checks and ambiguous evidence must be reported.",
        ),
        prerequisite_concepts=(
            "mpegts.continuity",
            "timestamps.pts",
            "audio.decoding",
            "video.decoding",
        ),
        concept_ids=("diagnosis.evidence", "diagnosis.uncertainty", "diagnosis.correlation"),
        content_blocks=(
            _b(
                "plain_language",
                "Facts first, explanations second",
                (
                    "An observation is what the analyzer measured: for example a timestamp gap with "
                    "exact values and offsets. A hypothesis is an explanation that cites observations, "
                    "such as 'audio transport corruption is likely.' Hypotheses can be wrong, so they "
                    "carry confidence, contradicting evidence, missing evidence, and a suggested next "
                    "test. Correlation groups observations that share a track/PID and time window; it "
                    "helps organize evidence but does not prove one thing caused another."
                ),
            ),
            _b(
                "formal_definition",
                "Contract chain",
                (
                    "raw observation -> interpretation -> hypothesis -> confidence -> next test. "
                    "Observations store detector, version, parameters, offsets/time, and evidence values. "
                    "Findings reference supporting/contradicting event IDs, list missing evidence, and "
                    "never replace observations. Missing checks are logged with reasons and lower "
                    "coverage; they are not counted as passed."
                ),
            ),
            _b(
                "visual",
                "Evidence chain",
                (
                    "Event A (continuity gap PID 0x101 at 10.2 s) + Event B (audio PTS gap at 10.3 s) "
                    "-> correlation group (same scope/time) -> hypothesis cites A+B -> confidence and "
                    "missing source reference -> next test: capture at origin."
                ),
            ),
            _b(
                "worked_example",
                "Worked example: same-time events, competing explanations",
                (
                    "A discontinuity flag and a timestamp jump occur together; a transport gap also "
                    "occurs nearby. The analyzer can report a discontinuity hypothesis while noting the "
                    "coincident transport corruption as contradicting evidence. Both raw observations "
                    "remain visible; neither explanation silently deletes the other."
                ),
            ),
            _b(
                "practical_relevance",
                "Uncertainty is a result",
                (
                    "A report that says 'storage captured 0 dropped bytes; timestamps check ran on 2 "
                    "audio PIDs; no gap observed' is different from 'audio is fine.' If the necessary "
                    "check did not run, the output must say not analyzed and explain why."
                ),
            ),
            _b(
                "recap",
                "Recap and next steps",
                (
                    "Observations, hypotheses, and correlations have distinct roles. Next, use aligned "
                    "comparisons and multiple decoders to isolate fault domains."
                ),
            ),
        ),
        glossary=(
            _t("observation", "measured fact", "Parsed/measured evidence with detector and values."),
            _t("hypothesis", "interpretation with evidence IDs", "An explanation that could be wrong; cites supporting/contradicting evidence."),
            _t("correlation", "grouping related observations", "Grouping by shared scope and time without asserting causation."),
            _t("coverage", "fraction of checks completed", "How much planned analysis actually ran."),
            _t("provisional", "tentative due to gaps", "Result likely to change with more evidence."),
            _t("confidence", "0..1 heuristic strength", "Product confidence estimate, not a calibrated probability."),
        ),
        knowledge_checks=(
            _q(
                "check.diagnosis.observation-hypothesis",
                "Which is a hypothesis rather than a raw observation?",
                ("'Audio transport corruption is a likely contributor' citing event IDs.", "'A continuity counter jumped from 5 to 8 on PID 0x101.'", "'PTS at packet 20 was 8100000 and at packet 21 was 8550000.'", "'The decoder wrote this error line.'"),
                0,
                "The other three are direct measured/parsed records. The first is an interpretation (hypothesis) that must cite observations and can be wrong or compete with alternatives.",
                ("diagnosis.evidence", "diagnosis.uncertainty"),
            ),
        ),
        next_lesson_id="lesson.diagnosis.comparative-isolation",
    ),
    Lesson(
        lesson_id="lesson.diagnosis.comparative-isolation",
        module_id="module.diagnosis",
        title="Comparative fault isolation: source, path, or decoder?",
        summary=(
            "Use alignment and multiple capture points to narrow fault domains, and know when the "
            "honest answer is inconclusive."
        ),
        difficulty="advanced",
        objectives=(
            "Explain how capture alignment works using payload fingerprints or timestamps.",
            "Describe how source/receiver comparison narrows fault domain.",
            "Explain how independent decoder comparison isolates decoder/player compatibility.",
            "Explain why remuxing/transcoding breaks packet identity assumptions.",
        ),
        prerequisite_concepts=("diagnosis.evidence", "diagnosis.correlation", "streaming.architecture"),
        concept_ids=("diagnosis.comparison", "diagnosis.fault_isolation"),
        content_blocks=(
            _b(
                "plain_language",
                "Compare two snapshots of the same stream",
                (
                    "If you capture the stream at the source/encoder and again at a receiver, you can "
                    "ask which defects appear on each side. First you align the captures in time: "
                    "matching identical packet payloads gives strong alignment; when packets differ, "
                    "timestamps can provide approximate alignment. If alignment is unreliable, do not "
                    "claim a localized defect. If the source reference is clean and trustworthy while "
                    "the receiver has a defect, the fault points between capture points. If a saved "
                    "capture is clean but one decoder fails while another succeeds, decoder/player "
                    "compatibility is implicated."
                ),
            ),
            _b(
                "formal_definition",
                "Alignment and fault domains",
                (
                    "Alignment uses unique packet payload fingerprints or timestamp anchors. "
                    "Packet-level alignment requires preserved packet structure; remuxing/transcoding/"
                    "PID changes/restamping break that identity. CaptureObservation compares defect "
                    "families between trustworthy source references and receiver captures. Fault domains "
                    "are source_or_upstream, between_capture_points, decoder_or_player, or inconclusive."
                ),
            ),
            _b(
                "visual",
                "Decision matrix",
                (
                    "Source clean + receiver defect + good alignment -> between capture points.\n"
                    "Source defect + receiver defect -> source/upstream (within the compared interval).\n"
                    "One decoder fails, another succeeds on same clean capture -> decoder/player.\n"
                    "Alignment inconclusive or source untrusted -> inconclusive + next test."
                ),
                data={
                    "rows": [
                        {"source": "clean", "receiver": "defect", "domain": "between_capture_points"},
                        {"source": "defect", "receiver": "defect", "domain": "source_or_upstream"},
                        {"decoders": "one fails, one succeeds on clean capture", "domain": "decoder_or_player"},
                        {"alignment": "inconclusive", "domain": "inconclusive"},
                    ]
                },
            ),
            _b(
                "worked_example",
                "Worked example: receiver-only evidence",
                (
                    "A receiver capture shows an audio continuity gap and audio silence. No source "
                    "reference exists. The analyzer can describe both observations and form a cautious "
                    "hypothesis, but it cannot prove whether the gap originated at the source or on the "
                    "delivery path. The next test is to capture a source reference over the same "
                    "interval and compare aligned evidence."
                ),
            ),
            _b(
                "practical_relevance",
                "Capture manifests and trustworthy references",
                (
                    "A shareable manifest records roles, host labels, redacted source IDs, time windows, "
                    "clock source, artifact SHA-256, and capture drops. A source reference with capture "
                    "drops or missing hash is not trustworthy; a manifest can request the missing "
                    "source-side capture without exposing credentials."
                ),
            ),
            _b(
                "lab",
                "Guided lab",
                (
                    "Run 'lab.decoder_comparison' to see how simulated decoder outcomes interact with "
                    "a simulated clean/defective capture. The lab labels all simulated data clearly."
                ),
                data={"lab_id": "lab.decoder_comparison", "simulated": True},
            ),
            _b(
                "recap",
                "Recap and next steps",
                (
                    "Comparison needs reliable alignment; source/path/decoder conclusions require "
                    "specific evidence patterns; missing evidence yields inconclusive + next test. "
                    "You have completed the core learning path; you can revisit any lesson or run the "
                    "simulated labs independently."
                ),
            ),
        ),
        glossary=(
            _t("alignment", "cross-capture matching", "Correspondence between times/packets in two captures."),
            _t("source reference", "capture near origin", "Capture taken upstream of the path being investigated."),
            _t("fault domain", "fault location class", "Source/upstream, between capture points, decoder/player, or inconclusive."),
            _t("trustworthy capture", "valid reference", "Capture with available artifact, hash, and no non-artifact drops."),
            _t("remux", "repackaging", "Changing container/packetization without re-encoding; breaks packet identity."),
            _t("transcoding", "re-encoding media", "Decoding and encoding to another codec/parameters; breaks packet identity."),
            _t("competing hypothesis", "alternative explanation", "Another explanation consistent with available evidence."),
        ),
        knowledge_checks=(
            _q(
                "check.diagnosis.comparison-alignment",
                "Two captures are remuxed so packet payloads no longer match, and timestamps are the only clue. What is the consequence?",
                ("Packet-level alignment is unavailable; timestamp alignment may be approximate, and conclusions must reflect that quality.", "The captures are definitely identical packets.", "Remuxing proves packet loss.", "Decoder comparison is impossible in all cases."),
                0,
                "Remuxing changes packet framing/payload identity; the analyzer must not assume packet identity. Timestamp alignment can still be attempted with appropriate quality/confidence limits.",
                ("diagnosis.comparison", "media.containers"),
            ),
            _q(
                "check.diagnosis.decoder",
                "One decoder fails, another succeeds on the same saved capture with no observed defects. What hypothesis is supported?",
                ("Decoder/player compatibility for the failing decoder could explain the errors.", "The network definitely dropped audio packets.", "The source encoder definitely corrupted the stream.", "The manifest is definitely malformed."),
                0,
                "A clean input baseline plus a failing and succeeding decoder supports a decoder/player-specific explanation. It does not prove network/source corruption.",
                ("diagnosis.fault_isolation", "video.decoding", "audio.decoding"),
            ),
        ),
        lab_ids=("lab.decoder_comparison",),
        next_lesson_id=None,
        references=("RFC 8216 HTTP Live Streaming", "ISO/IEC 13818-1 MPEG-2 Systems"),
    ),
)

LESSONS: dict[str, Lesson] = {lesson.lesson_id: lesson for lesson in _LESSONS}


_MODULE_ROWS: tuple[tuple[str, str, str, str], ...] = (
    (
        "module.foundations",
        "Foundations: media and streaming from zero",
        "Start with bits, samples, codecs, containers, tracks, and the streaming pipeline.",
        "beginner",
    ),
    (
        "module.protocols",
        "Protocols and packaging",
        "HTTP, manifests, segments, HLS, DASH, RTSP/RTP, RTMP, and SRT.",
        "beginner",
    ),
    (
        "module.mpegts",
        "MPEG Transport Stream (MPEG-TS) foundations",
        "Packets, PIDs, tables, PES headers, and continuity counters.",
        "intermediate",
    ),
    (
        "module.timing",
        "Media timing and synchronization",
        "PTS, DTS, PCR, wraparound, A/V offsets, and discontinuities.",
        "intermediate",
    ),
    (
        "module.audio-video",
        "Audio and video diagnosis",
        "AAC decoding, audio gaps/silence, video codecs, frames, and decoder evidence.",
        "intermediate",
    ),
    (
        "module.network",
        "Network behavior",
        "Throughput, latency, jitter, packet loss, retransmission, and capture drops.",
        "beginner",
    ),
    (
        "module.playback",
        "Buffering and playback",
        "Producer/consumer buffering, underruns, and rate changes.",
        "intermediate",
    ),
    (
        "module.diagnosis",
        "Advanced fault isolation",
        "Evidence contracts, correlation, uncertainty, comparison, and fault domains.",
        "advanced",
    ),
)

MODULES: dict[str, LessonModule] = {}
for _order, (_module_id, _title, _description, _difficulty) in enumerate(_MODULE_ROWS, start=1):
    _lesson_ids = tuple(lesson.lesson_id for lesson in _LESSONS if lesson.module_id == _module_id)
    MODULES[_module_id] = LessonModule(
        module_id=_module_id,
        title=_title,
        description=_description,
        lesson_ids=_lesson_ids,
        order=_order,
        difficulty=_difficulty,
    )

_LESSON_ORDER: tuple[str, ...] = tuple(
    lesson_id
    for module in sorted(MODULES.values(), key=lambda item: item.order)
    for lesson_id in module.lesson_ids
)


def lesson_ids_in_order() -> list[str]:
    return list(_LESSON_ORDER)


def lessons_for_concept(concept_id: str) -> list[Lesson]:
    return [lesson for lesson in _LESSONS if concept_id in lesson.concept_ids]


def lessons_for_code(code: str) -> list[Lesson]:
    from core.models.codes import code_info

    concept_ids = code_info(code).related_concepts
    result: list[Lesson] = []
    for lesson in _LESSONS:
        if any(concept_id in lesson.concept_ids for concept_id in concept_ids):
            result.append(lesson)
    return result


def validate_curriculum() -> list[str]:
    """Validate lesson structure, prerequisites, lesson coverage, and routes."""
    validate_concept_graph()
    errors: list[str] = []
    seen_concepts: set[str] = set()
    seen_lessons: set[str] = set()
    for lesson in _LESSONS:
        if lesson.lesson_id in seen_lessons:
            errors.append(f"Duplicate lesson id {lesson.lesson_id}")
        seen_lessons.add(lesson.lesson_id)
        if lesson.module_id not in MODULES:
            errors.append(f"{lesson.lesson_id}: unknown module {lesson.module_id}")
        for concept_id in lesson.concept_ids:
            if concept_id not in CONCEPTS:
                errors.append(f"{lesson.lesson_id}: unknown concept {concept_id}")
            else:
                seen_concepts.add(concept_id)
        for concept_id in lesson.prerequisite_concepts:
            if concept_id not in CONCEPTS:
                errors.append(f"{lesson.lesson_id}: unknown prerequisite {concept_id}")
        if lesson.next_lesson_id and lesson.next_lesson_id not in LESSONS:
            errors.append(f"{lesson.lesson_id}: unknown next lesson {lesson.next_lesson_id}")
        # Lesson prerequisite concepts should be taught before or in the lesson through its concepts.
        for concept in lesson.concept_ids:
            for prereq in CONCEPTS[concept].prerequisites:
                if prereq in lesson.concept_ids or prereq in lesson.prerequisite_concepts:
                    continue
                prereq_lessons = [
                    candidate.lesson_id
                    for candidate in _LESSONS
                    if prereq in candidate.concept_ids
                    and _LESSON_ORDER.index(candidate.lesson_id) < _LESSON_ORDER.index(lesson.lesson_id)
                ]
                if not prereq_lessons:
                    errors.append(
                        f"{lesson.lesson_id}: concept {concept} prerequisite {prereq} is not taught earlier or listed"
                    )
        required_kinds = {"plain_language", "formal_definition", "worked_example", "visual", "practical_relevance", "recap"}
        kinds = {block.kind for block in lesson.content_blocks}
        missing_kinds = required_kinds - kinds
        if missing_kinds:
            errors.append(f"{lesson.lesson_id}: missing content blocks {sorted(missing_kinds)}")
        for block in lesson.content_blocks:
            if block.kind == "lab":
                for lab_id in block.data.get("lab_ids", [block.data.get("lab_id")]):
                    if lab_id:
                        try:
                            from core.learning.interactive_lab import LABS

                            if lab_id not in LABS:
                                errors.append(f"{lesson.lesson_id}: unknown lab {lab_id}")
                        except ImportError:
                            pass
    all_concepts = set(CONCEPTS)
    missing_from_lessons = sorted(all_concepts - seen_concepts)
    if missing_from_lessons:
        errors.append("Concepts not covered by any lesson: " + ", ".join(missing_from_lessons))
    first_lesson = LESSONS[_LESSON_ORDER[0]]
    if first_lesson.prerequisite_concepts:
        errors.append("First lesson must not require prior streaming knowledge")
    for lesson in _LESSONS:
        for concept in lesson.concept_ids:
            for prereq in CONCEPTS[concept].prerequisites:
                earlier_lessons = [
                    candidate
                    for candidate in _LESSONS
                    if prereq in candidate.concept_ids
                    and _LESSON_ORDER.index(candidate.lesson_id) < _LESSON_ORDER.index(lesson.lesson_id)
                ]
                if not earlier_lessons and prereq not in lesson.concept_ids and prereq not in lesson.prerequisite_concepts:
                    errors.append(
                        f"{lesson.lesson_id}: prerequisite concept {prereq} for {concept} is not introduced earlier"
                    )
    from core.models.codes import CODE_REGISTRY

    for code_info in CODE_REGISTRY.values():
        if not lessons_for_code(code_info.code.value):
            errors.append(f"Diagnostic code {code_info.code.value} has no lesson route")
    if errors:
        raise ValueError("Invalid curriculum: " + "; ".join(errors))
    return []
