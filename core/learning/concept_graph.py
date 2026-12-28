from __future__ import annotations

from dataclasses import replace

from core.learning.lesson_models import Concept, GlossaryTerm
from core.models.codes import CODE_REGISTRY


def _g(term: str, expansion: str, definition: str, example: str = "") -> GlossaryTerm:
    return GlossaryTerm(term=term, expansion=expansion, definition=definition, example=example)


def _c(
    concept_id: str,
    title: str,
    plain_language: str,
    formal_definition: str,
    difficulty: str,
    prerequisites: tuple[str, ...] = (),
    glossary: tuple[GlossaryTerm, ...] = (),
    caveats: tuple[str, ...] = (),
) -> Concept:
    return Concept(
        concept_id=concept_id,
        title=title,
        plain_language=plain_language,
        formal_definition=formal_definition,
        difficulty=difficulty,
        prerequisites=prerequisites,
        glossary=glossary,
        caveats=caveats,
    )


_CONCEPTS: tuple[Concept, ...] = (
    _c(
        "foundations.bits_bytes",
        "Bits and bytes: how digital media is stored",
        (
            "A bit is the smallest digital unit: it is either 0 or 1. A byte is a group of 8 bits. "
            "Digital audio, video, and stream packets are all sequences of bits and bytes. A stream "
            "packet size such as 188 bytes means 188 groups of 8 bits."
        ),
        (
            "A bit is a binary digit; a byte is an octet of 8 bits. File sizes, bitrates, and packet "
            "sizes are counted in bits or bytes depending on the label (bit/s versus bytes)."
        ),
        "beginner",
        glossary=(
            _g("bit", "binary digit", "One binary digit: 0 or 1."),
            _g("byte", "8 bits", "A group of 8 bits; byte values are often written in hexadecimal."),
            _g("bitrate", "bits per second", "How many bits carry data each second; for example Mb/s means megabits per second."),
        ),
        caveats=("A megabyte (MB) and a megabit (Mb) differ by a factor of eight.",),
    ),
    _c(
        "foundations.sampling",
        "Sampling: turning a continuous signal into numbers",
        (
            "Real-world sound and images change continuously. A sampler takes measurements at regular "
            "intervals: audio is measured thousands of times per second and video is captured as a "
            "series of still images. More samples per second can describe finer detail, but also "
            "produce more data."
        ),
        (
            "Sampling discretizes a continuous signal in time (and usually amplitude or space). Audio "
            "sample rate is measured in hertz (Hz, samples per second); video pictures are sampled "
            "at a frame rate in frames per second (fps)."
        ),
        "beginner",
        prerequisites=("foundations.bits_bytes",),
        glossary=(
            _g("sample", "one discrete measurement", "One value captured at a point in time or space."),
            _g("Hertz (Hz)", "cycles/measurements per second", "One hertz is one occurrence per second; 48 kHz is 48,000 per second."),
            _g("frame", "one still picture or audio coding block", "A video frame is one picture; audio also groups samples into coding frames."),
        ),
    ),
    _c(
        "foundations.digital_media",
        "Digital media basics: from media to codecs and containers",
        (
            "A media stream is a flow of encoded audio and/or video. A codec (coder/decoder) "
            "compresses that content so it uses less data; a container is a file or transport format "
            "that carries one or more tracks, timing information, and metadata. A container is not "
            "the same thing as a codec: the container is the box, the codec is how the contents are packed."
        ),
        (
            "A digital media system represents signals with sampled/quantized data, encodes elementary "
            "streams with codecs, and multiplexes them into tracks within a container or transport "
            "format. Examples: H.264 video and AAC audio inside MPEG-TS or fragmented MP4."
        ),
        "beginner",
        prerequisites=("foundations.bits_bytes", "foundations.sampling"),
        glossary=(
            _g("codec", "coder/decoder", "A method that compresses media for storage/transmission and decompresses it for playback."),
            _g("container", "wrapper format", "A format that stores tracks, timing, and metadata; it does not itself define the codec compression."),
            _g("track", "one timed media or metadata sequence", "For example one video track and one audio track inside a container."),
            _g("elementary stream", "encoded media payload", "The compressed audio or video byte stream for one codec type."),
        ),
        caveats=(
            "A codec and container have separate compatibility concerns; a valid container can still hold unsupported codecs.",
        ),
    ),
    _c(
        "media.containers",
        "Containers and formats: how media is packaged",
        (
            "A container organizes compressed media into tracks and records how they fit together in "
            "time. Common examples are MP4, Matroska/WebM, and MPEG Transport Stream (MPEG-TS). "
            "Probing a capture tells the analyzer which container it is dealing with."
        ),
        (
            "A container format defines file/stream framing, track descriptions, timestamps, and "
            "multiplexing of elementary streams. Container-level errors and codec-level errors are distinct."
        ),
        "beginner",
        prerequisites=("foundations.digital_media",),
        glossary=(
            _g("MP4", "MPEG-4 Part 14", "A container format commonly used for downloaded and adaptive video."),
            _g("MPEG-TS", "Moving Picture Experts Group Transport Stream", "A packetized transport format used for broadcast and live streams."),
            _g("probe", "metadata inspection", "Reading container/track metadata without necessarily decoding every frame."),
        ),
    ),
    _c(
        "media.tracks",
        "Tracks: separate audio, video, and data streams",
        (
            "A single media presentation often contains multiple tracks: for example, one video track "
            "and one audio track. Each track has its own codec, timing, and measurements. A problem "
            "that only affects one track points toward different evidence than a problem that affects both."
        ),
        (
            "A track is a timed sequence of encoded samples/frames of a particular media kind and codec "
            "inside a container. Track identity should be preserved when correlating observations."
        ),
        "beginner",
        prerequisites=("media.containers",),
        glossary=(
            _g("audio track", "encoded audio sequence", "A timed audio stream inside a container."),
            _g("video track", "encoded video sequence", "A timed video stream inside a container."),
        ),
        caveats=("Track indexes from a probe are not the same as MPEG-TS Packet Identifiers (PIDs).",),
    ),
    _c(
        "audio.frames",
        "Audio basics: sample rate, channels, and frames",
        (
            "Audio is a sequence of samples. The sample rate says how many samples occur per second, "
            "and channels such as left and right are stored together. Compressed audio codecs group "
            "samples into frames so they can be decoded in blocks."
        ),
        (
            "An audio frame is a coded block of audio samples covering a codec-defined duration. "
            "Sample rate is expressed in hertz; channel count describes independent channels. Frame "
            "timestamps are related to but distinct from individual sample positions."
        ),
        "beginner",
        prerequisites=("media.tracks", "foundations.sampling"),
        glossary=(
            _g("sample rate", "samples per second (Hz)", "For example 48,000 samples per second is 48 kHz."),
            _g("channel", "independent audio signal", "Mono has one channel; stereo has two."),
            _g("audio frame", "coded block of samples", "The unit an audio codec produces and consumes."),
        ),
    ),
    _c(
        "audio.aac",
        "AAC audio: compressed audio frames",
        (
            "AAC (Advanced Audio Coding) is a common compressed audio codec. It stores audio in "
            "frames rather than raw samples and can use different bitrates and profiles. A player "
            "needs a compatible AAC decoder to turn those frames back into sound."
        ),
        (
            "Advanced Audio Coding (AAC) is an ISO/IEC 14496-3 audio codec family using transform "
            "coding and frame-based bitstreams. Decoder support, profile/level, and channel layout "
            "affect whether a given player can decode it."
        ),
        "beginner",
        prerequisites=("audio.frames",),
        glossary=(
            _g("AAC", "Advanced Audio Coding", "A compressed audio codec defined by MPEG standards."),
            _g("decoder", "decompressing component", "Software or hardware that turns encoded frames back into samples/sound."),
        ),
        caveats=("Not every AAC profile or transport packaging is supported by every decoder.",),
    ),
    _c(
        "audio.decoding",
        "Decoding audio: compressed frames to sound samples",
        (
            "Decoding turns compressed audio frames into uncompressed samples that can be played. "
            "A decoder error means the decoder rejected or could not correctly interpret some data. "
            "A decoder error is different from silence: silence can be valid audio content with near-zero signal."
        ),
        (
            "Audio decoding reconstructs pulse-code modulation (PCM) samples from an encoded audio "
            "bitstream. A decoder may report errors for unsupported profiles, corrupted frames, or "
            "missing reference data; decoded samples can still be silent when the source is silent."
        ),
        "intermediate",
        prerequisites=("audio.aac", "audio.frames"),
        glossary=(
            _g("PCM", "Pulse-Code Modulation", "Uncompressed digital audio samples."),
            _g("dBFS", "decibels relative to full scale", "A digital audio level scale where 0 dBFS is maximum and very negative values are near silence."),
        ),
        caveats=("Decoder error text can depend on the decoder implementation and does not by itself prove upstream corruption.",),
    ),
    _c(
        "video.frames",
        "Video basics: frames, frame rate, and keyframes",
        (
            "Video shows motion as a sequence of pictures called frames. Frame rate counts how many "
            "pictures are shown per second. Compressed video often stores some full pictures "
            "(keyframes) and other frames as changes from earlier or later pictures."
        ),
        (
            "A video frame is one coded picture with presentation timing. Frame rate is frames per "
            "second (fps). Keyframes (random-access pictures) can be decoded independently; dependent "
            "frames need reference pictures, so missing data can hide later frames until recovery."
        ),
        "beginner",
        prerequisites=("media.tracks", "foundations.sampling"),
        glossary=(
            _g("frame rate", "frames per second (fps)", "How many pictures are displayed per second."),
            _g("keyframe", "independent reference picture", "A frame that can be decoded without earlier frames."),
        ),
    ),
    _c(
        "video.codecs",
        "Video codecs: compressing moving pictures",
        (
            "A video codec compresses a sequence of pictures by removing spatial and temporal "
            "redundancy. H.264 (also called AVC, Advanced Video Coding) is common, but codecs differ "
            "in how they encode and decode. The decoder must support the codec and its parameters."
        ),
        (
            "A video codec defines the bitstream syntax and decoding process for coded pictures. "
            "H.264/AVC is specified by ISO/IEC 14496-10 (ITU-T H.264); profiles and levels constrain "
            "tools, resolution, and bitrate."
        ),
        "intermediate",
        prerequisites=("video.frames",),
        glossary=(
            _g("H.264", "ITU-T H.264 / ISO/IEC 14496-10", "A widely used video codec also known as AVC (Advanced Video Coding)."),
            _g("profile", "toolset constraint", "A defined subset of codec tools that a decoder must support."),
        ),
        caveats=("A container's codec name does not guarantee that a specific player supports every profile/level.",),
    ),
    _c(
        "video.decoding",
        "Decoding video and interpreting decoder errors",
        (
            "Decoding turns compressed video frames into pictures. Some frames depend on other "
            "frames, so damaged or missing data can cause temporary errors, blockiness, or dropped "
            "pictures. Decoder errors can also happen when a player does not support a codec feature "
            "even if the file is intact."
        ),
        (
            "Video decoding reconstructs pixel frames from coded pictures. Reported errors reflect "
            "decoder parsing/reconstruction failures and must be separated from container timestamp "
            "gaps, transport continuity gaps, and player capability limitations."
        ),
        "intermediate",
        prerequisites=("video.codecs", "video.frames"),
        glossary=(
            _g("decoder error", "reported decoding failure", "A message/log line from a decoder indicating malformed or unsupported data."),
            _g("reference frame", "picture needed for prediction", "A previously decoded frame used to reconstruct another frame."),
        ),
        caveats=("One decoder's error is a decoder-specific observation; compare independent decoders to isolate compatibility.",),
    ),
    _c(
        "streaming.architecture",
        "How streaming works from source to player",
        (
            "A live stream travels through stages: an encoder turns live media into compressed data; "
            "an origin or server publishes it; a delivery path carries it across the network; and a "
            "receiver/player buffers, decodes, and displays it. A fault at any stage can look similar "
            "at the player, so capture location matters."
        ),
        (
            "A streaming pipeline consists of capture/coding, packaging, origin/server, network "
            "delivery, and client buffering/decoding. Latency is the end-to-end delay; buffering "
            "absorbs timing variation. Observations at one capture point may localize symptoms but "
            "cannot always localize the origin."
        ),
        "beginner",
        prerequisites=("foundations.digital_media",),
        glossary=(
            _g("encoder", "compressor and packetizer", "Turns raw media into a compressed stream."),
            _g("origin", "publishing server", "The server that makes stream segments or packets available."),
            _g("receiver", "client/player side", "The device or software that receives, buffers, and decodes the stream."),
            _g("latency", "end-to-end delay", "Time from media capture/encoding to playback or receipt."),
        ),
    ),
    _c(
        "protocols.http",
        "HTTP: requesting files and stream resources",
        (
            "HTTP (Hypertext Transfer Protocol) is the request/response protocol used by the web. "
            "Video players often use HTTP to download playlists, manifests, and media segments. "
            "HTTP status codes such as 404 or 500 describe server responses; HTTP itself does not "
            "define video timing or codec behavior."
        ),
        (
            "HTTP is an application-layer request/response protocol (RFC 9110 family). Streaming "
            "systems use it as a transport for manifests and segments or for progressive files. "
            "HTTP failures are identified by status codes, timeouts, and incomplete transfers."
        ),
        "beginner",
        prerequisites=("streaming.architecture",),
        glossary=(
            _g("HTTP", "Hypertext Transfer Protocol", "Request/response protocol for web resources."),
            _g("status code", "three-digit HTTP response result", "For example 200 success, 404 not found, 500 server error."),
            _g("manifest", "index describing available media", "A playlist or XML document listing segments/tracks and timing."),
        ),
    ),
    _c(
        "protocols.packaging",
        "Packaging: manifests, segments, and byte ranges",
        (
            "Adaptive streaming does not send one endless file. It breaks media into smaller segments "
            "and provides a manifest (an index) that tells the player where segments are and what "
            "streams they contain. Packaging choices affect startup, seeking, and how faults appear."
        ),
        (
            "Packaging converts encoded media into delivery units (such as segments or packets) and "
            "describes them in a manifest. HLS (HTTP Live Streaming) uses playlists and segments; "
            "DASH (Dynamic Adaptive Streaming over HTTP) uses an XML manifest (MPD, Media "
            "Presentation Description) and segments."
        ),
        "beginner",
        prerequisites=("protocols.http", "media.containers"),
        glossary=(
            _g("segment", "bounded media file/chunk", "A short piece of the stream that can be fetched independently or sequentially."),
            _g("manifest", "playlist or description document", "Lists media segments/tracks and timing."),
            _g("byte range", "portion of a resource", "A request for a specific interval of bytes instead of the entire file."),
        ),
        caveats=("The manifest format and the media container format are separate layers.",),
    ),
    _c(
        "protocols.hls",
        "HLS: HTTP Live Streaming playlists",
        (
            "HLS (HTTP Live Streaming) delivers media as HTTP resources: a master playlist points to "
            "variant playlists, and each media playlist lists segments with their durations. A gap in "
            "segment sequence numbers, a missing segment, or a malformed playlist is a packaging-level "
            "observation, not proof of network packet loss."
        ),
        (
            "HTTP Live Streaming (HLS), specified in RFC 8216, uses M3U8 playlists and MPEG-TS or "
            "fragmented MP4 segments. Media sequence numbers and segment durations provide ordering "
            "and timing metadata; playlist/segment errors are detected at the packaging layer."
        ),
        "intermediate",
        prerequisites=("protocols.http", "protocols.packaging"),
        glossary=(
            _g("HLS", "HTTP Live Streaming", "A segmented HTTP streaming protocol using playlists."),
            _g("M3U8", "MPEG audio/video playlist format", "The playlist text format used by HLS."),
            _g("variant", "one encoding rendition", "For example a lower or higher bitrate version listed in a master playlist."),
        ),
        caveats=("Segment gaps can result from server retention, ad insertion, or playback range issues; packaging evidence alone does not identify the cause.",),
    ),
    _c(
        "protocols.dash",
        "DASH: XML manifests and segments",
        (
            "DASH (Dynamic Adaptive Streaming over HTTP) uses an XML manifest called an MPD (Media "
            "Presentation Description) to list periods, Adaptation Sets, Representations, and segment "
            "URLs or templates. A malformed or missing manifest prevents the player from locating media, "
            "which is different from corrupted media packets."
        ),
        (
            "Dynamic Adaptive Streaming over HTTP (DASH), specified by ISO/IEC 23009-1, describes "
            "media presentations with XML MPD documents and segments over HTTP. Timing attributes and "
            "segment templates define how the player requests the timeline."
        ),
        "intermediate",
        prerequisites=("protocols.http", "protocols.packaging"),
        glossary=(
            _g("DASH", "Dynamic Adaptive Streaming over HTTP", "A segmented HTTP streaming standard with XML manifests."),
            _g("MPD", "Media Presentation Description", "The XML manifest document in DASH."),
            _g("Representation", "encoded version of content", "One encoding choice (resolution/bitrate) within an Adaptation Set."),
        ),
    ),
    _c(
        "protocols.rtsp_rtp",
        "RTSP and RTP: session control and real-time packets",
        (
            "RTSP (Real-Time Streaming Protocol) sets up and controls a media session, while RTP "
            "(Real-time Transport Protocol) carries the actual audio/video packets. RTP packets have "
            "sequence numbers and timestamps, so missing sequence numbers can reveal lost packets "
            "after accounting for capture and transport behavior."
        ),
        (
            "RTSP (RFC 7826) controls playback sessions; RTP (RFC 3550) carries real-time media with "
            "sequence numbers, timestamps, and synchronization source identifiers. RTP over UDP does "
            "not recover lost packets by itself; loss visibility depends on sequence gaps."
        ),
        "intermediate",
        prerequisites=("streaming.architecture",),
        glossary=(
            _g("RTSP", "Real-Time Streaming Protocol", "Protocol for establishing and controlling streaming sessions."),
            _g("RTP", "Real-time Transport Protocol", "Packet format for real-time audio/video with sequence numbers and timestamps."),
            _g("SSRC", "Synchronization Source identifier", "An RTP identifier for one media source within a session."),
        ),
        caveats=("Sequence gaps can also be caused by capture drops or packet reordering; verify capture statistics.",),
    ),
    _c(
        "protocols.rtmp_srt",
        "RTMP and SRT: contribution and low-latency delivery",
        (
            "RTMP (Real-Time Messaging Protocol) and SRT (Secure Reliable Transport) are used to send "
            "media from encoders to servers or between sites. They have different reliability "
            "mechanisms; a protocol that retransmits can hide packet loss from the viewer while adding delay."
        ),
        (
            "RTMP is a TCP-based command/media protocol historically used for live contribution and "
            "delivery. SRT is a UDP-based transport protocol with selectable ARQ (Automatic Repeat "
            "Request) retransmission and encryption; its observed behavior depends on latency and "
            "loss configuration."
        ),
        "intermediate",
        prerequisites=("streaming.architecture",),
        glossary=(
            _g("RTMP", "Real-Time Messaging Protocol", "TCP-based protocol used for live streaming contribution/delivery."),
            _g("SRT", "Secure Reliable Transport", "UDP-based transport with optional retransmission and encryption."),
            _g("ARQ", "Automatic Repeat Request", "Retransmitting missing data after feedback; trades latency for reliability."),
        ),
    ),
    _c(
        "mpegts.packets",
        "MPEG-TS packets: fixed 188-byte units",
        (
            "MPEG-TS (Moving Picture Experts Group Transport Stream) carries data in fixed packets "
            "of 188 bytes. Each packet starts with a sync byte (0x47), then a small header saying "
            "which stream (PID) and packet type it is, followed by payload or adaptation data. Fixed "
            "packet boundaries let a receiver resynchronize when bytes are damaged or missing."
        ),
        (
            "An MPEG-TS packet is 188 bytes: a 4-byte header (sync byte 0x47, transport error "
            "indicator, payload unit start indicator, PID, scrambling, adaptation field control, "
            "continuity counter) plus a 184-byte adaptation field and/or payload. Defined by "
            "ISO/IEC 13818-1."
        ),
        "intermediate",
        prerequisites=("media.containers", "protocols.packaging"),
        glossary=(
            _g("MPEG-TS", "Moving Picture Experts Group Transport Stream", "A packetized transport format with fixed 188-byte packets."),
            _g("sync byte", "0x47 marker", "The first byte of every standard MPEG-TS packet that marks packet alignment."),
            _g("hexadecimal", "base-16 notation", "A compact way to show byte values; 0x47 means hexadecimal 47, decimal 71."),
        ),
        caveats=("Some variants use 192-byte packets or extra framing; the analyzer's packet checks target standard 188-byte MPEG-TS packets.",),
    ),
    _c(
        "mpegts.sync",
        "MPEG-TS synchronization and resynchronization",
        (
            "Every standard MPEG-TS packet starts with byte 0x47. If the analyzer expects a packet "
            "boundary and does not see 0x47, it has lost alignment. It searches forward to the next "
            "plausible 0x47 and records how many bytes were skipped. A single missing byte can make "
            "several following checks unreliable until alignment returns."
        ),
        (
            "MPEG-TS synchronization establishes packet boundaries using the 0x47 sync byte. Loss of "
            "sync is recorded as a sync-loss observation with byte offsets; the parser resynchronizes "
            "rather than treating skipped bytes as valid packets."
        ),
        "intermediate",
        prerequisites=("mpegts.packets",),
        glossary=(
            _g("sync loss", "packet alignment failure", "The expected sync byte was not found at the expected packet boundary."),
            _g("resynchronization", "searching for the next packet boundary", "Advancing through bytes until a plausible sync byte/pattern is found."),
        ),
        caveats=("Sync loss shows that packet framing broke in the capture; it does not by itself tell whether the cause was network, capture, or storage.",),
    ),
    _c(
        "mpegts.pid",
        "PIDs: labels for MPEG-TS substreams",
        (
            "A PID (Packet Identifier) is a 13-bit number in each MPEG-TS packet header that says "
            "which substream the packet belongs to. For example, PID 0 carries the program guide "
            "table (PAT), and other PIDs carry video, audio, or tables. A PID is a packet label, "
            "not the same as the audio/video track index reported by a probe."
        ),
        (
            "The Packet Identifier (PID) is a 13-bit field (0x0000-0x1FFF) in the MPEG-TS header. "
            "PID 0x0000 carries the Program Association Table (PAT), PID 0x1FFF is null padding, and "
            "program-specific PIDs are mapped by PAT/PMT tables."
        ),
        "intermediate",
        prerequisites=("mpegts.packets",),
        glossary=(
            _g("PID", "Packet Identifier", "A 13-bit label identifying a substream in an MPEG-TS multiplex."),
            _g("null packet", "PID 0x1FFF padding", "Padding packets that carry no media payload."),
        ),
        caveats=("A probe's stream/track index and an MPEG-TS PID are different identity spaces.",),
    ),
    _c(
        "mpegts.psi",
        "PAT and PMT: the transport stream's directory",
        (
            "To find the streams in an MPEG-TS multiplex, a receiver reads tables called PSI "
            "(Program Specific Information). The PAT (Program Association Table) on PID 0 lists "
            "programs and where their PMTs are; each PMT (Program Map Table) lists the PIDs and "
            "stream types (for example H.264 video or AAC audio) for that program. If these tables "
            "are missing or damaged, receivers may not know which PIDs to decode."
        ),
        (
            "Program Specific Information (PSI) in MPEG-TS includes the Program Association Table "
            "(PAT, PID 0, table_id 0x00) mapping program numbers to PMT PIDs, and Program Map Tables "
            "(PMT, table_id 0x02) describing PCR PID and elementary stream PIDs/stream types. "
            "Sections are protected by CRC-32."
        ),
        "intermediate",
        prerequisites=("mpegts.packets", "mpegts.pid"),
        glossary=(
            _g("PSI", "Program Specific Information", "MPEG-TS tables that describe programs and elementary streams."),
            _g("PAT", "Program Association Table", "The table on PID 0 that points to each program's PMT."),
            _g("PMT", "Program Map Table", "The table describing PIDs and stream types for one program."),
            _g("CRC-32", "32-bit cyclic redundancy check", "A checksum used to detect damaged PSI table sections."),
        ),
    ),
    _c(
        "mpegts.pes",
        "PES: carrying elementary streams inside packets",
        (
            "Inside MPEG-TS packet payloads, PES (Packetized Elementary Stream) headers mark the "
            "start of an audio or video access unit and carry options such as PTS and DTS timestamps. "
            "A PES header appears when the payload unit start indicator marks a new unit. Damaged "
            "or unexpected bytes there can prevent decoding that unit."
        ),
        (
            "A Packetized Elementary Stream (PES) packet carries one elementary stream's data with a "
            "header including stream_id, optional PTS/DTS (33-bit, 90 kHz), and packet length. PES "
            "headers start on packets whose payload_unit_start_indicator is set."
        ),
        "intermediate",
        prerequisites=("mpegts.psi", "media.tracks"),
        glossary=(
            _g("PES", "Packetized Elementary Stream", "A packet format that wraps an elementary stream with header/timing metadata."),
            _g("PUSI", "payload unit start indicator", "A header bit set when a new PES/section starts in this packet."),
            _g("access unit", "one coded media unit", "For example one coded audio frame or video picture."),
        ),
    ),
    _c(
        "mpegts.continuity",
        "Continuity counters: detecting missing or repeated packets",
        (
            "MPEG-TS packets for a PID carry a 4-bit continuity counter that normally increments by "
            "one for each packet with payload. If the receiver sees a jump, some packets may be "
            "missing; repeating the same value can be an allowed duplicate or a suspicious repeat. "
            "Continuity counters only describe numbering on that PID, not timestamp timing."
        ),
        (
            "The 4-bit continuity counter increments modulo 16 for packets with payload; adaptation-"
            "only packets do not advance it. A counter gap indicates missing payload packets; a "
            "repeated counter with identical payload can be a legal duplicate, while repeated "
            "counters with different payload or multiple repeats are suspicious. Transport error "
            "and discontinuity indicators reset expectations."
        ),
        "intermediate",
        prerequisites=("mpegts.packets", "mpegts.pid"),
        glossary=(
            _g("continuity counter", "4-bit packet sequence number", "A modulo-16 counter in the MPEG-TS header for each PID."),
            _g("TEI", "transport error indicator", "A header bit marking a packet that a transport component considered errored."),
            _g("discontinuity indicator", "adaptation-field flag", "An explicit flag saying timing/continuity intentionally changes here."),
        ),
        caveats=(
            "Counter gaps can result from packet loss, capture drops, or missing packets before the capture point; check capture-drop statistics and a second capture.",
            "A discontinuity indicator means do not interpret the jump as packet loss by itself.",
        ),
    ),
    _c(
        "timestamps.pts",
        "PTS: when content should be presented",
        (
            "PTS (Presentation Timestamp) says when a piece of audio or video should be shown or "
            "played. MPEG-TS PTS values are 33-bit numbers counted in 90 kHz ticks (90,000 ticks per "
            "second). Comparing successive PTS values shows the presentation timeline: an unexpected "
            "jump or backward move on one stream is a timing observation, separate from missing packets."
        ),
        (
            "The Presentation Timestamp (PTS) is a 33-bit field in MPEG-TS/PES counted at a 90 kHz "
            "clock, wrapping after 2^33 ticks. It orders/marks presentation time for audio/video; "
            "gaps, backward movement, and wraparound are interpreted relative to configured tolerances."
        ),
        "intermediate",
        prerequisites=("mpegts.pes", "mpegts.packets"),
        glossary=(
            _g("PTS", "Presentation Timestamp", "A 33-bit, 90 kHz timestamp saying when media should be presented."),
            _g("time base / tick", "timestamp unit", "A counter unit; here 90,000 ticks equal one second."),
        ),
        caveats=("Timestamp-gap thresholds are configurable heuristics; legitimate content/rendering timing can exceed a small threshold.",),
    ),
    _c(
        "timestamps.dts",
        "DTS: when a frame must be decoded",
        (
            "DTS (Decoding Timestamp) says when a compressed frame must be decoded, which can be "
            "earlier than its PTS because some video frames depend on later frames in presentation "
            "order. Usually DTS is less than or equal to PTS for a frame; a DTS significantly after "
            "its PTS can indicate timestamp inconsistency."
        ),
        (
            "The Decoding Timestamp (DTS) is a 33-bit, 90 kHz timestamp specifying decode timing. "
            "For reordered video, DTS can precede PTS; B-frames require this. The analyzer compares "
            "PTS and DTS in modular 33-bit space with a tolerance."
        ),
        "intermediate",
        prerequisites=("timestamps.pts",),
        glossary=(
            _g("DTS", "Decoding Timestamp", "A 33-bit timestamp saying when a frame must be decoded."),
            _g("B-frame", "bi-directional predicted picture", "A frame that may be decoded before it is presented."),
        ),
    ),
    _c(
        "timestamps.pcr",
        "PCR: the transport stream's program clock",
        (
            "PCR (Program Clock Reference) is a clock sample carried in MPEG-TS adaptation fields, "
            "used by receivers to synchronize their local clock with the program clock. It has a "
            "27 MHz resolution (27,000,000 ticks per second) and is sent periodically. A large gap "
            "or backward PCR can make clock recovery unstable."
        ),
        (
            "The Program Clock Reference (PCR) is a 42-bit value (33-bit base at 90 kHz plus a "
            "9-bit extension at 27 MHz) carried on a PCR PID. Receivers use it to reconstruct the "
            "program clock; analyzer thresholds flag gaps/backward moves."
        ),
        "intermediate",
        prerequisites=("mpegts.packets", "mpegts.pid"),
        glossary=(
            _g("PCR", "Program Clock Reference", "A clock sample in MPEG-TS used to synchronize the receiver clock."),
            _g("27 MHz", "27 million cycles per second", "The MPEG-TS system clock resolution used by PCR."),
        ),
        caveats=("PCR spacing depends on the stream/mux configuration; a threshold is a diagnostic heuristic, not a universal conformance value.",),
    ),
    _c(
        "timestamps.sync",
        "A/V synchronization: do audio and video line up?",
        (
            "Audio and video should point to the same moment in the presentation timeline. If the "
            "latest audio PTS and latest video PTS differ by more than the tolerance, the analyzer "
            "records an audio/video offset observation. That can reflect muxing/preview delay, "
            "timestamp errors, or missing earlier data; it is not automatically a playback fault."
        ),
        (
            "Audio/video timestamp synchronization compares PTS timelines on audio and video streams "
            "after mapping PIDs to media kinds. A persistent offset beyond tolerance indicates "
            "presentation timeline divergence; separate from transport continuity and frame gaps."
        ),
        "intermediate",
        prerequisites=("timestamps.pts", "timestamps.dts", "timestamps.pcr"),
        glossary=(
            _g("A/V sync", "audio/video synchronization", "Making sound and pictures correspond to the same presentation time."),
            _g("offset", "difference between timelines", "Audio PTS minus video PTS at compared samples."),
            _g("muxing", "multiplexing tracks together", "Combining audio/video into one container/stream with timing."),
        ),
        caveats=("Startup mux delay or sparse samples can produce an offset observation; compare other capture points and the source to interpret it.",),
    ),
    _c(
        "timestamps.wraparound",
        "Timestamp wraparound: when fixed-width clocks roll over",
        (
            "PTS, DTS, and PCR are stored in a fixed number of bits, so after enough time the number "
            "reaches its maximum and wraps back to zero. A wrap is normal when the media clock crosses "
            "the boundary; it is not a backwards jump or packet loss. The analyzer recognizes the "
            "large negative difference that matches a wrap and records it as informational."
        ),
        (
            "PTS/DTS use 33 bits (modulus 2^33 at 90 kHz, about 26.5 hours); PCR uses a 42-bit value "
            "(33-bit base plus 9-bit extension at 27 MHz, modulus 2^33 * 300). Unwrappers detect "
            "transitions exceeding half the modulus as wraparound."
        ),
        "intermediate",
        prerequisites=("timestamps.pts",),
        glossary=(
            _g("wraparound", "modular rollover", "A fixed-width counter returning to zero after its maximum value."),
            _g("modulus", "wrap period", "The number of ticks before a counter repeats; 2^33 for PTS."),
        ),
    ),
    _c(
        "timestamps.discontinuity",
        "Timestamp discontinuities: intentional timeline changes",
        (
            "Sometimes a stream intentionally changes its timeline: for example at a splice, program "
            "change, or reset after an encoder restart. MPEG-TS can signal this with the adaptation "
            "field discontinuity indicator. A timestamp jump near such a flag should not be treated "
            "as packet loss without more evidence; the flag and the jump are separate observations."
        ),
        (
            "A timestamp discontinuity is an explicit or implicit break in a media timeline. In "
            "MPEG-TS, adaptation_field discontinuity_indicator signals one; PTS/PCR backward moves or "
            "large jumps may be implicit candidates. Discontinuity observations are kept separate "
            "from loss clusters so competing explanations remain visible."
        ),
        "advanced",
        prerequisites=("timestamps.pts", "mpegts.continuity"),
        glossary=(
            _g("discontinuity", "timeline break", "A change in timestamp continuity that is not ordinary progression."),
            _g("splice", "content transition", "Joining/inserting content, often with a timeline discontinuity."),
        ),
        caveats=("A discontinuity flag can coexist with genuine packet loss; neither observation automatically cancels the other.",),
    ),
    _c(
        "audio.gaps",
        "Audio gaps: missing time in decoded audio",
        (
            "An audio gap is a longer-than-expected interval between decoded audio frame timestamps. "
            "It means the timeline has a hole, which can cause a click, silence, or playback jump. "
            "That differs from decoded silence with continuous samples: silence can be valid content, "
            "while a gap means audio data/time is missing."
        ),
        (
            "An audio frame timestamp gap is the difference between successive decoded audio frame "
            "presentation timestamps exceeding a threshold. It is a timeline observation about "
            "decoded audio, not a measure of sample loudness."
        ),
        "intermediate",
        prerequisites=("audio.frames", "timestamps.pts"),
        glossary=(
            _g("audio gap", "missing audio timeline interval", "A jump between consecutive audio frame timestamps."),
            _g("threshold", "configurable cutoff", "The value above which an observation is recorded."),
        ),
        caveats=("Sparse or variable frame durations and container edit lists can produce gaps; correlate with transport/timestamp evidence.",),
    ),
    _c(
        "audio.silence",
        "Audio silence: quiet samples versus missing data",
        (
            "Decoded audio can be silent because the content is quiet (for example a pause) or because "
            "data was lost and filled with zeros. The analyzer measures decoded PCM (Pulse-Code "
            "Modulation) level in decibels relative to full scale (dBFS) over a window. Very low level "
            "for long enough is an audio-silence observation; by itself it cannot tell intentional "
            "silence from a decoder filling missing data."
        ),
        (
            "Decoded audio silence is detected by measuring RMS (root mean square) level of PCM audio "
            "in dBFS over windows below a threshold for a minimum duration. It is a level observation, "
            "separate from frame-timestamp gaps and decoder error reports."
        ),
        "intermediate",
        prerequisites=("audio.decoding",),
        glossary=(
            _g("silence", "near-zero decoded audio level", "Low measured PCM signal, not automatically missing data."),
            _g("RMS", "root mean square", "A way to summarize signal magnitude over a window."),
            _g("dBFS", "decibels relative to full scale", "A digital audio level scale; -60 dBFS is much quieter than 0 dBFS."),
        ),
        caveats=("Very negative dBFS values can be normal digital silence; verify with content and correlated decoder/timestamp evidence.",),
    ),
    _c(
        "network.throughput",
        "Throughput: how much data arrives per second",
        (
            "Throughput is the amount of data delivered per second, measured in bits or bytes per "
            "second. A stream needs enough throughput to arrive on time, but high average throughput "
            "can still contain stalls or bursts. Low measured throughput can reflect a bottleneck, "
            "a slow server, a short capture window, or a low-bitrate stream."
        ),
        (
            "Network throughput is delivered data volume per unit time (bit/s or byte/s). It is "
            "measured from acquisition byte counts and timestamps, distinct from latency (delay) and "
            "jitter (variation in delay)."
        ),
        "beginner",
        prerequisites=("streaming.architecture",),
        glossary=(
            _g("throughput", "delivered data per second", "How many bits/bytes arrive per second."),
            _g("jitter", "delay variation", "How much packet timing varies over time."),
            _g("latency", "delay", "Time for data to travel from sender to receiver."),
        ),
        caveats=("A short capture or low-bitrate source can show low throughput without a delivery fault.",),
    ),
    _c(
        "network.latency",
        "Latency and timeouts: waiting for data",
        (
            "Latency is the delay before data arrives or a request completes. High latency can delay "
            "startup and interact badly with small buffers. A timeout is an observation that a "
            "configured wait limit was exceeded; it reports the wait result, not which network "
            "component was slow."
        ),
        (
            "Latency is elapsed delay between a request/transmission and its response/receipt. "
            "Timeouts are configured deadlines exceeded; they are observations about the observation "
            "method and can result from network, server, or local scheduling delays."
        ),
        "beginner",
        prerequisites=("streaming.architecture",),
        glossary=(
            _g("latency", "delay", "Time between sending/requesting and receiving/responding."),
            _g("timeout", "deadline exceeded", "An operation did not finish within its allowed time."),
            _g("stall", "no data progress", "No new bytes arrive for longer than a threshold."),
        ),
    ),
    _c(
        "network.packet_loss",
        "Packet loss and retransmission",
        (
            "Packet loss means data units did not arrive. On the Internet this can happen from "
            "congestion, wireless interference, or overloaded equipment. Some protocols retransmit "
            "lost data, which can recover content but add delay. In MPEG-TS, a continuity-counter "
            "gap can be a clue to loss, but capture drops or upstream gaps can create the same clue."
        ),
        (
            "Packet loss is the failure of one or more transmitted packets to reach a receiver. "
            "Retransmission recovers loss at a latency cost. Higher-layer observations (such as "
            "MPEG-TS continuity gaps) can be consistent with loss but are not proof of network origin."
        ),
        "beginner",
        prerequisites=("streaming.architecture",),
        glossary=(
            _g("packet loss", "missing transmitted data units", "Packets sent but not received."),
            _g("retransmission", "sending lost data again", "Recovering missing packets by sending them again, adding delay."),
            _g("congestion", "network overload", "Too much traffic for a link/queue to handle smoothly."),
        ),
        caveats=("Only packet-preserving captures and capture drop statistics can narrow whether a gap occurred in the network or during capture.",),
    ),
    _c(
        "buffering.playback",
        "Playback buffering: saving up data before playing",
        (
            "A player cannot play what has not arrived yet, so it keeps a buffer (a waiting area) of "
            "media data. A larger buffer absorbs more network variation but adds start delay. "
            "Buffer behavior depends on both arrival rate and consumption rate; observing only one "
            "capture may not reveal the player's internal buffer size."
        ),
        (
            "A playback buffer is a bounded producer/consumer queue. Fill level changes by arrival "
            "rate minus consumption rate; underrun occurs when fill reaches zero before data is "
            "available. Buffer size/latency tradeoffs are implementation-specific."
        ),
        "intermediate",
        prerequisites=("streaming.architecture", "audio.decoding", "video.decoding"),
        glossary=(
            _g("buffer", "temporary waiting store", "Data queued before playback."),
            _g("producer/consumer", "arriving data versus played data", "Arrival adds to the buffer; playback consumes from it."),
            _g("underrun", "buffer emptied before playback can continue", "The player has no data ready when it needs more."),
        ),
        caveats=("The analyzer measures delivered data and media timing; it cannot directly observe a remote player's internal buffer unless that telemetry is supplied.",),
    ),
    _c(
        "buffering.underrun",
        "Buffer underrun: arriving too slowly for playback",
        (
            "A buffer underrun happens when playback consumes data faster than new data arrives, "
            "emptying the buffer and causing a pause or glitch. It is a relationship between delivery "
            "rate and consumption rate, not just a low average bitrate. A stream can have high average "
            "throughput and still underrun if arrivals are bursty and stall for too long."
        ),
        (
            "A buffer underrun is a producer/consumer condition where queue fill reaches zero during "
            "playback. The analyzer flags underrun risk from intermittent delivery rate below stream "
            "consumption; this is risk inference, not a direct observation of a player's queue."
        ),
        "intermediate",
        prerequisites=("buffering.playback", "network.throughput"),
        glossary=(
            _g("buffer underrun", "queue empty during playback", "Playback needs data but none is buffered yet."),
            _g("consumption rate", "media bitrate needed for playback", "How fast playback uses encoded media data."),
        ),
        caveats=("Risk estimates depend on configured bitrate/window assumptions; confirm with player logs or buffer telemetry.",),
    ),
    _c(
        "buffering.rate",
        "Bitrate and delivery-rate changes",
        (
            "Stream bitrate is how much encoded data represents each second of media, while delivery "
            "rate is how much data arrives over time. Adaptive or variable-bitrate streams change "
            "their encoded bitrate legitimately; a sudden change can also follow a resolution/scene "
            "change or encoder adjustment. Delivery-rate changes can be due to network variation."
        ),
        (
            "A bitrate change is a difference in measured encoded data per media-time window. "
            "Delivery rate is measured against arrival time. Changes should be interpreted with "
            "content, adaptive streaming policy, and window size; not every change is a fault."
        ),
        "intermediate",
        prerequisites=("buffering.underrun", "network.throughput"),
        glossary=(
            _g("bitrate", "bits per second", "Encoded data rate; variable bitrate changes with content."),
            _g("window", "measurement interval", "The time span over which a rate is averaged."),
            _g("VBR", "Variable Bit Rate", "Encoding mode where bitrate changes with content complexity."),
        ),
        caveats=("Window averaging, partial windows, and variable-bitrate content can create rate-change observations without faults.",),
    ),
    _c(
        "diagnosis.evidence",
        "Evidence: facts, measurements, and interpretation",
        (
            "A diagnosis separates what was measured from what was inferred. An observation is a "
            "recorded fact about the capture (for example a timestamp gap at a specific packet). A "
            "hypothesis is an explanation that cites observations and may be wrong. Keeping these "
            "separate lets you see exactly why a conclusion was reached."
        ),
        (
            "Evidence consists of observation records with detector identity, parameters, time/offset "
            "locations, and values. Findings are hypotheses referencing evidence IDs, confidence, "
            "missing evidence, and next tests. Derived calculations must be reproducible from recorded observations."
        ),
        "beginner",
        prerequisites=("foundations.digital_media",),
        glossary=(
            _g("observation", "measured fact record", "Something the analyzer directly measured/parsed from the capture."),
            _g("hypothesis", "evidence-backed explanation", "An interpretation that could be wrong and must cite observations."),
            _g("confidence", "0 to 1 heuristic strength", "A product confidence estimate, not a formal probability unless calibrated."),
        ),
    ),
    _c(
        "diagnosis.uncertainty",
        "Uncertainty: what the evidence cannot prove",
        (
            "Every measurement has limits. A single receiver capture cannot prove whether a fault "
            "started at the source or on the path; a missing check is unknown, not clean; a tolerance "
            "can flag unusual but legitimate behavior. Honest diagnosis states missing evidence and "
            "the next test that would reduce uncertainty."
        ),
        (
            "Uncertainty covers measurement coverage, missing checks, ambiguous causality, heuristic "
            "thresholds, and fault-domain ambiguity. Scores are provisional when coverage is low; "
            "absence of a defect observation is not proof of absence."
        ),
        "intermediate",
        prerequisites=("diagnosis.evidence",),
        glossary=(
            _g("coverage", "fraction of expected checks completed", "How much of the planned analysis was actually performed."),
            _g("provisional", "tentative due to gaps", "A score/result that may change with more evidence."),
            _g("fault domain", "where a fault is likely located", "Source/upstream, between capture points, decoder/player, or inconclusive."),
        ),
    ),
    _c(
        "diagnosis.correlation",
        "Correlation: grouping observations without hiding contradictions",
        (
            "Several observations often describe one episode: for example a timestamp jump near a "
            "transport gap on the same PID. Correlation groups related observations so they can be "
            "interpreted together, while keeping each raw observation visible. Correlation does not "
            "prove one event caused another, and contradictory evidence must remain visible."
        ),
        (
            "Event correlation groups observations by shared scope (track/PID), overlapping time "
            "window, and relevant families. Groups keep raw event IDs and do not replace observations "
            "or assert causation; competing explanations can reference overlapping/contradicting groups."
        ),
        "advanced",
        prerequisites=("diagnosis.evidence", "timestamps.pts", "mpegts.continuity"),
        glossary=(
            _g("correlation", "finding related observations", "Grouping observations that share identity and time evidence."),
            _g("scope", "identity a measurement describes", "Track, PID, or transport identity that observations share."),
        ),
        caveats=("Correlation is not causation; coincident observations can have a common cause or be unrelated.",),
    ),
    _c(
        "diagnosis.comparison",
        "Comparative diagnosis: comparing capture points",
        (
            "To find where a problem started, capture the same stream at two points (for example at "
            "the source/encoder and at a receiver). First align the captures in time using identical "
            "packet payloads or timestamp patterns, then compare which observations appear on each "
            "side. Without reliable alignment, a comparison should be inconclusive."
        ),
        (
            "Comparative fault isolation aligns two or more captures using unique payload fingerprints "
            "or timestamp anchors, then compares defect families. A defect present only at a receiver "
            "while a trustworthy source reference is clean points between capture points; absent "
            "clean reference alignment, the result remains inconclusive."
        ),
        "advanced",
        prerequisites=("diagnosis.evidence", "streaming.architecture"),
        glossary=(
            _g("alignment", "matching timelines across captures", "Finding packet/time correspondence between two captures."),
            _g("source reference", "capture near origin", "A capture taken before the path under investigation."),
            _g("receiver capture", "capture at player/edge", "A capture taken after delivery path."),
            _g("remux", "repackaging without re-encoding", "Changing container/packet layout, which can break packet identity."),
        ),
        caveats=("Identity is not assumed after remuxing/transcoding; packet alignment requires preserved packet structure.",),
    ),
    _c(
        "diagnosis.fault_isolation",
        "Fault isolation: source, path, or decoder?",
        (
            "A symptom at a player can come from the source/encoder, the delivery path, or the "
            "decoder/player. Fault isolation uses evidence from multiple capture points and multiple "
            "decoders to narrow possibilities. From one receiver capture alone, the honest result "
            "often remains \"cannot say\" with a suggested next capture or test."
        ),
        (
            "Fault isolation maps evidence patterns to fault domains: source/upstream, between "
            "capture points, decoder/player, or inconclusive. Conclusions require trustworthy "
            "references and alignment; decoder localization requires a clean input baseline and a "
            "successful/failing decoder comparison."
        ),
        "advanced",
        prerequisites=("diagnosis.correlation", "diagnosis.comparison", "diagnosis.uncertainty"),
        glossary=(
            _g("fault domain", "likely fault location class", "Source/upstream, delivery path, decoder/player, or inconclusive."),
            _g("trustworthy capture", "capture usable as reference", "A capture with verified artifact hash and no reported capture drops."),
            _g("competing hypothesis", "alternative explanation", "Another explanation consistent with available evidence."),
        ),
        caveats=("A clean source reference plus receiver defect localizes between points only if alignment and capture integrity are adequate.",),
    ),
)


