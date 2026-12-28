from __future__ import annotations

import pytest

from core.analyzers.dash import DASHManifestError, parse_dash_manifest
from core.analyzers.hls import HLSPlaylistError, detect_segment_sequence_gaps, parse_hls_playlist
from core.detection import describe_codec, detect_container, detect_protocol
from tests.fixtures.ts_builder import build_basic_ts


def test_detect_protocol_by_scheme_extension_and_magic():
    assert detect_protocol("example.ts").name == "file"
    assert detect_protocol("file:///tmp/example.ts").name == "file"
    assert detect_protocol("https://example.com/live.m3u8").name == "hls"
    assert detect_protocol("https://example.com/manifest.mpd").name == "dash"
    assert detect_protocol("rtsp://example.com/live").name == "rtsp"
    assert detect_protocol("rtmp://example.com/app/stream").name == "rtmp"
    assert detect_protocol("srt://example.com:9000").name == "srt"
    assert detect_protocol("rtp://example.com:5000").name == "rtp"
    assert detect_protocol("https://example.com/live", first_bytes=build_basic_ts()).name == "mpegts_http"
    assert detect_protocol("https://example.com/live", first_bytes=b"#EXTM3U\n").name == "hls"
    with pytest.raises(ValueError):
        detect_protocol("   ")


def test_detect_container_known_headers():
    ts = build_basic_ts()
    assert detect_container(ts).name == "mpegts"
    assert detect_container(ts).is_packet_preserving is True
    assert detect_container(b"#EXTM3U\n").name == "hls_playlist"
    assert detect_container(b"\x00\x00\x00\x18ftypisom").name == "mp4"
    assert detect_container(b"\x1a\x45\xdf\xa3").name == "matroska"
    assert detect_container(b"FLV\x01").name == "flv"
    assert detect_container(b"OggS").name == "ogg"
    assert detect_container(b"RIFF1234WAVE").name == "wav"
    assert detect_container(b"fLaC").name == "flac"
    assert detect_container(b"not media") is None


def test_codec_description_table():
    info = describe_codec("aac", "audio")
    assert info.family == "AAC" and info.kind == "audio"
    custom = describe_codec("weird_codec")
    assert custom.family == "weird_codec" and custom.notes
    assert describe_codec(None) is None


def test_hls_media_playlist_parsing():
    text = """#EXTM3U
#EXT-X-VERSION:3
#EXT-X-TARGETDURATION:6
#EXT-X-MEDIA-SEQUENCE:10
#EXT-X-PLAYLIST-TYPE:VOD
#EXTINF:5.0,Segment one
seg1.ts
#EXT-X-DISCONTINUITY
#EXTINF:4.5,
seg2.ts?token=secret
#EXT-X-ENDLIST
"""
    playlist = parse_hls_playlist(text, base_url="https://example.com/live/")
    assert playlist.version == 3
    assert playlist.target_duration == 6.0
    assert playlist.media_sequence == 10
    assert playlist.playlist_type == "VOD"
    assert playlist.endlist is True
    assert len(playlist.segments) == 2
    s1, s2 = playlist.segments
    assert s1.sequence == 10 and s1.duration == 5.0 and s1.title == "Segment one"
    assert s1.resolved_uri == "https://example.com/live/seg1.ts"
    assert s2.sequence == 11 and s2.discontinuity is True and s2.duration == 4.5
    assert detect_segment_sequence_gaps(playlist.segments) == []


def test_hls_master_playlist_parsing_with_attributes():
    text = """#EXTM3U
#EXT-X-STREAM-INF:BANDWIDTH=1280000,RESOLUTION=1280x720,CODECS="avc1.4d401f,mp4a.40.2",FRAME-RATE=30.0
low/index.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=2560000,RESOLUTION=1920x1080,CODECS="avc1.640028,mp4a.40.2"
high/index.m3u8
"""
    playlist = parse_hls_playlist(text, base_url="https://example.com/master.m3u8")
    assert playlist.is_master is True
    assert len(playlist.variants) == 2
    assert playlist.variants[0].bandwidth == 1280000
    assert playlist.variants[0].resolution == "1280x720"
    assert playlist.variants[0].resolved_uri == "https://example.com/low/index.m3u8"
    assert playlist.variants[1].codecs == "avc1.640028,mp4a.40.2"
    assert playlist.variants[0].frame_rate == 30.0


