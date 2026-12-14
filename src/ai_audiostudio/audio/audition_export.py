"""Convert HeyPuter Audio Studio multitrack sessions (.zip, .asesx, or session folder)
into portable Adobe Audition (.sesx v1.9) packages, backup Final Cut Pro 7 XML, and
Adobe Audition Markers CSV.

Pure Python standard library implementation with workspace/Zip-Slip security guards.
"""

from __future__ import annotations

import csv
import json
import math
import os
import re
import shutil
import uuid
import xml.etree.ElementTree as ET
import zipfile
from collections.abc import Iterable
from pathlib import Path
from typing import Any
from urllib.parse import quote
from xml.sax.saxutils import escape

from ai_audiostudio.bridge.protocol import ErrorCode, ToolError
from ai_audiostudio.files.hashing import sha256_file
from ai_audiostudio.files.validation import resolve_within_roots, sanitize_filename

# Pleasant distinct track hues (0..360) for Adobe Audition track headers
TRACK_HUES = [158.0, 205.0, 24.0, 275.0, 48.0, 6.0, 186.0, 326.0, 28.0, 120.0, 240.0, 300.0]

MEDIA_HANDLERS: dict[str, str] = {
    ".wav": "AmioWav",
    ".wave": "AmioWav",
    ".mp3": "AmioMp3",
    ".flac": "AmioFlac",
    ".aif": "AmioAiff",
    ".aiff": "AmioAiff",
    ".ogg": "AmioVorbis",
}


def db_to_lin(db: float) -> float:
    return round(math.pow(10.0, float(db) / 20.0), 8)