_RELATED_CODES: dict[str, set[str]] = {}
for code_info in CODE_REGISTRY.values():
    for concept_id in code_info.related_concepts:
        _RELATED_CODES.setdefault(concept_id, set()).add(code_info.code.value)

CONCEPTS: dict[str, Concept] = {}
for _concept in _CONCEPTS:
    CONCEPTS[_concept.concept_id] = replace(
        _concept,
        related_codes=tuple(sorted(_RELATED_CODES.get(_concept.concept_id, set()))),
    )


def get_concept(concept_id: str) -> Concept:
    try:
        return CONCEPTS[concept_id]
    except KeyError:
        raise KeyError(f"Unknown learning concept: {concept_id}") from None


def concepts_for_code(code: str) -> list[Concept]:
    from core.models.codes import code_info

    info = code_info(code)
    return [get_concept(concept_id) for concept_id in info.related_concepts]


def related_codes_for_concept(concept_id: str) -> list[str]:
    return list(get_concept(concept_id).related_codes)


def missing_prerequisites(concept_ids: tuple[str, ...] | list[str]) -> list[str]:
    missing: list[str] = []
    for concept_id in concept_ids:
        for prereq in get_concept(concept_id).prerequisites:
            if prereq not in concept_ids and prereq not in missing:
                missing.append(prereq)
    return missing


