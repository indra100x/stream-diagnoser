from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass, field


class DASHManifestError(ValueError):
    """Raised when a DASH MPD manifest cannot be parsed."""


@dataclass
class DASHSegmentTemplate:
    media: str
    initialization: str | None = None
    start_number: int = 1
    timescale: int = 1
    duration: int | None = None
    timeline: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "media": self.media,
            "initialization": self.initialization,
            "start_number": self.start_number,
            "timescale": self.timescale,
            "duration": self.duration,
            "timeline": list(self.timeline),
        }


@dataclass
class DASHRepresentation:
    representation_id: str
    mime_type: str | None = None
    codecs: str | None = None
    bandwidth: int | None = None
    width: int | None = None
    height: int | None = None
    frame_rate: str | None = None
    base_url: str | None = None
    segment_template: DASHSegmentTemplate | None = None
    content_protection: bool = False

    def to_dict(self) -> dict:
        return {
            "id": self.representation_id,
            "mime_type": self.mime_type,
            "codecs": self.codecs,
            "bandwidth": self.bandwidth,
            "width": self.width,
            "height": self.height,
            "frame_rate": self.frame_rate,
            "base_url": self.base_url,
            "segment_template": self.segment_template.to_dict() if self.segment_template else None,
            "content_protection": self.content_protection,
        }


@dataclass
class DASHPeriod:
    period_id: str
    duration: float | None = None
    representations: list[DASHRepresentation] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "id": self.period_id,
            "duration": self.duration,
            "representations": [r.to_dict() for r in self.representations],
        }


@dataclass
class DASHManifest:
    media_type: str = "static"  # static | dynamic
    media_presentation_duration: float | None = None
    min_update_period: float | None = None
    profiles: list[str] = field(default_factory=list)
    base_url: str | None = None
    periods: list[DASHPeriod] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def is_dynamic(self) -> bool:
        return self.media_type == "dynamic"

    def representations(self) -> list[DASHRepresentation]:
        return [r for p in self.periods for r in p.representations]

    def to_dict(self) -> dict:
        return {
            "type": self.media_type,
            "media_presentation_duration": self.media_presentation_duration,
            "min_update_period": self.min_update_period,
            "profiles": list(self.profiles),
            "base_url": self.base_url,
            "periods": [p.to_dict() for p in self.periods],
            "warnings": list(self.warnings),
        }


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _float_or_none(value: str | None) -> float | None:
    if value is None:
        return None
    try:
        if value.startswith("PT") and value.endswith("S"):
            return float(value[2:-1])
        return float(value)
    except ValueError:
        return None


def _int_or_none(value: str | None) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except ValueError:
        return None


def _parse_segment_template(elem: ET.Element) -> DASHSegmentTemplate:
    tmpl = DASHSegmentTemplate(
        media=elem.attrib.get("media", ""),
        initialization=elem.attrib.get("initialization"),
        start_number=_int_or_none(elem.attrib.get("startNumber")) or 1,
        timescale=_int_or_none(elem.attrib.get("timescale")) or 1,
        duration=_int_or_none(elem.attrib.get("duration")),
    )
    for child in elem:
        if _local(child.tag) == "SegmentTimeline":
            for s in child:
                if _local(s.tag) == "S":
                    tmpl.timeline.append(
                        {
                            "t": _int_or_none(s.attrib.get("t")),
                            "d": _int_or_none(s.attrib.get("d")),
                            "r": _int_or_none(s.attrib.get("r")) or 0,
                        }
                    )
    return tmpl


def parse_dash_manifest(text: str) -> DASHManifest:
    if not text or not text.strip():
        raise DASHManifestError("Empty DASH manifest")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise DASHManifestError(f"Invalid XML in DASH manifest: {exc}") from exc
    if _local(root.tag) != "MPD":
        raise DASHManifestError(f"Root element is not MPD (found {_local(root.tag)})")
    manifest = DASHManifest(
        media_type=root.attrib.get("type", "static").lower(),
        media_presentation_duration=_float_or_none(root.attrib.get("mediaPresentationDuration")),
        min_update_period=_float_or_none(root.attrib.get("minimumUpdatePeriod")),
        profiles=[p.strip() for p in root.attrib.get("profiles", "").split(",") if p.strip()],
    )
    if manifest.media_type not in ("static", "dynamic"):
        manifest.warnings.append(f"Unknown MPD type '{manifest.media_type}' treated as static")
        manifest.media_type = "static"
    period_index = 0
    for child in root:
        name = _local(child.tag)
        if name == "BaseURL":
            manifest.base_url = (child.text or "").strip() or manifest.base_url
        elif name == "Period":
            period_index += 1
            period = DASHPeriod(
                period_id=child.attrib.get("id", f"period-{period_index}"),
                duration=_float_or_none(child.attrib.get("duration")),
            )
            period_base = next(
                ((x.text or "").strip() for x in child if _local(x.tag) == "BaseURL" and x.text),
                None,
            )
            for pchild in child:
                if _local(pchild.tag) != "AdaptationSet":
                    continue
                adaptation_protection = any(
                    _local(x.tag) == "ContentProtection" for x in pchild
                )
                adaptation_template_elem = next(
                    (x for x in pchild if _local(x.tag) == "SegmentTemplate"), None
                )
                adaptation_tmpl = (
                    _parse_segment_template(adaptation_template_elem)
                    if adaptation_template_elem is not None
                    else None
                )
                adaptation_base = next(
                    ((x.text or "").strip() for x in pchild if _local(x.tag) == "BaseURL" and x.text),
                    None,
                )
                for rchild in pchild:
                    if _local(rchild.tag) != "Representation":
                        continue
                    rep_name = rchild.attrib.get("id")
                    if not rep_name:
                        manifest.warnings.append("Representation without id skipped")
                        continue
                    rep_template_elem = next(
                        (x for x in rchild if _local(x.tag) == "SegmentTemplate"), None
                    )
                    rep_tmpl = (
                        _parse_segment_template(rep_template_elem)
                        if rep_template_elem is not None
                        else adaptation_tmpl
                    )
                    rep_protection = adaptation_protection or any(
                        _local(x.tag) == "ContentProtection" for x in rchild
                    )
                    rep_base = next(
                        ((x.text or "").strip() for x in rchild if _local(x.tag) == "BaseURL" and x.text),
                        None,
                    )
                    resolved_base = rep_base or adaptation_base or period_base or manifest.base_url
                    period.representations.append(
                        DASHRepresentation(
                            representation_id=rep_name,
                            mime_type=rchild.attrib.get("mimeType") or pchild.attrib.get("mimeType"),
                            codecs=rchild.attrib.get("codecs") or pchild.attrib.get("codecs"),
                            bandwidth=_int_or_none(rchild.attrib.get("bandwidth")),
                            width=_int_or_none(rchild.attrib.get("width")),
                            height=_int_or_none(rchild.attrib.get("height")),
                            frame_rate=rchild.attrib.get("frameRate"),
                            base_url=resolved_base,
                            segment_template=rep_tmpl,
                            content_protection=rep_protection,
                        )
                    )
            manifest.periods.append(period)
    if not manifest.periods or not any(p.representations for p in manifest.periods):
        manifest.warnings.append("Manifest defines no periods/representations")
    return manifest