def fmt_time_decimal(frames: int, sr: int = 48000) -> str:
    sec = frames / float(sr)
    minutes = int(sec // 60)
    seconds = sec - minutes * 60
    return f"{minutes}:{seconds:06.3f}"


def sanitize_stem(name: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", name.strip())
    cleaned = re.sub(r"\s+", "_", cleaned).strip("._")
    return cleaned or "AudioStudio_Session"


def _unique_filename(desired: str, used: set[str]) -> str:
    base = sanitize_filename(Path(desired).name)
    if base.lower() not in used:
        used.add(base.lower())
        return base
    stem, ext = os.path.splitext(base)
    n = 2
    while f"{stem}_{n}{ext}".lower() in used:
        n += 1
    candidate = f"{stem}_{n}{ext}"
    used.add(candidate.lower())
    return candidate


def _assert_inside_dir(target: Path, parent: Path) -> Path:
    resolved_target = target.resolve()
    resolved_parent = parent.resolve()
    try:
        resolved_target.relative_to(resolved_parent)
    except ValueError as exc:
        raise ToolError(
            ErrorCode.PATH_OUTSIDE_WORKSPACE,
            f"Archive member '{target.name}' escapes target extraction directory.",
        ) from exc
    return resolved_target


def load_session_and_extract_media(
    input_path: Path,
    media_out: Path,
    *,
    media_dir: Path | None = None,
    allowed_media_roots: Iterable[Path] | None = None,
) -> tuple[dict[str, Any], str, list[dict[str, Any]], dict[str, int]]:
    """Load .asesx JSON from a .zip, .asesx file, or folder, and safely copy media into media_out."""
    media_out.mkdir(parents=True, exist_ok=True)
    used_names: set[str] = set()
    src_id_to_fid: dict[str, int] = {}
    file_entries: list[dict[str, Any]] = []

    if input_path.is_dir():
        asesx_candidates = sorted(input_path.glob("*.asesx"))
        if not asesx_candidates:
            raise ToolError(
                ErrorCode.INVALID_ARGUMENT,
                f"No .asesx file found inside folder: {input_path.name}",
            )
        input_path = asesx_candidates[0]

    if input_path.suffix.lower() == ".zip":
        with zipfile.ZipFile(input_path, "r") as zf:
            asesx_names = [
                n for n in zf.namelist()
                if n.lower().endswith(".asesx") and not n.startswith("__MACOSX/")
            ]
            if not asesx_names:
                raise ToolError(
                    ErrorCode.INVALID_ARGUMENT,
                    f"No .asesx file found inside ZIP archive: {input_path.name}",
                )
            asesx_name = asesx_names[0]
            doc = json.loads(zf.read(asesx_name).decode("utf-8"))
            if doc.get("format") != "audio-studio-session":
                raise ToolError(
                    ErrorCode.INVALID_ARGUMENT,
                    f"Unexpected session format {doc.get('format')!r} in {asesx_name}",
                )

            asesx_dir_in_zip = os.path.dirname(asesx_name)
            zip_lookup = {n: n for n in zf.namelist()}
            zip_lookup_lower = {n.lower(): n for n in zf.namelist()}

            for idx, src in enumerate(doc.get("sources", [])):
                raw_ref = str(src["file"]).replace("\\", "/")
                candidates = [
                    raw_ref,
                    f"{asesx_dir_in_zip}/{raw_ref}" if asesx_dir_in_zip else raw_ref,
                    os.path.basename(raw_ref),
                ]
                member: str | None = None
                for cand in candidates:
                    if cand in zip_lookup:
                        member = zip_lookup[cand]
                        break
                    if cand.lower() in zip_lookup_lower:
                        member = zip_lookup_lower[cand.lower()]
                        break
                if member is None:
                    raise ToolError(
                        ErrorCode.OPERATION_FAILED,
                        f"Media file {raw_ref!r} not found inside session archive '{input_path.name}'.",
                    )

                fname = _unique_filename(os.path.basename(member), used_names)
                dst_path = _assert_inside_dir(media_out / fname, media_out)
                with zf.open(member, "r") as src_f, dst_path.open("wb") as out_f:
                    shutil.copyfileobj(src_f, out_f)

                src_id_to_fid[str(src["id"])] = idx
                file_entries.append({
                    "fid": idx,
                    "name": fname,
                    "abs_path": str(dst_path),
                    "rel_path": f"Imported Files/{fname}",
                    "sampleRate": int(src.get("sampleRate", doc["session"].get("sampleRate", 48000))),
                    "channels": int(src.get("channels", 2)),
                    "frames": int(src.get("frames", 0)),
                    "handler": MEDIA_HANDLERS.get(Path(fname).suffix.lower(), ""),
                })
            default_stem = sanitize_stem(Path(asesx_name).stem or input_path.stem)
            return doc, default_stem, file_entries, src_id_to_fid

    if input_path.suffix.lower() == ".asesx":
        doc = json.loads(input_path.read_text(encoding="utf-8"))
        if doc.get("format") != "audio-studio-session":
            raise ToolError(
                ErrorCode.INVALID_ARGUMENT,
                f"Unexpected session format {doc.get('format')!r} in {input_path.name}",
            )

        search_roots = [input_path.parent]
        if media_dir is not None:
            search_roots.insert(0, media_dir)

        roots_list = list(allowed_media_roots) if allowed_media_roots is not None else None

        for idx, src in enumerate(doc.get("sources", [])):
            raw_ref_path = Path(str(src["file"]))
            found: Path | None = None
            if raw_ref_path.is_absolute() and raw_ref_path.is_file():
                found = (
                    resolve_within_roots(raw_ref_path, roots_list, must_exist=True)
                    if roots_list is not None
                    else raw_ref_path.resolve()
                )
            else:
                for root in search_roots:
                    for candidate in (root / raw_ref_path, root / raw_ref_path.name, root / "audio" / raw_ref_path.name):
                        if candidate.is_file():
                            found = (
                                resolve_within_roots(candidate, roots_list, must_exist=True)
                                if roots_list is not None
                                else candidate.resolve()
                            )
                            break
                    if found is not None:
                        break
            if found is None:
                raise ToolError(
                    ErrorCode.OPERATION_FAILED,
                    f"Media file {src['file']!r} not found near '{input_path.name}'. "
                    "Pass media_dir or export as a session .zip from Audio Studio.",
                )

            fname = _unique_filename(found.name, used_names)
            dst_path = _assert_inside_dir(media_out / fname, media_out)
            shutil.copy2(found, dst_path)

            src_id_to_fid[str(src["id"])] = idx
            file_entries.append({
                "fid": idx,
                "name": fname,
                "abs_path": str(dst_path),
                "rel_path": f"Imported Files/{fname}",
                "sampleRate": int(src.get("sampleRate", doc["session"].get("sampleRate", 48000))),
                "channels": int(src.get("channels", 2)),
                "frames": int(src.get("frames", 0)),
                "handler": MEDIA_HANDLERS.get(Path(fname).suffix.lower(), ""),
            })
        default_stem = sanitize_stem(input_path.stem)
        return doc, default_stem, file_entries, src_id_to_fid

    raise ToolError(
        ErrorCode.INVALID_ARGUMENT,
        f"Unsupported input file type: '{input_path.name}' (expected .zip, .asesx, or session folder).",
    )


def build_sesx_xml(
    session_name: str,
    sr: int,
    tracks: list[dict[str, Any]],
    clips: list[dict[str, Any]],
    markers: list[dict[str, Any]],
    file_entries: list[dict[str, Any]],
    src_id_to_fid: dict[str, int],
    total_duration_frames: int,
) -> str:
    sesx_filename = f"{session_name}.sesx"
    sesx_lines = [
        '<?xml version="1.0" encoding="UTF-8" standalone="no" ?>',
        "<!DOCTYPE sesx>",
        '<sesx version="1.9">',
        "",
        f'  <session appVersion="14.0.0.36" audioChannelType="stereo" bitDepth="32" duration="{total_duration_frames}" sampleRate="{sr}">',
        f"    <name>{escape(sesx_filename)}</name>",
        "    <tracks>",
    ]

    clips_by_track: dict[str, list[dict[str, Any]]] = {}
    for c in clips:
        clips_by_track.setdefault(str(c["trackId"]), []).append(c)

    clip_id_num = 1
    for t_idx, trk in enumerate(tracks, start=1):
        aud_tid = 10000 + t_idx
        tname = escape(str(trk.get("name", f"Track {t_idx}")))
        tvol_lin = db_to_lin(float(trk.get("volume", 0.0)))
        tpan = round(float(trk.get("pan", 0.0)), 3)
        tmute = "1" if trk.get("mute", False) else "0"
        tsolo = "true" if trk.get("solo", False) else "false"
        hue = TRACK_HUES[(t_idx - 1) % len(TRACK_HUES)]

        sesx_lines.append(
            f'      <audioTrack automationLaneOpenState="false" id="{aud_tid}" index="{t_idx}" select="false" visible="true">'
        )
        sesx_lines.append(
            f'        <trackParameters trackHeight="100" trackHue="{hue:.2f}" trackMinimized="false">'
        )
        sesx_lines.append(f"          <name>{tname}</name>")
        sesx_lines.append("        </trackParameters>")
        sesx_lines.append(
            f'        <trackAudioParameters audioChannelType="stereo" automationMode="1" monitoring="false" recordArmed="false" solo="{tsolo}" soloSafe="false">'
        )
        sesx_lines.append('          <trackOutput outputID="10000" type="trackID"/>')
        sesx_lines.append('          <trackInput inputID="1"/>')
        sesx_lines.append('          <component componentID="Audition.Fader" id="trackFader" name="volume" powered="true">')
        sesx_lines.append(f'            <parameter index="0" name="volume" parameterValue="{tvol_lin}"/>')
        sesx_lines.append('            <parameter index="1" name="static gain" parameterValue="1"/>')
        sesx_lines.append("          </component>")
        sesx_lines.append('          <component componentID="Audition.Mute" id="trackMute" name="Mute" powered="true">')
        sesx_lines.append(f'            <parameter index="0" name="mute" parameterValue="{tmute}"/>')
        sesx_lines.append("          </component>")
        sesx_lines.append('          <component componentID="Audition.StereoPanner" id="trackPan" name="StereoPanner" powered="true">')
        sesx_lines.append(f'            <parameter index="0" name="Balance" parameterValue="{tpan}"/>')
        sesx_lines.append("          </component>")
        sesx_lines.append("        </trackAudioParameters>")

        for z_idx, c in enumerate(clips_by_track.get(str(trk["id"]), [])):
            src_key = str(c["sourceId"])
            if src_key not in src_id_to_fid:
                continue
            fid = src_id_to_fid[src_key]
            start_pt = int(c["start"])
            length_pt = int(c["length"])
            end_pt = start_pt + length_pt
            src_in = int(c.get("offset", 0))
            src_out = src_in + length_pt
            cname = escape(str(c.get("name", f"Clip {clip_id_num}")))
            cgain_lin = db_to_lin(float(c.get("gain", 0.0)))
            cmute = "1" if c.get("mute", False) else "0"
            fi_len = min(length_pt, max(0, int((c.get("fadeIn") or {}).get("length", 0))))
            fo_len = min(length_pt, max(0, int((c.get("fadeOut") or {}).get("length", 0))))

            sesx_lines.append(
                f'        <audioClip clipAutoCrossfade="true" crossFadeHeadClipID="-1" crossFadeTailClipID="-1" '
                f'endPoint="{end_pt}" fileID="{fid}" id="{clip_id_num}" lockedInTime="false" looped="false" '
                f'name="{cname}" offline="false" select="false" sourceInPoint="{src_in}" sourceOutPoint="{src_out}" '
                f'startPoint="{start_pt}" zOrder="{z_idx}">'
            )
            sesx_lines.append('          <component componentID="Audition.Fader" id="clipGain" name="volume" powered="true">')
            sesx_lines.append(f'            <parameter index="0" name="volume" parameterValue="{cgain_lin}"/>')
            sesx_lines.append('            <parameter index="1" name="static gain" parameterValue="1"/>')
            sesx_lines.append("          </component>")
            sesx_lines.append('          <component componentID="Audition.Mute" id="clipMute" name="Mute" powered="true">')
            sesx_lines.append(f'            <parameter index="0" name="mute" parameterValue="{cmute}"/>')
            sesx_lines.append("          </component>")
            if fi_len > 0:
                sesx_lines.append(
                    f'          <fadeIn crossFadeLinkType="linkedAsymmetric" endPoint="{fi_len}" shape="0" startPoint="0" type="cosine"/>'
                )
            if fo_len > 0:
                sesx_lines.append(
                    f'          <fadeOut crossFadeLinkType="linkedAsymmetric" endPoint="{length_pt}" shape="0" startPoint="{length_pt - fo_len}" type="cosine"/>'
                )
            sesx_lines.append("        </audioClip>")
            clip_id_num += 1

        sesx_lines.append("      </audioTrack>")

    # Master Track (id="10000")
    sesx_lines.extend([
        '      <masterTrack automationLaneOpenState="false" id="10000" index="0" select="false" visible="true">',
        '        <trackParameters trackHeight="100" trackHue="-1.00" trackMinimized="false">',
        "          <name>Master</name>",
        "        </trackParameters>",
        '        <trackAudioParameters audioChannelType="stereo" automationMode="1" monitoring="false" recordArmed="false" solo="false" soloSafe="false">',
        '          <trackOutput outputID="1" type="hardwareOutput"/>',
        '          <trackInput inputID="-1"/>',
        '          <component componentID="Audition.Fader" id="trackFader" name="volume" powered="true">',
        '            <parameter index="0" name="volume" parameterValue="1"/>',
        '            <parameter index="1" name="static gain" parameterValue="1"/>',
        "          </component>",
        '          <component componentID="Audition.Mute" id="trackMute" name="Mute" powered="true">',
        '            <parameter index="0" name="mute" parameterValue="0"/>',
        "          </component>",
        '          <component componentID="Audition.StereoPanner" id="trackPan" name="StereoPanner" powered="true">',
        '            <parameter index="0" name="Balance" parameterValue="0"/>',
        "          </component>",
        "        </trackAudioParameters>",
        "      </masterTrack>",
        "    </tracks>",
        '    <sessionState ctiPosition="0" smpteStart="0">',
        '      <selectionState selectionDuration="0" selectionStart="0"/>',
        f'      <viewState horizontalViewDuration="{max(total_duration_frames, sr)}" horizontalViewStart="0" trackControlsWidth="210" verticalScrollOffset="0"/>',
        '      <timeFormatState beatsPerBar="4" beatsPerMinute="120" customFrameRate="12" linkToDefaultTimeSettings="true" noteLength="4" subdivisions="16" timeCodeDropFrame="false" timeCodeFrameRate="30" timeCodeNTSC="false" timeFormat="timeFormatDecimal"/>',
        '      <mixedState mixes="1"/>',
        "    </sessionState>",
        '    <xmpMetadata><![CDATA[<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>',
        '<x:xmpmeta xmlns:x="adobe:ns:meta/">',
        ' <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">',
        '  <rdf:Description rdf:about="" xmlns:xmpDM="http://ns.adobe.com/xmp/1.0/DynamicMedia/">',
        "   <xmpDM:Tracks>",
        "    <rdf:Bag>",
        '     <rdf:li rdf:parseType="Resource">',
        "      <xmpDM:trackName>CuePoint Markers</xmpDM:trackName>",
        "      <xmpDM:trackType>Cue</xmpDM:trackType>",
        f"      <xmpDM:frameRate>f{sr}</xmpDM:frameRate>",
        "      <xmpDM:markers>",
        "       <rdf:Seq>",
    ])

    for m in markers:
        mname = escape(str(m.get("name", "Marker")))
        mstart = int(m.get("start", 0))
        mdur = int(m.get("duration", 0))
        mguid = str(uuid.uuid4())
        sesx_lines.append('        <rdf:li rdf:parseType="Resource">')
        sesx_lines.append(f"         <xmpDM:startTime>{mstart}</xmpDM:startTime>")
        if mdur > 0:
            sesx_lines.append(f"         <xmpDM:duration>{mdur}</xmpDM:duration>")
        sesx_lines.append(f"         <xmpDM:name>{mname}</xmpDM:name>")
        sesx_lines.append(f"         <xmpDM:guid>{mguid}</xmpDM:guid>")
        sesx_lines.append("        </rdf:li>")

    sesx_lines.extend([
        "       </rdf:Seq>",
        "      </xmpDM:markers>",
        "     </rdf:li>",
        "    </rdf:Bag>",
        "   </xmpDM:Tracks>",
        "  </rdf:Description>",
        " </rdf:RDF>",
        "</x:xmpmeta>",
        '<?xpacket end="w"?>]]></xmpMetadata>',
        "  </session>",
        "",
        "  <files>",
    ])

    for fe in file_entries:
        abs_p = escape(str(fe["abs_path"]))
        rel_p = escape(str(fe["rel_path"]))
        handler = escape(str(fe["handler"]))
        sesx_lines.append(
            f'    <file absolutePath="{abs_p}" id="{fe["fid"]}" importerPrivateSettings="" '
            f'mediaHandler="{handler}" relativePath="{rel_p}"/>'
        )

    sesx_lines.extend([
        "  </files>",
        "",
        "</sesx>",
    ])

    xml_str = "\n".join(sesx_lines) + "\n"
    ET.fromstring(xml_str.encode("utf-8"))
    return xml_str


def build_fcp7_xml(
    session_name: str,
    sr: int,
    tracks: list[dict[str, Any]],
    clips: list[dict[str, Any]],
    markers: list[dict[str, Any]],
    file_entries: list[dict[str, Any]],
    src_id_to_fid: dict[str, int],
    total_duration_frames: int,
) -> str:
    fps = 30

    def frames_to_fcp(sample_frames: int) -> int:
        return int(round((sample_frames / float(sr)) * fps))

    clips_by_track: dict[str, list[dict[str, Any]]] = {}
    for c in clips:
        clips_by_track.setdefault(str(c["trackId"]), []).append(c)

    fcp_lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        "<!DOCTYPE xmeml>",
        '<xmeml version="4">',
        f'  <sequence id="seq-{escape(sanitize_stem(session_name).lower())}">',
        f"    <name>{escape(session_name)}</name>",
        f"    <duration>{frames_to_fcp(total_duration_frames)}</duration>",
        f"    <rate><timebase>{fps}</timebase><ntsc>FALSE</ntsc></rate>",
        "    <timecode><rate><timebase>30</timebase><ntsc>FALSE</ntsc></rate><string>00:00:00:00</string><frame>0</frame><displayformat>NDF</displayformat></timecode>",
        "    <media>",
        "      <audio>",
        "        <numOutputChannels>2</numOutputChannels>",
        f"        <format><samplecharacteristics><depth>24</depth><samplerate>{sr}</samplerate></samplecharacteristics></format>",
    ]

    declared_fcp_files: set[int] = set()
    fcp_clip_num = 1
    for trk in tracks:
        fcp_lines.append("        <track>")
        tvol_db = float(trk.get("volume", 0.0))
        tpan_norm = round(float(trk.get("pan", 0.0)) / 100.0, 3)
        for c in clips_by_track.get(str(trk["id"]), []):
            src_key = str(c["sourceId"])
            if src_key not in src_id_to_fid:
                continue
            fid = src_id_to_fid[src_key]
            fe = file_entries[fid]
            start_f = frames_to_fcp(int(c["start"]))
            end_f = frames_to_fcp(int(c["start"]) + int(c["length"]))
            in_f = frames_to_fcp(int(c.get("offset", 0)))
            out_f = frames_to_fcp(int(c.get("offset", 0)) + int(c["length"]))
            if end_f <= start_f:
                end_f = start_f + 1
            if out_f <= in_f:
                out_f = in_f + 1
            net_gain_lin = db_to_lin(tvol_db + float(c.get("gain", 0.0)))
            file_dur_f = max(out_f, frames_to_fcp(int(fe["frames"])))
            cname = escape(str(c.get("name", f"Clip {fcp_clip_num}")))
            file_url = escape("file://localhost/Imported%20Files/" + quote(str(fe["name"])))

            fcp_lines.append(f'          <clipitem id="clipitem-{fcp_clip_num}">')
            fcp_lines.append(f"            <name>{cname}</name>")
            fcp_lines.append(f"            <duration>{file_dur_f}</duration>")
            fcp_lines.append(f"            <rate><timebase>{fps}</timebase><ntsc>FALSE</ntsc></rate>")
            fcp_lines.append(f"            <start>{start_f}</start>")
            fcp_lines.append(f"            <end>{end_f}</end>")
            fcp_lines.append(f"            <in>{in_f}</in>")
            fcp_lines.append(f"            <out>{out_f}</out>")
            if fid not in declared_fcp_files:
                declared_fcp_files.add(fid)
                fcp_lines.append(f'            <file id="file-{fid}">')
                fcp_lines.append(f'              <name>{escape(str(fe["name"]))}</name>')
                fcp_lines.append(f"              <pathurl>{file_url}</pathurl>")
                fcp_lines.append(f"              <rate><timebase>{fps}</timebase><ntsc>FALSE</ntsc></rate>")
                fcp_lines.append(f"              <duration>{file_dur_f}</duration>")
                fcp_lines.append(
                    f'              <media><audio><samplecharacteristics><depth>24</depth><samplerate>{fe["sampleRate"]}</samplerate></samplecharacteristics><channelcount>{fe["channels"]}</channelcount></audio></media>'
                )
                fcp_lines.append("            </file>")
            else:
                fcp_lines.append(f'            <file id="file-{fid}"/>')
            fcp_lines.append("            <sourcetrack><mediatype>audio</mediatype><trackindex>1</trackindex></sourcetrack>")
            fcp_lines.append(
                "            <filter><effect><name>Audio Levels</name><effectid>audiolevels</effectid>"
                "<effectcategory>audiolevels</effectcategory><effecttype>audiolevels</effecttype>"
                "<mediatype>audio</mediatype><parameter><name>Level</name><parameterid>level</parameterid>"
                f"<valuemin>0</valuemin><valuemax>3.98107</valuemax><value>{min(3.98, net_gain_lin)}</value>"
                "</parameter></effect></filter>"
            )
            if tpan_norm != 0.0:
                fcp_lines.append(
                    "            <filter><effect><name>Audio Pan</name><effectid>audiopan</effectid>"
                    "<effectcategory>audiopan</effectcategory><effecttype>audiopan</effecttype>"
                    "<mediatype>audio</mediatype><parameter><name>Pan</name><parameterid>pan</parameterid>"
                    f"<valuemin>-1</valuemin><valuemax>1</valuemax><value>{tpan_norm}</value>"
                    "</parameter></effect></filter>"
                )
            fcp_lines.append("          </clipitem>")
            fcp_clip_num += 1
        fcp_lines.append("        </track>")

    fcp_lines.extend([
        "      </audio>",
        "    </media>",
    ])
    for m in markers:
        mf_in = frames_to_fcp(int(m.get("start", 0)))
        mdur = int(m.get("duration", 0))
        mf_out = frames_to_fcp(int(m.get("start", 0)) + mdur) if mdur > 0 else -1
        fcp_lines.append(
            f'    <marker><name>{escape(str(m.get("name", "Marker")))}</name>'
            f"<comment></comment><in>{mf_in}</in><out>{mf_out}</out></marker>"
        )
    fcp_lines.extend([
        "  </sequence>",
        "</xmeml>",
    ])

    xml_str = "\n".join(fcp_lines) + "\n"
    ET.fromstring(xml_str.encode("utf-8"))
    return xml_str


def convert_session_to_audition(
    input_path: Path,
    *,
    output_dir: Path | None = None,
    session_name: str | None = None,
    media_dir: Path | None = None,
    allowed_media_roots: Iterable[Path] | None = None,
    make_zip: bool = True,
    make_fcp7: bool = True,
    make_csv: bool = True,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Convert an Audio Studio .zip, .asesx, or session folder into a portable Adobe Audition package."""
    input_path = input_path.expanduser().resolve()
    if not input_path.exists():
        raise ToolError(ErrorCode.INVALID_ARGUMENT, f"Input session path does not exist: {input_path.name}")

    preliminary_stem = sanitize_stem(session_name) if session_name else sanitize_stem(input_path.stem)
    out_dir = (input_path.parent / f"{preliminary_stem}_Adobe_Audition") if output_dir is None else output_dir.expanduser().resolve()
    if out_dir.exists() and any(out_dir.iterdir()) and not overwrite:
        raise ToolError(
            ErrorCode.USER_CONFIRMATION_REQUIRED,
            f"Output directory '{out_dir.name}' already exists and is non-empty. Pass overwrite=True or choose another output_dir.",
            details={"existing_path": str(out_dir), "action": "overwrite_existing_file"},
        )

    input_hash = sha256_file(input_path) if input_path.is_file() else None
    media_out = out_dir / "Imported Files"
    doc, detected_stem, file_entries, src_id_to_fid = load_session_and_extract_media(
        input_path,
        media_out,
        media_dir=media_dir,
        allowed_media_roots=allowed_media_roots,
    )

    final_name = sanitize_stem(session_name) if session_name else detected_stem
    sess = doc["session"]
    sr = int(sess.get("sampleRate", 48000))
    tracks = list(sess.get("tracks", []))
    clips = list(sess.get("clips", []))
    markers = list(sess.get("markers", []))

    max_clip_end = max((int(c["start"]) + int(c["length"]) for c in clips), default=0)
    max_marker_end = max((int(m.get("start", 0)) + int(m.get("duration", 0)) for m in markers), default=0)
    total_duration_frames = max(max_clip_end, max_marker_end)

    # 1. Native Adobe Audition .sesx (v1.9)
    sesx_path = out_dir / f"{final_name}.sesx"
    sesx_xml = build_sesx_xml(
        final_name, sr, tracks, clips, markers, file_entries, src_id_to_fid, total_duration_frames
    )
    sesx_path.write_text(sesx_xml, encoding="utf-8")
    sesx_sha = sha256_file(sesx_path)

    # 2. Optional backup FCP7 XML (Adobe Premiere Pro / cross-DAW)
    fcp_path: Path | None = None
    if make_fcp7:
        fcp_path = out_dir / f"{final_name}_FCP7.xml"
        fcp_xml = build_fcp7_xml(
            final_name, sr, tracks, clips, markers, file_entries, src_id_to_fid, total_duration_frames
        )
        fcp_path.write_text(fcp_xml, encoding="utf-8")

    # 3. Optional Adobe Audition Markers CSV
    csv_path: Path | None = None
    if make_csv and markers:
        csv_path = out_dir / f"{final_name}_Markers_Audition.csv"
        with csv_path.open("w", encoding="utf-8-sig", newline="") as cf:
            writer = csv.writer(cf, delimiter="\t")
            writer.writerow(["Name", "Start", "Duration", "Time Format", "Type", "Description"])
            for m in markers:
                writer.writerow([
                    str(m.get("name", "Marker")),
                    fmt_time_decimal(int(m.get("start", 0)), sr),
                    fmt_time_decimal(int(m.get("duration", 0)), sr),
                    "decimal",
                    "Cue",
                    "",
                ])

    # 4. Short recipient README
    readme_path = out_dir / "README_Adobe_Audition.txt"
    readme_lines = [
        f"{final_name} - Adobe Audition Multitrack Export",
        "=" * (len(final_name) + 35),
        "",
        "1. Keep this entire folder intact (do NOT separate the .sesx file from 'Imported Files').",
        f"2. Double-click '{sesx_path.name}' (or open via File > Open in Adobe Audition).",
        f"   - {len(tracks)} tracks, {len(clips)} editable clips, {len(file_entries)} media files, {len(markers)} markers ({sr} Hz).",
    ]
    if fcp_path is not None:
        readme_lines.append(
            f"3. Backup cross-DAW XML: '{fcp_path.name}' (can also be opened in Adobe Audition or Premiere Pro)."
        )
    if csv_path is not None:
        readme_lines.append(f"4. Markers reference CSV: '{csv_path.name}'.")
    readme_path.write_text("\n".join(readme_lines) + "\n", encoding="utf-8")

    # 5. Optional portable ZIP
    zip_path: Path | None = None
    zip_sha256: str | None = None
    zip_size_mb: float | None = None
    if make_zip:
        zip_path = out_dir.parent / f"{out_dir.name}.zip"
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_STORED) as zout:
            for base_dir, _, fnames in os.walk(out_dir):
                for fn in sorted(fnames):
                    full_p = Path(base_dir) / fn
                    arc_p = Path(out_dir.name) / full_p.relative_to(out_dir)
                    zout.write(full_p, arc_p.as_posix())
        zip_size_mb = round(zip_path.stat().st_size / (1024 * 1024), 2)
        zip_sha256 = sha256_file(zip_path)

    output_hashes: dict[str, str] = {sesx_path.name: sesx_sha}
    if zip_path and zip_sha256:
        output_hashes[zip_path.name] = zip_sha256

    result: dict[str, Any] = {
        "execution_route": "external_audio_engine",
        "format": "adobe_audition_sesx_1_9",
        "input": str(input_path),
        "output_dir": str(out_dir),
        "sesx_path": str(sesx_path),
        "fcp7_xml_path": str(fcp_path) if fcp_path else None,
        "markers_csv_path": str(csv_path) if csv_path else None,
        "zip_path": str(zip_path) if zip_path else None,
        "zip_size_mb": zip_size_mb,
        "zip_sha256": zip_sha256,
        "sample_rate": sr,
        "tracks": len(tracks),
        "clips": len(clips),
        "media_files": len(file_entries),
        "markers": len(markers),
        "duration_s": round(total_duration_frames / float(sr), 2) if sr else 0.0,
        "sesx_xml_valid": True,
        "fcp7_xml_valid": bool(fcp_path),
        "_output_hashes": output_hashes,
        "_verification": {
            "sesx_xml_valid": True,
            "fcp7_xml_valid": bool(fcp_path),
            "portable_zip_created": bool(zip_path),
        },
    }
    if input_hash:
        result["_input_hashes"] = {input_path.name: input_hash}
    return result