def test_hls_rejects_non_playlist_and_warns_on_errors():
    with pytest.raises(HLSPlaylistError):
        parse_hls_playlist("<html>not a playlist</html>")
    p = parse_hls_playlist("#EXTM3U\n#EXTINF:1,\nseg.ts\n#EXT-X-ENDLIST\n")
    assert p.target_duration is None
    assert any("TARGETDURATION" in w for w in p.warnings)
    empty = parse_hls_playlist("#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXT-X-ENDLIST\n")
    assert any("no segments" in w.lower() for w in empty.warnings)


def test_hls_sequence_gap_helper():
    p = parse_hls_playlist(
        "#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXT-X-MEDIA-SEQUENCE:3\n"
        "#EXTINF:2,\na.ts\n#EXTINF:2,\nb.ts\n#EXT-X-ENDLIST\n"
    )
    shifted = list(p.segments)
    from core.analyzers.hls import HLSSegment

    shifted.append(HLSSegment(sequence=8, uri="c.ts", resolved_uri="c.ts"))
    gaps = detect_segment_sequence_gaps(shifted)
    assert gaps == [{"previous_sequence": 4, "next_sequence": 8, "missing_count": 3}]


def test_hls_encryption_methods_recorded_without_decryption():
    text = """#EXTM3U
#EXT-X-TARGETDURATION:4
#EXT-X-KEY:METHOD=AES-128,URI="https://example.com/key"
#EXTINF:4,
enc.ts
#EXT-X-ENDLIST
"""
    p = parse_hls_playlist(text)
    assert p.encryption_methods == ["AES-128"]
    assert p.segments[0].encryption_method == "AES-128"


DASH_XML = """<?xml version="1.0"?>
<MPD xmlns="urn:mpeg:dash:schema:mpd:2011" type="static" mediaPresentationDuration="PT10S"
     profiles="urn:mpeg:dash:profile:isoff-live:2011">
  <BaseURL>https://example.com/media/</BaseURL>
  <Period id="p1" duration="PT10S">
    <AdaptationSet mimeType="video/mp4" codecs="avc1.64001f">
      <SegmentTemplate timescale="90000" initialization="init-$RepresentationID$.mp4"
                       media="seg-$RepresentationID$-$Number%05d$.m4s" startNumber="1" duration="180000">
        <SegmentTimeline><S d="90000" r="2"/></SegmentTimeline>
      </SegmentTemplate>
      <Representation id="v720" bandwidth="2500000" width="1280" height="720" frameRate="30" />
    </AdaptationSet>
    <AdaptationSet mimeType="audio/mp4" codecs="mp4a.40.2">
      <ContentProtection schemeIdUri="urn:mpeg:dash:mp4protection:2011"/>
      <Representation id="a128" bandwidth="128000">
        <BaseURL>audio/</BaseURL>
      </Representation>
    </AdaptationSet>
  </Period>
</MPD>
"""


def test_dash_manifest_parsing_static_periods_representations():
    manifest = parse_dash_manifest(DASH_XML)
    assert manifest.media_type == "static"
    assert manifest.media_presentation_duration == 10.0
    assert manifest.base_url == "https://example.com/media/"
    assert len(manifest.periods) == 1
    reps = manifest.representations()
    assert len(reps) == 2
    video = reps[0]
    assert video.representation_id == "v720"
    assert video.bandwidth == 2500000 and video.width == 1280 and video.height == 720
    assert video.segment_template is not None
    assert video.segment_template.media.startswith("seg-")
    assert video.segment_template.timescale == 90000
    assert video.segment_template.timeline == [{"t": None, "d": 90000, "r": 2}]
    assert video.base_url == "https://example.com/media/"
    audio = reps[1]
    assert audio.representation_id == "a128"
    assert audio.segment_template is None
    assert audio.base_url == "audio/"
    assert audio.content_protection is True
    assert video.content_protection is False


def test_dash_manifest_dynamic_and_errors():
    dynamic = parse_dash_manifest(
        '<MPD type="dynamic" minimumUpdatePeriod="PT2S"><Period id="1">'
        '<AdaptationSet><Representation id="r" bandwidth="1"/></AdaptationSet></Period></MPD>'
    )
    assert dynamic.media_type == "dynamic" and dynamic.is_dynamic is True
    assert dynamic.min_update_period == 2.0
    with pytest.raises(DASHManifestError):
        parse_dash_manifest("")
    with pytest.raises(DASHManifestError):
        parse_dash_manifest("<MPD><unclosed>")
    with pytest.raises(DASHManifestError):
        parse_dash_manifest("<notmpd/>")
    empty = parse_dash_manifest("<MPD></MPD>")
    assert any("no periods" in w for w in empty.warnings)