def topological_order() -> list[str]:
    visited: set[str] = set()
    active: set[str] = set()
    ordered: list[str] = []

    def visit(concept_id: str) -> None:
        if concept_id in visited:
            return
        if concept_id in active:
            raise ValueError(f"Concept prerequisite cycle involving {concept_id}")
        if concept_id not in CONCEPTS:
            raise KeyError(f"Unknown prerequisite concept: {concept_id}")
        active.add(concept_id)
        for prereq in CONCEPTS[concept_id].prerequisites:
            visit(prereq)
        active.remove(concept_id)
        visited.add(concept_id)
        ordered.append(concept_id)

    for concept_id in sorted(CONCEPTS):
        visit(concept_id)
    return ordered


def validate_concept_graph() -> list[str]:
    """Validate prerequisites, code routes, and graph cycles; return warnings."""
    errors: list[str] = []
    for concept in CONCEPTS.values():
        for prereq in concept.prerequisites:
            if prereq not in CONCEPTS:
                errors.append(f"{concept.concept_id}: unknown prerequisite {prereq}")
            elif concept.difficulty == "beginner" and CONCEPTS[prereq].difficulty == "advanced":
                errors.append(f"{concept.concept_id}: beginner concept requires an advanced prerequisite")
    try:
        topological_order()
    except (KeyError, ValueError) as exc:
        errors.append(str(exc))
    for code_info in CODE_REGISTRY.values():
        if not code_info.related_concepts:
            errors.append(f"Diagnostic code {code_info.code.value} has no related concept")
        for concept_id in code_info.related_concepts:
            if concept_id not in CONCEPTS:
                errors.append(f"Diagnostic code {code_info.code.value} references missing concept {concept_id}")
    if errors:
        raise ValueError("Invalid concept graph: " + "; ".join(errors))
    return []


def all_concepts() -> list[Concept]:
    return [CONCEPTS[concept_id] for concept_id in topological_order()]
